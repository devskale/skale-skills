#!/usr/bin/env python3
"""YouTube search via yt-dlp or Invidious — find fresh, long, deep content; curate it into lists.

v2 — list-centric:
  youtube "<query>" [filters]        → search, save ./lists/<slug>.md, print path + preview
  youtube "<query>" --stdout         → print only (legacy behaviour)
  youtube expand  --like <url> | --channel <id> | --more "<q>" [--list <name>]
  youtube exclude --channel <X> [--list <name>]
  youtube dedup   [--list <name>]
  youtube channel --fav|--block <name|id> | --list

Stdlib only. Backend: the public Invidious API (anonymous) with automatic instance
fallback; when it is out, the yt-dlp command. `--anonymous` never leaves Invidious. A global channel store (~/.config/youtube-skill/
channels.md) auto-excludes blocked channels and boosts favourites on every query.
"""

import sys
import json
import urllib.request
import urllib.parse
import urllib.error
import os
import re
import shutil
import time
import math
import argparse
import unicodedata
from typing import Callable, Iterator, List, Optional, Dict, Any, Tuple

# ── Instance management ───────────────────────────────────────────────────────

# Candidate pool of Invidious instances. The public ecosystem is dying — most
# of these will be dead at any given time (live-probed 2026-09: 2 of 15 worked,
# the official registry served 0/7). get_instances() therefore MERGES cache +
# this pool and self-heals: dead hosts are evicted, working ones promoted.
KNOWN_INSTANCES = [
    "iv.catgirl.cloud",
    "invidious.materialio.us",
    "iv.ggtyler.dev",
    "invidious.jing.rocks",
    "inv.tux.pizza",
    "invidious.adminforge.de",
    "invidious.privacyredirect.com",
    "yt.artemislena.eu",
]

CACHE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".instance-cache.json")
CACHE_TTL = 4 * 60 * 60
STATS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".instance-stats.json")
REGISTRY_META_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", ".instance-registry.json")
REGISTRY_META_TTL = 6 * 60 * 60  # registry uptime/api flags change slowly
REGISTRY_URL = "https://api.invidious.io/instances.json"
STATS_KEEP_OK_DAYS = 45   # hosts with no success for this long are pruned
STATS_RANK_DAYS = 30      # only hosts with success inside this window rank above the static pool
UA = "youtube-skill/2.0"
# Some instances 403 non-browser user agents — retry with a browser UA.
BROWSER_UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

# ── Deep-mode tuning ──────────────────────────────────────────────────────────

RECENCY_HALFLIFE_DAYS = 180
DEFAULT_MIN_VIEWS = 1000
DEFAULT_MIN_DURATION_S = 20 * 60  # 20 min (longform)
DEFAULT_MAX_AGE = "18m"
DEFAULT_POOL = 30        # candidates fetched + filtered + ranked
DEFAULT_NUM = 8          # surfaced as Picks (rest → Candidates)
ANONYMOUS_BUDGET_S = 20  # then yt-dlp takes over (unless --anonymous)
FAV_BOOST = 1.25         # score multiplier for favourite channels

# Ranking presets → (recency, views, duration, relevance) weights.
PRESETS: Dict[str, Tuple[float, float, float, float]] = {
    "deep": (0.35, 0.25, 0.15, 0.25),
    "trending": (0.45, 0.40, 0.05, 0.10),
    "fresh": (0.60, 0.15, 0.10, 0.15),
}

# ── Channel preference store (global) ────────────────────────────────────────

CHANNELS_FILE = os.path.expanduser("~/.config/youtube-skill/channels.md")
LISTS_DIR = os.path.join(os.getcwd(), "lists")


# ╔ Formatting helpers ══════════════════════════════════════════════════

def format_duration(seconds: Any) -> str:
    try:
        seconds = int(seconds)
    except (ValueError, TypeError):
        return "?"
    if seconds < 3600:
        m, s = divmod(seconds, 60)
        return f"{m}:{s:02d}"
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}"


def format_views(count: Any) -> str:
    try:
        count = int(count)
    except (ValueError, TypeError):
        return "N/A"
    if count >= 1_000_000:
        return f"{count / 1_000_000:.1f}M views"
    if count >= 1_000:
        return f"{count / 1_000:.0f}K views"
    return f"{count} views"


def format_age(published: Any, now: float) -> str:
    try:
        published = int(published)
        days = max(0, (now - published) / 86400)
    except (ValueError, TypeError):
        return "unknown age"
    if days < 1:
        return "today"
    if days < 30:
        return f"{int(days)}d ago"
    if days < 365:
        return f"{int(days / 30)}mo ago"
    return f"{days / 365:.1f}yr ago"


def slugify(text: str) -> str:
    """File name for a list. Keeps letters of every script, so queries stay distinct."""
    text = unicodedata.normalize("NFC", text or "").lower()
    text = re.sub(r"[\W_]+", "-", text).strip("-")
    return text[:60] or "search"


def parse_age_spec(spec: str) -> Optional[float]:
    """'3m','1y','2w','14d','all' → max age in seconds (None = no limit)."""
    spec = (spec or "").strip().lower()
    if spec in ("all", "any", "0", "off", ""):
        return None
    units = {"d": 86400, "w": 604800, "m": 2_592_000, "y": 31_536_000}
    m = re.match(r"^(\d+)\s*([dwmy])$", spec)
    if not m:
        raise ValueError(f"bad age spec: {spec!r} (use e.g. 3m, 1y, 2w, 14d, all)")
    return int(m.group(1)) * units[m.group(2)]


def _to_int(val: Any) -> int:
    try:
        return int(val)
    except (ValueError, TypeError):
        return 0


# ╔ Instance discovery (cached, self-healing) ════════════════════════════

def _get_json(url: str, timeout: int = 15, ua: Optional[str] = None) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": ua or UA})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode())


def _api(host: str, path: str) -> str:
    """API URL of an instance; a host may carry its own scheme (http://localhost:3000)."""
    base = host if host.startswith(("http://", "https://")) else f"https://{host}"
    return f"{base.rstrip('/')}/api/v1/{path}"


def load_cached_instances() -> List[str]:
    try:
        if not os.path.exists(CACHE_FILE):
            return []
        with open(CACHE_FILE, "r") as f:
            cache = json.load(f)
        if time.time() - cache.get("ts", 0) < CACHE_TTL:
            return cache.get("instances", [])
    except (json.JSONDecodeError, OSError, KeyError):
        pass  # loud-ok: corrupt/missing cache = cache miss, instances are re-fetched
    return []


def save_cached_instances(instances: List[str]) -> None:
    try:
        with open(CACHE_FILE, "w") as f:
            json.dump({"ts": time.time(), "instances": instances}, f)
    except OSError:
        pass  # loud-ok: aux cache write; missing cache only costs a refetch


# ── Registry metadata (uptime %, api flag, region) ────────────────────────
# The official registry reports per-instance monitor data. The `api` flag is
# the cheap kill criterion: an instance can be 99% "up" (web UI) while the
# operator disabled the API (403 on /api/v1/*). Knowing it up front saves
# wasted probes; uptime% is a 30d average complementing our live probe.

def load_registry_meta() -> Dict[str, Dict[str, Any]]:
    """Cached {host: {uptime, api, region}} from the official registry.

    Stale (>TTL) or missing → refresh from the network; on failure return
    the stale copy (better than nothing) or {} — never raise."""
    data: Dict[str, Any] = {}
    fresh = False
    try:
        if os.path.exists(REGISTRY_META_FILE):
            with open(REGISTRY_META_FILE, "r") as f:
                data = json.load(f)
            fresh = time.time() - data.get("ts", 0) < REGISTRY_META_TTL
    except (json.JSONDecodeError, OSError):
        data = {}
    if fresh:
        return data.get("hosts", {})
    hosts: Dict[str, Dict[str, Any]] = {}
    try:
        entries = _get_json(REGISTRY_URL, timeout=10)
        for _name, info in entries:
            if not (isinstance(info, dict) and info.get("type") == "https"):
                continue
            uri = info.get("uri", "")
            if not uri.startswith("https://"):
                continue
            host = uri.replace("https://", "").rstrip("/")
            monitor = info.get("monitor") or {}
            hosts[host] = {
                "uptime": monitor.get("uptime"),
                "api": info.get("api"),
                "region": info.get("region"),
            }
    except Exception:
        pass  # loud-ok: registry is best-effort metadata; stale copy serves
    if hosts:
        try:
            with open(REGISTRY_META_FILE, "w") as f:
                json.dump({"ts": time.time(), "hosts": hosts}, f)
        except OSError:
            pass  # loud-ok: metadata cache write; failure only costs a refetch
        return hosts
    return data.get("hosts", {})  # stale copy or {}


def _registry_sort_key(host: str) -> Tuple[int, float]:
    """Probe order: api-enabled first, then higher uptime."""
    meta = load_registry_meta().get(host, {})
    api = meta.get("api")
    api_rank = 0 if api else 1  # api=True first; None/False after
    uptime = meta.get("uptime") or 0.0
    return (api_rank, -float(uptime))


def _probe_instance(host: str, timeout: int = 6) -> bool:
    """True if the host answers a search query. Retries with a browser UA
    (some instances 403 non-browser agents)."""
    for ua in (UA, BROWSER_UA):
        try:
            data = _get_json(_api(host, "search?q=test&type=video"), timeout=timeout, ua=ua)
            if isinstance(data, list) and data:
                return True
        except Exception:
            continue
    return False


def discover_instances(limit: int = 6, timeout: int = 6) -> List[str]:
    """Probe the official registry + the known pool IN PARALLEL (stdlib
    ThreadPool — sequential probing of a dying ecosystem takes minutes).
    Returns working hosts, known-verified ones first."""
    from concurrent.futures import ThreadPoolExecutor

    candidates: List[str] = []
    for h in KNOWN_INSTANCES:
        if h not in candidates:
            candidates.append(h)
    registry_meta = load_registry_meta()
    try:
        data = _get_json(REGISTRY_URL, timeout=10)
        for _name, info in data:
            if isinstance(info, dict):
                uri = info.get("uri", "")
                if uri.startswith("https://"):
                    host = uri.replace("https://", "").rstrip("/")
                    if host not in candidates:
                        candidates.append(host)
    except Exception:
        pass  # loud-ok: best-effort host extraction, other candidate sources follow
    # Probe api-enabled, high-uptime hosts first — saves wasted probes on
    # instances whose operator disabled the API (403 despite 99% uptime).
    if registry_meta:
        candidates.sort(key=_registry_sort_key)

    working: List[str] = []
    with ThreadPoolExecutor(max_workers=8) as ex:
        for host, ok in zip(
            candidates, ex.map(lambda h: _probe_instance(h, timeout), candidates)
        ):
            if ok:
                working.append(host)
                if len(working) >= limit:
                    break
    return working


def get_instances() -> List[str]:
    """Probe order, most-likely-working first:
    1. fresh cache (discovery survivors, promoted host in front)
    2. hosts with recent real-world success from the health history
    3. the static cold-start pool
    A stale or dead cache must never shadow the fallbacks. On cache-miss,
    probe for fresh instances and cache the survivors.
    YOUTUBE_HOSTS (comma-separated) overrides everything — deterministic
    testing and debugging against a local fixture."""
    override = os.environ.get("YOUTUBE_HOSTS", "").strip()
    if override:
        return [h.strip() for h in override.split(",") if h.strip()]
    cached = load_cached_instances()
    ranked: List[str] = []
    for h in cached + _ranked_good_hosts() + KNOWN_INSTANCES:
        if h not in ranked:
            ranked.append(h)
    if cached:
        return ranked
    discovered = discover_instances()
    if discovered:
        save_cached_instances(discovered)
        for h in discovered:
            _record_stat(h, ok=True)
        return discovered + [h for h in ranked if h not in discovered]
    return ranked


def _cache_writes_enabled() -> bool:
    """YOUTUBE_HOSTS override = deterministic mode: never touch the live cache."""
    return not os.environ.get("YOUTUBE_HOSTS", "").strip()


def promote_instance(host: str) -> None:
    """Move a just-successful host to the front of the cache (write-through,
    so the next call starts with a known-healthy instance)."""
    if not _cache_writes_enabled():
        return
    cached = load_cached_instances()
    if host in cached:
        cached.remove(host)
    save_cached_instances([host] + cached)
    _record_stat(host, ok=True)


def evict_instances(hosts: List[str]) -> None:
    """Drop dead hosts from the cache so the next call re-probes fresh ones."""
    if not _cache_writes_enabled():
        return
    cached = load_cached_instances()
    kept = [h for h in cached if h not in hosts]
    if kept != cached:
        save_cached_instances(kept)
    for h in hosts:
        _record_stat(h, ok=False)


# ── Host health history (self-maintaining server list) ───────────────────
# Every search records per-host success/failure with timestamps. The probe
# order converges to "what actually works on this machine, most-recent-first"
# — so the effective instance list stays current without manual edits.
# KNOWN_INSTANCES above is only the cold-start seed.

def load_stats() -> Dict[str, Dict[str, float]]:
    try:
        if os.path.exists(STATS_FILE):
            with open(STATS_FILE, "r") as f:
                data = json.load(f)
            if isinstance(data, dict):
                return data
    except (json.JSONDecodeError, OSError):
        pass  # loud-ok: corrupt stats file = no stats, never a search failure
    return {}


def save_stats(stats: Dict[str, Dict[str, float]]) -> None:
    try:
        with open(STATS_FILE, "w") as f:
            json.dump(stats, f)
    except OSError:
        pass  # loud-ok: aux stats write; stats are optional metadata


def _record_stat(host: str, ok: bool) -> None:
    if not _cache_writes_enabled():
        return
    stats = load_stats()
    s = stats.setdefault(host, {"ok": 0, "fail": 0})
    s["ok" if ok else "fail"] = s.get("ok" if ok else "fail", 0) + 1
    s["last_ok" if ok else "last_fail"] = time.time()
    _prune_stats(stats)
    save_stats(stats)


def _prune_stats(stats: Dict[str, Dict[str, float]]) -> None:
    """Forget hosts that haven't succeeded in a long time (rotted entries)."""
    cutoff = time.time() - STATS_KEEP_OK_DAYS * 86400
    for h in list(stats):
        if stats[h].get("last_ok", 0) < cutoff:
            del stats[h]


def _ranked_good_hosts() -> List[str]:
    """Hosts with a success inside STATS_RANK_DAYS, most recent first."""
    cutoff = time.time() - STATS_RANK_DAYS * 86400
    stats = load_stats()
    good = [
        (h, s.get("last_ok", 0))
        for h, s in stats.items()
        if s.get("last_ok", 0) >= cutoff
    ]
    return [h for h, _ in sorted(good, key=lambda x: x[1], reverse=True)]


# ╔ Channel preference store ══════════════════════════════════════════════

def load_channels() -> Dict[str, Dict[str, str]]:
    """Return {'fav': {ucid: name}, 'block': {ucid: name}}."""
    channels: Dict[str, Dict[str, str]] = {"fav": {}, "block": {}}
    section: Optional[str] = None
    if not os.path.exists(CHANNELS_FILE):
        return channels
    try:
        for raw in open(CHANNELS_FILE, encoding="utf-8"):
            line = raw.rstrip("\n")
            if line.startswith("# Favorite"):
                section = "fav"
            elif line.startswith("# Blocked"):
                section = "block"
            elif section and "|" in line:
                body = line.strip().lstrip("- ").strip()
                ucid, _, name = body.partition("|")
                ucid, name = ucid.strip(), name.strip()
                if ucid:
                    channels[section][ucid] = name
    except OSError:
        pass  # loud-ok: channels file only affects display names
    return channels


def save_channels(channels: Dict[str, Dict[str, str]]) -> None:
    os.makedirs(os.path.dirname(CHANNELS_FILE), exist_ok=True)
    out: List[str] = ["# Favorite channels"]
    for ucid, name in channels["fav"].items():
        out.append(f"{ucid} | {name}")
    out += ["", "# Blocked channels"]
    for ucid, name in channels["block"].items():
        out.append(f"{ucid} | {name}")
    try:
        with open(CHANNELS_FILE, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
    except OSError as e:
        print(f"Error: could not write {CHANNELS_FILE}: {e}", file=sys.stderr)


def resolve_channel(name_or_id: str) -> Optional[Tuple[str, str]]:
    """Resolve a channel name (or pass through a UCID) → (ucid, name)."""
    s = (name_or_id or "").strip()
    if re.match(r"^UC[A-Za-z0-9_-]{10,}$", s):
        return (s, s)
    for host in get_instances():
        try:
            data = _get_json(
                _api(host, f"search?q={urllib.parse.quote(s)}&type=channel"), timeout=10
            )
            for ch in data if isinstance(data, list) else []:
                if ch.get("authorId"):
                    return (ch["authorId"], ch.get("author", s))
        except Exception:
            continue
    return None


# ╔ Invidious search primitives ═══════════════════════════════════════════

def search_instance(
    host: str,
    query: str,
    num: int,
    api_sort: str = "relevance",
    duration: Optional[str] = None,
    features: Optional[str] = None,
    region: Optional[str] = None,
    errors: Optional[Dict[str, str]] = None,
) -> Optional[List[Dict[str, Any]]]:
    params: Dict[str, str] = {"q": query, "type": "video", "sort_by": api_sort}
    if duration:
        params["duration"] = duration
    if features:
        params["features"] = features
    if region:
        params["region"] = region
    url = _api(host, f"search?{urllib.parse.urlencode(params)}")
    # First try with the skill UA; on failure retry with a browser UA
    # (some instances 403 non-browser agents but serve the API fine).
    last_err = ""
    for ua in (UA, BROWSER_UA):
        try:
            data = _get_json(url, timeout=8, ua=ua)
            if isinstance(data, list) and data:
                valid = [v for v in data if v.get("title") or v.get("videoId")]
                if valid:
                    return valid[:num]
                last_err = "empty result list"
            elif isinstance(data, list):
                last_err = "empty result list"
            else:
                last_err = "unexpected response shape"
        except Exception as e:
            last_err = f"{type(e).__name__}: {str(e)[:80]}"
    if errors is not None:
        errors[host] = last_err
    return None


def search_channel(host: str, ucid: str, query: str, num: int) -> Optional[List[Dict[str, Any]]]:
    """Search within a channel (/channels/{ucid}/search). Empty query → latest videos."""
    if query:
        url = _api(host, f"channels/{ucid}/search?{urllib.parse.urlencode({'q': query, 'type': 'video'})}")
    else:
        url = _api(host, f"channels/{ucid}/videos")
    try:
        data = _get_json(url)
        vids = data if query else data.get("videos", []) if isinstance(data, dict) else data
        if isinstance(vids, list) and vids:
            return [v for v in vids if v.get("videoId")][:num]
    except Exception:
        return None
    return None


def video_id_from_url(s: str) -> str:
    m = VIDEO_ID_RE.search(s)
    return m.group(1) if m else s.strip()


# ╔ yt-dlp search backend (not anonymous: fallback or --backend ytdlp) ══
# Two-stage design (issue youtube-ytdlp-rewrite, validated live 2026-10-23:
# ytsearch30 flat = 2.1s / 44 fields):
#   1. flat pool  — ytsearch{pool} --flat-playlist: all fields except dates
#   2. enrich     — full extraction ONLY for hard-filter survivors (dates for
#                   the --fresh filter + recency scoring, age_limit for 🔒)
# Privacy: unlike Invidious, your OWN IP queries YouTube (references/privacy.md).

def _parse_upload_date(s: Any) -> Optional[int]:
    """yt-dlp 'upload_date' is YYYYMMDD; 'timestamp' (unix) is preferred."""
    if isinstance(s, (int, float)) and s > 0:
        return int(s)
    if isinstance(s, str) and re.fullmatch(r"\d{8}", s):
        import calendar
        try:
            return calendar.timegm(time.strptime(s, "%Y%m%d"))
        except ValueError:
            return None
    return None


def _ytdlp_to_video(d: Dict[str, Any], enrich: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Normalize a flat/full yt-dlp dump into the Invidious video shape the<arg_value><b88a6f17>Normalize a flat/full yt-dlp dump into the Invidious video shape the
    filter/score pipeline already speaks (videoId, title, author, authorId,
    viewCount, lengthSeconds, published, isAgeLimited)."""
    e = enrich or {}
    age = e.get("age_limit", d.get("age_limit"))
    return {
        "videoId": d.get("id") or "",
        "title": d.get("title") or "",
        "author": d.get("channel") or d.get("uploader") or "",
        "authorId": d.get("channel_id") or "",
        "viewCount": _to_int(d.get("view_count") or 0),
        "lengthSeconds": _to_int(d.get("duration") or 0),
        "published": _parse_upload_date(e.get("timestamp") or e.get("upload_date")
                                        or d.get("timestamp") or d.get("upload_date")),
        "isAgeLimited": bool(age and age > 0) or d.get("availability") == "need_auth",
        "liveContent": bool(d.get("is_live")),
    }


def _ytdlp_flat(query: str, pool: int) -> List[Dict[str, Any]]:
    """Stage 1: flat search — fast, complete on fields, no dates."""
    import subprocess
    try:
        proc = subprocess.run(
            ["yt-dlp", "--flat-playlist", "--dump-json", "--no-warnings",
             f"ytsearch{pool}:{query}"],
            capture_output=True, text=True, timeout=120,
        )
    except FileNotFoundError:
        sys.exit("error: --backend ytdlp needs yt-dlp on PATH (e.g. `brew install yt-dlp`)")
    except subprocess.TimeoutExpired:
        return []
    if proc.returncode != 0:
        err = (proc.stderr or "").strip().splitlines()
        print(f"error: yt-dlp search failed (exit {proc.returncode})\n"
              + "\n".join(err[-3:]), file=sys.stderr)
        return []
    out: List[Dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(d, dict) and d.get("id"):
            out.append(d)
    return out


def _ytdlp_enrich(video_ids: List[str], max_workers: int = 6) -> Dict[str, Dict[str, Any]]:
    """Stage 2: full extraction for exactly the survivors (~5s each, parallel)
    — yields timestamp/upload_date (age filter + recency score) and age_limit (🔒)."""
    import subprocess
    from concurrent.futures import ThreadPoolExecutor

    def one(vid: str) -> Tuple[str, Optional[Dict[str, Any]]]:
        try:
            proc = subprocess.run(
                ["yt-dlp", "--dump-json", "--no-download", "--no-warnings",
                 f"https://www.youtube.com/watch?v={vid}"],
                capture_output=True, text=True, timeout=60,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                d = json.loads(proc.stdout.strip().splitlines()[0])
                return vid, {"timestamp": d.get("timestamp"),
                             "upload_date": d.get("upload_date"),
                             "age_limit": d.get("age_limit"),
                             "captions": bool(d.get("automatic_captions")
                                              or set(d.get("subtitles") or {}) - {"live_chat"})}
        except Exception:
            pass  # loud-ok: enrichment is best-effort; missing date = unknown age
        return vid, None

    with ThreadPoolExecutor(max_workers=max_workers) as ex:
        return {vid: e for vid, e in ex.map(one, video_ids) if e}


def ytdlp_search(query: str, pool: int,
                 hard_filter: Callable[[Dict[str, Any]], bool]) -> List[Dict[str, Any]]:
    """Full yt-dlp search: flat pool → hard filter (no-date fields) →
    enrich survivors → normalized video dicts for the shared pipeline.
    `hard_filter(video_dict) -> bool` runs on the NORMALIZED shape."""
    flat = _ytdlp_flat(query, pool)
    if not flat:
        return []
    videos = [_ytdlp_to_video(d) for d in flat]
    survivors = [v for v in videos if hard_filter(v)]
    if not survivors:
        return videos  # nothing survived — return the raw pool; the pipeline's
        # own report explains that filters were too strict
    enrich = _ytdlp_enrich([v["videoId"] for v in survivors])
    for v in survivors:
        e = enrich.get(v["videoId"])
        if e:
            # merge ONLY the enriched fields — a full _ytdlp_to_video({"id": …})
            # would zero title/views/duration (bug caught by the live smoke)
            v["published"] = _parse_upload_date(e.get("timestamp") or e.get("upload_date"))
            age = e.get("age_limit")
            v["isAgeLimited"] = bool(age and age > 0)
            v["captions"] = e.get("captions")
    return videos


# ╔ Deep-mode scoring + filtering ════════════════════════════════════════

def passes_filters(
    v: Dict[str, Any],
    now: float,
    min_views: int,
    max_age_s: Optional[float],
    min_duration_s: int,
    max_duration_s: Optional[int],
    blocked: Dict[str, str],
    exclude_channels: List[str],
) -> bool:
    if _to_int(v.get("viewCount", 0)) < min_views:
        return False
    ls = _to_int(v.get("lengthSeconds", 0))
    if ls < min_duration_s:
        return False
    if max_duration_s is not None and ls > max_duration_s:
        return False
    if max_age_s is not None:
        pub = v.get("published")
        if isinstance(pub, (int, float)) and pub > 0 and (now - pub) > max_age_s:
            return False
    # Channel exclusions: blocked store (by UCID) + per-query --exclude-channel.
    author_id = v.get("authorId", "")
    if author_id and author_id in blocked:
        return False
    author = (v.get("author") or "").lower()
    if author_id and any(author_id.lower() == x.lower() for x in exclude_channels):
        return False
    if author and any(x.lower() in author for x in exclude_channels):
        return False
    return True


def score_video(
    v: Dict[str, Any],
    rank: int,
    total: int,
    now: float,
    weights: Tuple[float, float, float, float],
    favs: Dict[str, str],
) -> float:
    w_rec, w_views, w_dur, w_rel = weights
    pub = v.get("published")
    recency = 0.0
    if isinstance(pub, (int, float)) and pub > 0:
        age_days = max(0.0, (now - pub) / 86400.0)
        recency = 0.5 ** (age_days / RECENCY_HALFLIFE_DAYS)
    vc = _to_int(v.get("viewCount", 0))
    views = min(1.0, math.log10(max(1, vc)) / 6.0) if vc > 0 else 0.0
    ls = _to_int(v.get("lengthSeconds", 0))
    duration = min(1.0, ls / 3600.0) if ls > 0 else 0.0
    relevance = 1.0 - (rank / max(1, total))
    score = recency * w_rec + views * w_views + duration * w_dur + relevance * w_rel
    if v.get("authorId") and v["authorId"] in favs:
        score *= FAV_BOOST
    return score


# ╔ The list artifact (./lists/<slug>.md) ═════════════════════════════════

VIDEO_ID_RE = re.compile(
    r"(?:youtube\.com/(?:watch\?(?:[^\s)#]*&)?v=|shorts/|live/)|youtu\.be/|/embed/)([A-Za-z0-9_-]{6,})")
UCID_RE = re.compile(r"ucid:(UC[A-Za-z0-9_-]+)")


def _is_age_restricted(v: Dict[str, Any]) -> bool:
    """Detect age-restricted videos across Invidious field variants."""
    if v.get("isAgeLimited") or v.get("ageLimited"):
        return True
    flags = v.get("flags") or []
    if isinstance(flags, list) and any("age" in str(f).lower() for f in flags):
        return True
    return False


def entry_line(v: Dict[str, Any], now: float, score: Optional[float] = None) -> str:
    title = v.get("title", "Untitled")
    vid = v.get("videoId", "")
    author = v.get("author", "Unknown")
    ucid = v.get("authorId", "")
    score_str = f" ★{score:.2f}" if score is not None else ""
    ucid_str = f" ucid:{ucid}" if ucid else ""
    age_str = " 🔒 age-restricted" if _is_age_restricted(v) else ""
    return (
        f"- [**{title}**](https://www.youtube.com/watch?v={vid}) — {author}"
        f" · {format_duration(v.get('lengthSeconds', 0))}"
        f" · {format_views(v.get('viewCount', 0))}"
        f" · {format_age(v.get('published', 0), now)}{score_str}{ucid_str}{age_str}"
    )


def save_list(path: str, header: List[str], sections: List[Tuple[str, List[Tuple[str, str]]]],
              now: float) -> str:
    """Create the list, or add to it: an existing list was curated by hand and is never rewritten.

    `sections` holds (heading, [(video_id, entry line)]). Entries the list does not know yet go
    under a heading of their own, which `vtd transcript --list` (Picks only) leaves alone.
    Returns a one-line report."""
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    if not os.path.exists(path):
        out = list(header)
        for title, rows in sections:
            if rows:
                out += ["", f"## {title}"] + [line for _vid, line in rows]
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(out) + "\n")
        return f"New list, {sum(len(rows) for _t, rows in sections)} videos."
    with open(path, encoding="utf-8") as f:
        text = f.read()
    known = {vid for _ln, _raw, vid, _u in parse_list_entries(text)}
    rows = [row for _t, section in sections for row in section]
    new = [line for vid, line in rows if vid not in known]
    if new:
        heading = f"## New candidates {time.strftime('%Y-%m-%d', time.localtime(now))}"
        with open(path, "a", encoding="utf-8") as f:
            f.write(("" if text.endswith("\n") else "\n") + "\n".join(["", heading, *new]) + "\n")
    return (f"List existed and was kept: {len(new)} new added at the end, "
            f"{len(rows) - len(new)} already in it.")


def parse_list_entries(text: str) -> Iterator[Tuple[int, str, str, str]]:
    """Yield (lineno, raw, video_id, ucid) for every entry that carries a video URL."""
    for i, raw in enumerate(text.splitlines()):
        m = VIDEO_ID_RE.search(raw)
        if not m:
            continue
        um = UCID_RE.search(raw)
        yield (i, raw, m.group(1), um.group(1) if um else "")


def entry_channel(raw: str) -> str:
    """Extract the channel name from an entry line: '... ) — Channel · dur · ...'."""
    m = re.search(r"\]\(https?://[^)\s]*\)\s*—\s*(.+?)\s+·", raw)
    return m.group(1).strip() if m else ""


def resolve_list_path(name: Optional[str]) -> Optional[str]:
    """Resolve a list by bare name (with/without .md) or path; default = newest in ./lists/."""
    if name:
        p = name if os.path.isabs(name) or os.sep in name else os.path.join(LISTS_DIR, name)
        if not p.endswith(".md"):
            p += ".md"
        return p if os.path.exists(p) else None
    if not os.path.isdir(LISTS_DIR):
        return None
    mds = [os.path.join(LISTS_DIR, f) for f in os.listdir(LISTS_DIR) if f.endswith(".md")]
    return max(mds, key=os.path.getmtime) if mds else None


# ╔ Stdout output (legacy / --stdout) ════════════════════════════════════

def print_results(results: List[Dict[str, Any]], now: float, show_score: bool = False,
                  scored: Optional[List[Tuple[float, Dict[str, Any]]]] = None) -> None:
    for i, video in enumerate(results):
        score_str = f" ★{scored[i][0]:.2f}" if show_score and scored else ""
        print(
            f"- [**{video.get('title', 'Untitled')}**](https://www.youtube.com/watch?v={video.get('videoId', '')})"
            f" — {video.get('author', 'Unknown')}{score_str}"
            f" — {format_views(video.get('viewCount', 0))}"
            f" — {format_age(video.get('published', 0), now)}"
            f" — {format_duration(video.get('lengthSeconds', 0))}"
        )


# ╔ Search + list building ════════════════════════════════════════════

def report_search_failure(
    dead: List[str],
    errors: Dict[str, str],
    filtered_hosts: List[Tuple[str, int]],
) -> None:
    """Fail loud: name the dead hosts, name the filtered-away hosts, and give
    the exact next command for each case. Exit code stays 1 (caller)."""
    print("Error: youtube search failed.", file=sys.stderr)
    if dead:
        print(f"  {len(dead)} instance(s) never answered:", file=sys.stderr)
        for h in dead:
            reason = errors.get(h, "no response")
            print(f"    ✗ {h} — {reason}", file=sys.stderr)
    if filtered_hosts:
        fetched = sum(n for _, n in filtered_hosts)
        print(
            f"  {len(filtered_hosts)} healthy instance(s) returned {fetched} videos, "
            f"but 0 passed your filters:",
            file=sys.stderr,
        )
        for h, n in filtered_hosts:
            print(f"    ⚠ {h} — {n} fetched, 0 survived", file=sys.stderr)
        print("  Widen the search, e.g.:", file=sys.stderr)
        print("    --fresh all        (drop the 18-month age cap)", file=sys.stderr)
        print("    --any-length       (include short videos)", file=sys.stderr)
        print("    --min-views 100    (lower the view floor)", file=sys.stderr)
        print("    --pool 50          (fetch a bigger candidate pool)", file=sys.stderr)
    if dead:
        print("  Replace the dead instances (re-probe the pool):", file=sys.stderr)
        print("    youtube --discover", file=sys.stderr)

def _finish_search(args, scored: List[Tuple[float, Dict[str, Any]]], now: float,
                   pool_size: int, channel_ucid: Optional[str] = None,
                   promote_host: Optional[str] = None) -> int:
    """Shared tail of every search backend: picks/candidates → stdout or list."""
    picks = scored[: args.num]
    candidates = scored[args.num:]

    if args.verbose:
        print(f"Pool {pool_size} unique videos, passed {len(scored)}, "
              f"picks {len(picks)}, candidates {len(candidates)}.", file=sys.stderr)

    # Fail loud: fewer picks than asked for — say so, don't go quiet.
    if len(picks) < args.num:
        print(f"Note: only {len(picks)}/{args.num} passed the filters "
              f"(pool {pool_size} unique, preset {args.preset}) — "
              "loosen --fresh/--min-views/--min-duration or raise --pool "
              "for more.", file=sys.stderr)

    if promote_host:
        promote_instance(promote_host)

    if args.stdout:
        print_results([v for _, v in picks], now, show_score=args.verbose, scored=picks)
        return 0

    # Auto-save list.
    slug = slugify(args.save) if args.save else slugify(args.query)
    path = os.path.join(LISTS_DIR, f"{slug}.md")
    meta = (f"_Search: {time.strftime('%Y-%m-%d', time.localtime(now))} · "
            f"pool {pool_size} · preset {args.preset} · "
            f"`{args.query}`" + (f" · channel:{channel_ucid}" if channel_ucid else "") + "_")

    def rows(items: List[Tuple[float, Dict[str, Any]]]) -> List[Tuple[str, str]]:
        return [(v.get("videoId", ""), entry_line(v, now, score=score)) for score, v in items]

    report = save_list(path, [f"# {args.query or slug}", meta],
                       [("Picks", rows(picks)), ("Candidates", rows(candidates))], now)
    print(path)
    print(report)
    for _vid, line in rows(picks[:3]):   # preview: what this search found
        print(line)
    return 0


def _backend_order(requested: str, has_channel: bool = False, has_hosts_env: bool = False,
                   has_ytdlp: Optional[bool] = None) -> List[str]:
    """Backends to try, in order.

    `auto` prefers the anonymous one and names the switch to yt-dlp when it comes to that.
    An explicit backend stands alone: whoever asked for Invidious must never end up at YouTube
    with their own IP. The same holds for pinned hosts (YOUTUBE_HOSTS); channel searches
    only exist on Invidious."""
    if requested != "auto":
        return [requested]
    if has_channel or has_hosts_env:
        return ["invidious"]
    if has_ytdlp is None:
        has_ytdlp = shutil.which("yt-dlp") is not None
    return ["invidious", "ytdlp"] if has_ytdlp else ["invidious"]


class Found:
    """What a search came up with, ranked best first."""

    def __init__(self, scored: List[Tuple[float, Dict[str, Any]]], pool_size: int,
                 channel_ucid: Optional[str] = None, host: Optional[str] = None) -> None:
        self.scored, self.pool_size = scored, pool_size
        self.channel_ucid, self.host = channel_ucid, host


def find_videos(args: argparse.Namespace, now: float) -> Optional[Found]:
    """Search, filter and rank. None = nothing found, already reported on stderr.

    Deep mode brings default filters (length, age, views). `--rank` drops the defaults, but
    filters given explicitly and blocked channels count in every mode."""
    if args.anonymous:
        if args.backend == "ytdlp":
            print("error: --anonymous and --backend ytdlp contradict each other", file=sys.stderr)
            return None
        args.backend = "invidious"
    raw_mode = args.rank is not None
    channels = load_channels()
    blocked = channels["block"]
    favs = {} if args.no_favs else channels["fav"]
    weights = PRESETS[args.preset]
    fetch_n = max(args.pool, args.num)

    min_views = args.min_views if args.min_views is not None else (0 if raw_mode else DEFAULT_MIN_VIEWS)
    max_age = parse_age_spec(args.fresh if args.fresh is not None
                             else ("all" if raw_mode else DEFAULT_MAX_AGE))
    min_duration = args.min_duration if args.min_duration is not None else (
        0 if raw_mode or args.any_length else DEFAULT_MIN_DURATION_S)
    exclude_channels = [c.strip() for c in args.exclude_channel if c.strip()]

    def passes(v: Dict[str, Any], age: Optional[float] = max_age) -> bool:
        return passes_filters(v, now, min_views, age, min_duration, args.max_duration,
                              blocked, exclude_channels)

    def rank(pool: List[Dict[str, Any]]) -> List[Tuple[float, Dict[str, Any]]]:
        hits = [v for v in pool if passes(v)]
        undated = sum(1 for v in hits if not v.get("published"))
        if undated and (max_age is not None or args.rank == "date"):
            print(f"Note: {undated} of {len(hits)} videos have no known date — "
                  "their age is not checked (shown as 'unknown age').", file=sys.stderr)
        if raw_mode:
            key = {"date": "published", "views": "viewCount"}.get(args.rank)
            if key:
                hits.sort(key=lambda v: _to_int(v.get(key)), reverse=True)
            return [(0.0, v) for v in hits]
        scored = [(score_video(v, n, len(hits), now, weights, favs), v) for n, v in enumerate(hits)]
        return sorted(scored, key=lambda sv: sv[0], reverse=True)

    # Resolve --channel (name → UCID) once.
    channel_ucid: Optional[str] = None
    if args.channel:
        if args.backend == "ytdlp":
            print("error: --channel with --backend ytdlp is not supported (yet) — "
                  "use --backend invidious for channel searches", file=sys.stderr)
            return None
        resolved = resolve_channel(args.channel)
        if not resolved:
            print(f"Error: could not resolve channel {args.channel!r}", file=sys.stderr)
            return None
        channel_ucid = resolved[0]
        if args.verbose:
            print(f"Channel: {resolved[1]} ({resolved[0]})", file=sys.stderr)
        for flag, given in (("--captions", args.captions), ("--region", args.region)):
            if given:
                print(f"Warning: {flag} has no effect together with --channel.", file=sys.stderr)
    if args.verbose:
        print(f"Mode: {'rank=' + args.rank if raw_mode else 'preset=' + args.preset} pool={fetch_n} "
              f"top={args.num} captions={args.captions} region={args.region or '-'} "
              f"favs={len(favs)} blocked={len(blocked)}", file=sys.stderr)

    order = _backend_order(args.backend, has_channel=bool(channel_ucid),
                           has_hosts_env=not _cache_writes_enabled())

    def via_ytdlp() -> Optional[Found]:
        if args.verbose:
            print("Trying yt-dlp (youtube.com) — see references/privacy.md", file=sys.stderr)
        # Dates and captions are only known after the enrichment, so they are filtered after it.
        pool = ytdlp_search(args.query, fetch_n, lambda v: passes(v, None))
        if not pool:
            print("error: yt-dlp returned nothing (query too exotic, or yt-dlp outdated — "
                  "try `yt-dlp -U`)", file=sys.stderr)
            return None
        if args.region:
            print("Warning: --region has no effect with yt-dlp.", file=sys.stderr)
        if args.rank in ("rating", "ranking"):
            print(f"Warning: --rank {args.rank} is not available with yt-dlp — "
                  "sorted by relevance.", file=sys.stderr)
        scored = rank([v for v in pool if v.get("captions")] if args.captions else pool)
        if not scored:
            report_search_failure(dead=[], errors={},
                                  filtered_hosts=[("yt-dlp (youtube.com)", len(pool))])
            return None
        return Found(scored, len(pool))

    if order == ["ytdlp"]:
        return via_ytdlp()

    api_sort = {"date": "upload_date", "views": "view_count", "rating": "rating",
                "ranking": "rating"}.get(args.rank or "", "relevance")
    duration = "2" if min_duration >= DEFAULT_MIN_DURATION_S else None  # "2" = longer than 20 min
    dead: List[str] = []
    errors: Dict[str, str] = {}
    filtered_hosts: List[Tuple[str, int]] = []  # (host, fetched) — alive, filters killed all
    # Top-up: results are merged across hosts (deduped by videoId) until the
    # filters pass `num` — one host's pool often can't satisfy strict filters
    # (fresh 18m + min-views + min-duration), and returning fewer than asked
    # without a word violates fail-loud.
    pool = []
    seen_ids: set = set()
    first_healthy: Optional[str] = None
    # Top-up only from known-healthy hosts (cache / YOUTUBE_HOSTS) — once we
    # hold results, never walk the static cold-start pool for more: it is
    # mostly dead instances, each costing up to 2 x 8s of timeouts.
    hosts = get_instances()
    # With yt-dlp in reserve, dead instances (up to 2 x 8s each) must not stall the search.
    give_up_at = time.monotonic() + ANONYMOUS_BUDGET_S if "ytdlp" in order else None
    topup_hosts = set(load_cached_instances()) if _cache_writes_enabled() else set(hosts)
    for host in hosts:
        if pool and host not in topup_hosts:
            break
        if give_up_at is not None and time.monotonic() > give_up_at:
            break
        if args.verbose:
            print(f"Trying {host}...", file=sys.stderr)
        if channel_ucid:
            result = search_channel(host, channel_ucid, args.query, fetch_n)
        else:
            result = search_instance(host, args.query, fetch_n, api_sort, duration=duration,
                                     features="subtitles" if args.captions else None,
                                     region=args.region, errors=errors)
        if not result:
            dead.append(host)
            if args.verbose and host in errors:
                print(f"  ✗ {host}: {errors[host]}", file=sys.stderr)
            continue
        first_healthy = first_healthy or host
        for v in result:
            vid = v.get("videoId") or ""
            if vid not in seen_ids:
                pool.append(v)
            if vid:
                seen_ids.add(vid)
        passed = sum(1 for v in pool if passes(v))
        if passed == 0:
            filtered_hosts.append((host, len(result)))
        elif passed >= args.num:
            break  # enough — score and return
    scored = rank(pool)
    if not scored:
        # Self-heal: hosts that never answered are dead — evict them from the
        # cache so the next call re-probes. Hosts that answered but whose
        # results were all filtered out stay cached (they're healthy; the
        # filters were just strict for this query).
        evict_instances(dead)
        # Healthy instances whose videos all failed the filters are an answer, no outage:
        # that is no reason to give up anonymity.
        if not pool and "ytdlp" in order:
            print("Note: no anonymous instance answered — searching with yt-dlp instead. "
                  "NOT anonymous: YouTube sees your IP and the query (--anonymous prevents this).",
                  file=sys.stderr)
            return via_ytdlp()
        report_search_failure(dead, errors, filtered_hosts)
        if not channel_ucid:
            print("  Not anonymous, but more reliable (YouTube sees your IP and the query):\n"
                  "    --backend ytdlp", file=sys.stderr)
        return None
    return Found(scored, len(pool), channel_ucid, first_healthy)


def do_search(args: argparse.Namespace) -> int:
    now = time.time()
    found = find_videos(args, now)
    if found is None:
        return 1
    if args.rank is not None:   # raw listing: print only, never saved
        if found.host:
            promote_instance(found.host)
        print_results([v for _, v in found.scored[: args.num]], now)
        return 0
    return _finish_search(args, found.scored, now, pool_size=found.pool_size,
                          channel_ucid=found.channel_ucid, promote_host=found.host)


# ╔ Subcommands ══════════════════════════════════════════════════════════

def cmd_expand(rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="youtube expand", description="Append candidates to a list",
                                allow_abbrev=False,
                                epilog="--more takes the search flags too, e.g. --any-length --fresh all")
    p.add_argument("--like", help="video URL/ID — append more from its channel")
    p.add_argument("--channel", help="channel name/UCID — append that channel's videos")
    p.add_argument("--more", help="run another search and append its results")
    p.add_argument("--list", help="target list name (default: newest in ./lists/)")
    p.add_argument("--num", type=_int_from(1), default=10)
    a, search_flags = p.parse_known_args(rest)
    if search_flags and not a.more:
        p.error(f"unrecognized arguments: {' '.join(search_flags)}")
    if not (a.like or a.channel or a.more):
        p.error("need one of --like / --channel / --more")

    path = resolve_list_path(a.list)
    if not path:
        print("Error: no target list. Run a search first, or pass --list <name>.", file=sys.stderr)
        return 1

    # Decide what to fetch. --like and --channel both resolve to a UCID and pull
    # more from that channel; --more is a fresh topic search. (Invidious's
    # /videos/{id} recommendedVideos is widely blocked, so --like resolves the
    # channel from the list entry's stored ucid: first, /videos/{id} as fallback.)
    ucid: Optional[str] = None
    if a.like:
        vid = video_id_from_url(a.like)
        raw_line = ""
        for _ln, raw, eid, eu in parse_list_entries(open(path, encoding="utf-8").read()):
            if eid == vid:
                ucid = eu
                raw_line = raw
                break
        # Fallback 1: resolve the channel NAME from the entry line (reliable —
        # uses channel search; works when Invidious omits authorId).
        if not ucid and raw_line:
            name = entry_channel(raw_line)
            if name:
                resolved = resolve_channel(name)
                if resolved:
                    ucid = resolved[0]
        # Fallback 2: the /videos/{id} endpoint (widely blocked on Invidious).
        if not ucid:
            for host in get_instances():
                try:
                    vd = _get_json(_api(host, f"videos/{vid}"), timeout=8)
                    ucid = vd.get("authorId") or ""
                    if ucid:
                        break
                except Exception:
                    pass  # loud-ok: multi-strategy vqd lookup; empty ucid handled by caller
        if not ucid:
            print("Error: couldn't resolve that video's channel (it's not in the list "
                  "and Invidious /videos is unavailable). Use --channel <name> or --more \"<topic>\".",
                  file=sys.stderr)
            return 1
    elif a.channel:
        resolved = resolve_channel(a.channel)
        if not resolved:
            print(f"Error: could not resolve channel {a.channel!r}", file=sys.stderr)
            return 1
        ucid = resolved[0]

    now = time.time()
    new: List[Dict[str, Any]] = []
    if ucid:
        for host in get_instances():
            new = search_channel(host, ucid, "", a.num) or []
            if new:
                break
        if not new:
            print("Error: found nothing to add.", file=sys.stderr)
            return 1
    else:
        # Same filters, blocked channels and backend as a normal search.
        found = find_videos(search_parser().parse_args(
            [*search_flags, "--num", str(a.num), "--", a.more]), now)
        if found is None:
            return 1
        new = [v for _score, v in found.scored]

    existing = {vid_ for _ln, _raw, vid_, _u in parse_list_entries(open(path, encoding="utf-8").read())}
    additions = [v for v in new if v.get("videoId") not in existing][: a.num]
    if not additions:
        print(f"Nothing new to add (all {len(new)} already in the list).")
        return 0
    with open(path, "a", encoding="utf-8") as f:
        f.write("\n## Expanded\n\n")
        for v in additions:
            f.write(entry_line(v, now) + "\n")
    print(f"Appended {len(additions)} new to {path}")
    return 0


def cmd_exclude(rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="youtube exclude", description="Bulk-remove entries from a list")
    p.add_argument("--channel", action="append", default=[], help="channel name or UCID (repeatable)")
    p.add_argument("--list", help="target list name (default: newest in ./lists/)")
    a = p.parse_args(rest)
    if not a.channel:
        p.error("need --channel (name or UCID)")
    path = resolve_list_path(a.list)
    if not path:
        print("Error: no target list.", file=sys.stderr)
        return 1
    terms = [c.lower() for c in a.channel]
    lines = open(path, encoding="utf-8").read().splitlines()
    kept: List[str] = []
    dropped: List[str] = []
    for raw in lines:
        if not VIDEO_ID_RE.search(raw):
            kept.append(raw)
            continue
        um = UCID_RE.search(raw)
        ucid = um.group(1).lower() if um else ""
        channel = entry_channel(raw)   # never the title: it often names other channels
        if (ucid and ucid in terms) or any(t in channel.lower() for t in terms):
            dropped.append(channel or ucid)
        else:
            kept.append(raw)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(kept).rstrip() + "\n")
    print(f"Removed {len(dropped)} entr{'y' if len(dropped) == 1 else 'ies'} from {path}")
    for name in sorted(set(dropped)):
        print(f"  {dropped.count(name)} × {name}")
    return 0


def cmd_dedup(rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="youtube dedup", description="Remove duplicate videos (by ID) from a list")
    p.add_argument("--list", help="target list name (default: newest in ./lists/)")
    a = p.parse_args(rest)
    path = resolve_list_path(a.list)
    if not path:
        print("Error: no target list.", file=sys.stderr)
        return 1
    lines = open(path, encoding="utf-8").read().splitlines()
    seen, kept, dropped = set(), [], 0
    for raw in lines:
        m = VIDEO_ID_RE.search(raw)
        if not m:
            kept.append(raw)
            continue
        if m.group(1) in seen:
            dropped += 1
        else:
            seen.add(m.group(1))
            kept.append(raw)
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(kept).rstrip() + "\n")
    print(f"Removed {dropped} duplicate{'s' if dropped != 1 else ''} from {path}")
    return 0


def cmd_channel(rest: List[str]) -> int:
    p = argparse.ArgumentParser(prog="youtube channel", description="Manage favourite/blocked channels")
    g = p.add_mutually_exclusive_group()
    g.add_argument("--fav", help="add a channel to favourites (name or UCID)")
    g.add_argument("--block", help="add a channel to the blocklist (name or UCID)")
    p.add_argument("--list", action="store_true", help="show current favourites/blocks")
    a = p.parse_args(rest)
    channels = load_channels()
    if a.list or not (a.fav or a.block):
        fav = channels["fav"]
        block = channels["block"]
        print("~/.config/youtube-skill/channels.md")
        print(f"Favourites ({len(fav)}):")
        for ucid, name in fav.items():
            print(f"  {ucid} | {name}")
        print(f"Blocked ({len(block)}):")
        for ucid, name in block.items():
            print(f"  {ucid} | {name}")
        return 0
    target = a.fav or a.block
    bucket = "fav" if a.fav else "block"
    resolved = resolve_channel(target)
    if not resolved:
        print(f"Error: could not resolve channel {target!r}", file=sys.stderr)
        return 1
    ucid, name = resolved
    channels[bucket][ucid] = name
    # If it's in the opposite bucket, remove it.
    opp = "block" if bucket == "fav" else "fav"
    channels[opp].pop(ucid, None)
    save_channels(channels)
    verb = "Favourited" if bucket == "fav" else "Blocked"
    print(f"{verb} {name} ({ucid})")
    return 0


# ╔ Main / dispatch ═══════════════════════════════════════════════════════

def cmd_hosts(rest: List[str]) -> int:
    """youtube hosts [--probe] — which instances are alive.
    Default: cached view (cache + health history, no network).
    --probe: parallel health-check of every known host (alive/dead + latency);
    survivors are written back to cache+stats."""
    p = argparse.ArgumentParser(prog="youtube hosts", description="Show instance health")
    p.add_argument("--probe", action="store_true", help="Actively probe every known host (network)")
    a = p.parse_args(rest)

    now = time.time()
    stats = load_stats()
    reg = load_registry_meta()

    def fmt_reg(host: str) -> str:
        m = reg.get(host, {})
        up = m.get("uptime")
        api = m.get("api")
        region = m.get("region") or "??"
        ups = f"{up:5.1f}%" if isinstance(up, (int, float)) else "  n/a "
        apis = "api:yes" if api else ("api:NO" if api is False else "api:?")
        return f"{ups} {apis:7} {region:2}"

    def fmt_age(ts: Optional[float]) -> str:
        if not ts:
            return "never"
        d = (now - ts) / 86400.0
        return f"{d:.1f}d ago" if d >= 1 else f"{int((now - ts) / 3600.0)}h ago"

    if a.probe:
        from concurrent.futures import ThreadPoolExecutor

        override = os.environ.get("YOUTUBE_HOSTS", "").strip()
        hosts = ([h.strip() for h in override.split(",") if h.strip()] if override
                 else list(dict.fromkeys(load_cached_instances() + _ranked_good_hosts()
                                         + KNOWN_INSTANCES)))

        def probe(host: str) -> Tuple[str, bool, float]:
            t0 = time.time()
            return host, _probe_instance(host, 6), (time.time() - t0) * 1000.0

        alive: List[str] = []
        with ThreadPoolExecutor(max_workers=8) as ex:
            for host, ok, ms in ex.map(probe, hosts):
                st = stats.get(host, {})
                stx = f"ok={int(st.get('ok', 0)):4} fail={int(st.get('fail', 0)):3}"
                print(f"  {'✓' if ok else '✗'} {host:32} "
                      f"{'alive %5.0f ms' % ms if ok else 'dead       -'}   {fmt_reg(host)}  {stx}")
                if ok:
                    alive.append(host)
        print(f"{len(alive)}/{len(hosts)} alive  (reg: uptime=30d avg, api=operator flag)")
        if alive and _cache_writes_enabled():
            save_cached_instances(alive)
            for h in alive:
                _record_stat(h, ok=True)
        return 0

    # Cached view: cache first, then history hosts not already listed.
    cached = load_cached_instances()
    hosts = cached + [h for h in _ranked_good_hosts() if h not in cached]
    if not hosts:
        print("No cached instances — run: youtube hosts --probe")
        return 0
    print(f"{'HOST':32} {'SOURCE':8} {'REGISTRY':20} {'LAST OK':10} STATS")
    for h in hosts:
        st = stats.get(h, {})
        src = "cached" if h in cached else "history"
        print(f"{h:32} {src:8} {fmt_reg(h):20} {fmt_age(st.get('last_ok')):10} "
              f"ok={int(st.get('ok', 0))} fail={int(st.get('fail', 0))}")
    print("Active health check: youtube hosts --probe  (reg: uptime=30d avg, api=operator flag)")
    return 0


# ╔ Playlist import (yt-dlp backend) ════════════════════════════════════

def _playlist_target(raw: str) -> str:
    """Normalize user input to a canonical playlist URL.

    Accepts: playlist URLs, watch URLs with ?list=…, bare PL…/OL…/RD… ids.
    Raises ValueError on anything that carries no playlist reference."""
    raw = (raw or "").strip()
    m = re.search(r"[?&]list=([A-Za-z0-9_-]+)", raw)
    if m:
        pid = m.group(1)
    elif re.fullmatch(r"[A-Za-z0-9_-]{12,}", raw) and not raw.startswith("http"):
        pid = raw  # bare playlist id
    else:
        raise ValueError(f"no playlist reference found in {raw!r} "
                         "(expected playlist URL, watch URL with ?list=, or a bare PL… id)")
    return f"https://www.youtube.com/playlist?list={pid}"


def _playlist_entry_line(d: Dict[str, Any]) -> str:
    """One list entry from a flat yt-dlp playlist dump line (list format
    contract: watch link + channel · duration · views + ucid token)."""
    vid = d.get("id") or "?"
    url = f"https://www.youtube.com/watch?v={vid}"
    title = d.get("title") or vid
    channel = d.get("channel") or d.get("uploader") or "?"
    dur = format_duration(d.get("duration"))
    views = format_views(d.get("view_count"))
    ucid = d.get("channel_id") or "?"
    return f"- [**{title}**]({url}) — {channel} · {dur} · {views} ucid:{ucid}"


def cmd_playlist_import(rest: List[str]) -> int:
    """youtube playlist-import <url|PL-id> [--save NAME] — import any YouTube
    playlist (own, unlisted, or foreign) into a curatable ./lists/<slug>.md.
    First yt-dlp-backed code path in the skill: complete listings (Invidious
    channel search is query-limited), one flat dump, no metadata enrichment."""
    import subprocess

    p = argparse.ArgumentParser(prog="youtube playlist-import",
                                description="Import a YouTube playlist into a list")
    p.add_argument("playlist", help="playlist URL, watch URL with ?list=, or bare PL… id")
    p.add_argument("--save", help="name the list explicitly (overrides slug)")
    a = p.parse_args(rest)

    try:
        target = _playlist_target(a.playlist)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    try:
        proc = subprocess.run(
            ["yt-dlp", "--flat-playlist", "--dump-json", "--no-warnings", target],
            capture_output=True, text=True, timeout=120,
        )
    except FileNotFoundError:
        print("error: yt-dlp not found on PATH — install it (e.g. `pip install yt-dlp` "
              "or `brew install yt-dlp`)", file=sys.stderr)
        return 1
    except subprocess.TimeoutExpired:
        print("error: yt-dlp timed out after 120s — very large playlist? retry.",
              file=sys.stderr)
        return 1
    if proc.returncode != 0:
        err = (proc.stderr or "").strip().splitlines()
        hint = " — playlist may be private; share/unlist it or use cookies-enabled yt-dlp" \
            if any("Private" in line or "unavailable" in line.lower() for line in err) else ""
        print(f"error: yt-dlp failed (exit {proc.returncode}){hint}\n"
              + "\n".join(err[-3:]), file=sys.stderr)
        return 1

    entries: List[Dict[str, Any]] = []
    meta: Dict[str, Any] = {}
    for line in proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            d = json.loads(line)
        except json.JSONDecodeError:
            continue
        if not isinstance(d, dict):
            continue
        entries.append(d)
        if not meta and d.get("playlist_title"):
            meta = {"title": d.get("playlist_title"),
                    "uploader": d.get("playlist_uploader") or "?",
                    "id": d.get("playlist_id") or "?"}
    if not entries:
        print("error: playlist resolved but contains no videos", file=sys.stderr)
        return 1

    title = meta.get("title") or "playlist"
    slug = slugify(a.save) if a.save else slugify(title)
    out_dir = os.path.join(".", "lists")
    out_path = os.path.join(out_dir, f"{slug}.md")
    now = time.time()
    header = [f"# {slug}",
              f"_Import: {time.strftime('%Y-%m-%d', time.localtime(now))} · playlist:{meta.get('id')} "
              f"\"{title}\" ({meta.get('uploader')}) · {len(entries)} videos_"]
    rows = [(d.get("id") or "", _playlist_entry_line(d)) for d in entries]
    report = save_list(out_path, header, [("Picks", rows)], now)
    print(f"✓ {os.path.abspath(out_path)}  ({len(entries)} videos)")
    print(report)
    for _vid, line in rows[:3]:
        print(f"  {line}")
    if len(entries) > 3:
        print(f"  … +{len(entries) - 3} more")
    return 0


SUBCOMMANDS = {
    "expand": cmd_expand,
    "exclude": cmd_exclude,
    "dedup": cmd_dedup,
    "channel": cmd_channel,
    "hosts": cmd_hosts,
    "playlist-import": cmd_playlist_import,
}


def _int_from(lowest: int) -> Callable[[str], int]:
    """argparse type: whole number, at least `lowest`."""
    def number(text: str) -> int:
        try:
            value = int(text)
        except ValueError:
            value = lowest - 1
        if value < lowest:
            raise argparse.ArgumentTypeError(f"{text!r} — need a whole number from {lowest}")
        return value
    return number


def _age(text: str) -> str:
    """argparse type: an age that parse_age_spec understands."""
    try:
        parse_age_spec(text)
    except ValueError as e:
        raise argparse.ArgumentTypeError(str(e)) from None
    return text


def search_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="youtube",
        description="Search YouTube — find fresh/long/deep content; save a curated list",
    )
    parser.add_argument("query", nargs="?", default="", help="Search query")
    parser.add_argument("--num", type=_int_from(1), default=DEFAULT_NUM, help=f"Picks to surface (default {DEFAULT_NUM})")
    parser.add_argument("--pool", type=_int_from(1), default=DEFAULT_POOL, help=f"Candidates to fetch (default {DEFAULT_POOL})")
    parser.add_argument("--preset", choices=list(PRESETS), default="deep", help="Ranking preset (default deep)")
    parser.add_argument("--rank", choices=["relevance", "date", "views", "rating", "ranking"],
                        default=None, help="Print the pool sorted by one criterion, without deep mode's default filters")
    # Filters — existing
    parser.add_argument("--min-views", type=_int_from(0), help=f"View floor (default {DEFAULT_MIN_VIEWS})")
    parser.add_argument("--fresh", type=_age, help=f"Max age: 3m/1y/2w/14d/all (default {DEFAULT_MAX_AGE})")
    parser.add_argument("--any-length", action="store_true", help="Include shorts")
    # Filters — new
    parser.add_argument("--captions", action="store_true", help="Only videos with subtitles")
    parser.add_argument("--channel", help="Search within a channel (name or UCID)")
    parser.add_argument("--exclude-channel", action="append", default=[], help="Drop a channel (repeatable)")
    parser.add_argument("--min-duration", type=_int_from(0),
                        help=f"Min duration seconds (default {DEFAULT_MIN_DURATION_S})")
    parser.add_argument("--max-duration", type=_int_from(1), help="Max duration seconds")
    parser.add_argument("--region", help="Region code (e.g. US, DE)")
    parser.add_argument("--backend", choices=["auto", "ytdlp", "invidious"], default="auto",
                        help="auto (default): Invidious, anonymous; yt-dlp only if no instance "
                             "answers. invidious: anonymous or nothing. ytdlp: reliable, but "
                             "YouTube sees your IP")
    parser.add_argument("--anonymous", action="store_true",
                        help="Only anonymous: never contact YouTube from your IP, fail instead")
    parser.add_argument("--no-favs", action="store_true", help="Disable favourite-channel boost")
    # Output
    parser.add_argument("--stdout", action="store_true", help="Print to stdout (don't save a list)")
    parser.add_argument("--save", help="Name the list explicitly (overrides slug)")
    parser.add_argument("--discover", action="store_true", help="Re-discover Invidious instances")
    parser.add_argument("-v", "--verbose", action="store_true")
    return parser


def main() -> int:
    raw = sys.argv[1:]
    if raw and raw[0] in SUBCOMMANDS:
        return SUBCOMMANDS[raw[0]](raw[1:])
    parser = search_parser()
    args = parser.parse_args(raw)

    if args.discover:
        discovered = discover_instances()
        if discovered:
            save_cached_instances(discovered)
            for h in discovered:
                _record_stat(h, ok=True)
            print(f"Discovered {len(discovered)} working instances:")
            for inst in discovered:
                print(f"  {inst}")
        else:
            print("No working instances found.")
        return 0

    if not args.query:
        parser.error(f"query is required (or use a subcommand: {'|'.join(SUBCOMMANDS)})")

    return do_search(args)


if __name__ == "__main__":
    sys.exit(main())
