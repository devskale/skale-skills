#!/usr/bin/env python3
"""
Web Search - Unified search with SOTA API and public/private backends.

Auto-detects the ideal available backend for each query:
  Duck API (own server) → private SearXNG → Exa → Brave → Tavily → public SearXNG
with explicit override flags (--exa, --brave, --tavily, --api, --searxng)
and loud, origin-labeled fallback on backend outages.
"""

import argparse
import base64
import datetime
import html
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

# Fix Windows console encoding: reconfigure stdout to UTF-8 so that
# Unicode characters from search results (✓, →, ☎, etc.) don't
# crash on cp1252 terminals.
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        # Fallback: wrap in a TextIOWrapper that won't crash on unencodable chars
        try:
            sys.stdout = io.TextIOWrapper(
                sys.stdout.buffer, encoding='utf-8', errors='replace'
            )
        except Exception:
            pass  # loud-ok: display-encoding fallback for exotic terminals

# Optional dependencies with graceful fallback
try:
    import requests
except ImportError:
    requests = None  # type: ignore

# credgoo is a declared dependency (uv sync installs it into this skill's venv).
# The missing-key message is surfaced through `logging` at DEBUG — silent by
# default, opt-in loud. Configure a DEBUG handler to see "no key" diagnostics.
try:
    from credgoo import get_api_key
except ImportError:
    # Graceful fallback so importing this module never hard-fails when credgoo
    # isn't installed in the running interpreter (e.g. bare `python3` logic tests).
    # The launcher runs under the skill venv, where credgoo exists.
    def get_api_key(service, **kwargs):  # type: ignore
        return None


# =============================================================================
# Configuration
# =============================================================================

EXA_API_URL = "https://api.exa.ai/search"
BRAVE_API_BASE = "https://api.search.brave.com/res/v1"
TAVILY_API_URL = "https://api.tavily.com/search"

# Public SearXNG instances (no auth required). A last resort that rarely works: on 2026-12-31
# none of the 75 instances listed as up on searx.space answered a script with JSON.
PUBLIC_SEARXNG_INSTANCES = [
    "https://searx.be",
    "https://search.rowie.at",
]

# SearXNG categories. The first three exist on other backends too; the rest is SearXNG only.
SHARED_CATEGORIES = ("images", "news", "videos")
SEARXNG_CATEGORIES = SHARED_CATEGORIES + (
    "general", "map", "music", "it", "science", "files", "social media")

# Engines that return icons, not pictures. They crowd out photos unless asked for by --engines.
_ICON_ENGINES = {"devicons", "lucide", "svgrepo", "material icons", "iconify"}

# Private instance (if configured)
PRIVATE_SEARXNG_URL = os.environ.get("SEARXNG_URL", "")

# Ad-click redirect URLs (bing/yahoo engine byproducts since the 2026-09
# ddgs/yahoo primary). Never organic results — strip them client-side.
_AD_URL_MARKERS = (
    "bing.com/aclick",
    "bing.com/aclk",
    "doubleclick.net",
    "google.com/aclk",
)


def filter_ads(results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Drop ad-click redirect rows (bing.com/aclick, doubleclick, ...)."""
    return [
        r for r in results
        if not any(marker in (r.get("href") or r.get("url") or "").lower()
                   for marker in _AD_URL_MARKERS)
    ]


# =============================================================================
# Credentials (Optional)
# =============================================================================

def _key_with_refresh(service: str) -> Optional[str]:
    """credgoo lookup: local cache first, refetch from source on miss/error.

    credgoo's own cache is the freshness authority — it carries a 7-day TTL
    (CREDGOO_CACHE_TTL_SECONDS), so a key added or rotated in the backend is
    picked up automatically. A cache miss therefore means "stale or absent",
    and one refetch is the correct response. No refresh gate lives here on
    purpose: a per-skill gate would need to track the backend's TTL, go stale
    of its own, and starve the second lookup of a multi-key skill.
    """
    try:
        if key := get_api_key(service):
            return key
    except Exception:
        pass  # network hiccup / backend down → try the source once  # loud-ok: next statement retries with no_cache=True; final miss errors loudly at the caller
    try:
        return get_api_key(service, no_cache=True) or None
    except Exception:
        return None  # genuinely unavailable → caller falls back (SearXNG)


def _key_cached_only(service: str) -> Optional[str]:
    """Non-refetching credgoo lookup for fast auto-detect probes.

    Avoids burning network round-trips for optional providers the user never
    configured; explicit flags (--exa/--brave/--tavily) use _key_with_refresh.
    """
    try:
        return get_api_key(service) or None
    except Exception:
        return None


def _resolve_provider_key(
    env_var: str,
    credgoo_names: Tuple[str, ...],
    refresh: bool = False,
) -> Optional[str]:
    """Resolve a provider API key: env var first, then credgoo service names."""
    if val := os.environ.get(env_var):
        return val.strip() or None
    lookup = _key_with_refresh if refresh else _key_cached_only
    for name in credgoo_names:
        if key := lookup(name):
            return key.strip() or None
    return None


def get_exa_api_key(refresh: bool = False) -> Optional[str]:
    """Get Exa API key from EXA_API_KEY env var or credgoo (exa / EXA_API_KEY)."""
    return _resolve_provider_key("EXA_API_KEY", ("exa", "EXA_API_KEY"), refresh=refresh)


def get_brave_api_key(refresh: bool = False) -> Optional[str]:
    """Get Brave Search API key from BRAVE_API_KEY env or credgoo (brave / BRAVE_API_KEY)."""
    return _resolve_provider_key("BRAVE_API_KEY", ("brave", "BRAVE_API_KEY"), refresh=refresh)


def get_tavily_api_key(refresh: bool = False) -> Optional[str]:
    """Get Tavily API key from TAVILY_API_KEY env or credgoo (tavily / TAVILY_API_KEY)."""
    return _resolve_provider_key("TAVILY_API_KEY", ("tavily", "TAVILY_API_KEY"), refresh=refresh)


def get_bearer_token() -> Optional[str]:
    """Get bearer token from env or credgoo. No silent fallbacks."""
    if token := os.environ.get("WEB_SEARCH_BEARER"):
        return token

    return _key_with_refresh("WEB_SEARCH_BEARER")


def _resolve_url(env_key: str, credgoo_key: str) -> str:
    """Resolve a config URL from env var, then credgoo. Empty if unset."""
    if url := os.environ.get(env_key):
        return url
    return (_key_with_refresh(credgoo_key) or "").strip()


def get_duck_api_url() -> str:
    """Duck API base URL: env DUCK_API_URL → credgoo DUCK_API_URL → ''.

    This is the BASE (e.g. https://host/api/duck); the search and news
    endpoints are derived by appending /search and /news.
    """
    return _resolve_url("DUCK_API_URL", "DUCK_API_URL").rstrip("/")


def get_duck_search_url() -> str:
    """Duck search endpoint: {base}/search."""
    base = get_duck_api_url()
    return f"{base}/search" if base else ""


def get_duck_news_url() -> str:
    """Duck news endpoint: {base}/news (optional; empty when base unset)."""
    base = get_duck_api_url()
    return f"{base}/news" if base else ""


def _parse_searxng_cred(cred: str) -> Optional[Dict[str, str]]:
    """Parse a SearXNG credential string (URL or URL@USER@PASS).

    Returns None if the URL part is empty.
    """
    if not cred:
        return None
    parts = cred.split("@", 2)  # the password may contain "@" itself
    url = parts[0]
    if not url:
        return None
    return {
        "url": url,
        "user": parts[1] if len(parts) > 1 else "",
        "pass": parts[2] if len(parts) > 2 else "",
    }


def get_searxng_credentials() -> Optional[Dict[str, str]]:
    """Get SearXNG credentials if configured.

    Returns:
        Dict with url/user/pass keys, or None if nothing is configured.
    """
    # Environment variable: URL or URL@USER@PASS
    if PRIVATE_SEARXNG_URL:
        result = _parse_searxng_cred(PRIVATE_SEARXNG_URL)
        if result:
            return result
        # Fail loud: a set-but-unparseable SEARXNG_URL is a config error,
        # not a reason to silently drop to credgoo/public instances.
        print("Warning: SEARXNG_URL is set but unparseable "
              "(expected URL or URL@USER@PASS) — "  # value not shown: may hold the password
              "ignoring it and trying credgoo/public instances.", file=sys.stderr)

    # Credgoo (no silent fallback to searx.json — that masked failures)
    try:
        cred = get_api_key("searx")
    except Exception as exc:
        print(f"Warning: credgoo lookup for searx failed ({type(exc).__name__}) — "
              f"private SearXNG not used.", file=sys.stderr)
        return None
    if cred:
        result = _parse_searxng_cred(cred)
        if result:
            return result

    return None


# =============================================================================
# Backend Selection (Auto-Detect Ideal Method)
# =============================================================================

def _time_range_letter(args: argparse.Namespace) -> Optional[str]:
    """Normalize --timelimit / --time-range to d|w|m|y."""
    if getattr(args, "timelimit", None):
        return args.timelimit
    if getattr(args, "time_range", None):
        return args.time_range[0]
    return None


def _time_range_word(args: argparse.Namespace) -> Optional[str]:
    """Normalize --time-range / --timelimit to day|week|month|year."""
    if getattr(args, "time_range", None):
        return args.time_range
    mapping = {"d": "day", "w": "week", "m": "month", "y": "year"}
    return mapping.get(getattr(args, "timelimit", None) or "")


def _env_backends() -> Dict[str, bool]:
    """Backends explicitly configured via process environment variables."""
    return {
        "exa": bool(os.environ.get("EXA_API_KEY", "").strip()),
        "brave": bool(os.environ.get("BRAVE_API_KEY", "").strip()),
        "tavily": bool(os.environ.get("TAVILY_API_KEY", "").strip()),
        "duck": bool(os.environ.get("WEB_SEARCH_BEARER", "").strip() and os.environ.get("DUCK_API_URL", "").strip()),
    }


def _available_backends() -> Dict[str, bool]:
    """Probe which optional backends have credentials available right now."""
    return {
        "exa": bool(get_exa_api_key(refresh=False)),
        "brave": bool(get_brave_api_key(refresh=False)),
        "tavily": bool(get_tavily_api_key(refresh=False)),
        "duck": bool(get_bearer_token() and get_duck_api_url()),
        "searxng": True,
        "private_searxng": get_searxng_credentials() is not None,
    }


def select_backend_order(
    args: argparse.Namespace,
    avail: Optional[Dict[str, bool]] = None,
    env_avail: Optional[Dict[str, bool]] = None,
) -> List[str]:
    """Return ordered candidate backends for auto-detect + fallback.

    Precedence:
      1. Explicit CLI flags (--exa, --brave, --tavily, --api, --searxng).
      2. Backends configured via process env vars (caller explicitly targeted
         this invocation) ahead of ambient credgoo keys.
      3. Ambient credgoo keys in ideal order for the query intent, ending in SearXNG.
    """
    if getattr(args, "exa", False):
        return ["exa"]
    if getattr(args, "brave", False):
        return ["brave"]
    if getattr(args, "tavily", False):
        return ["tavily"]
    if getattr(args, "api", False):
        return ["duck"]
    if getattr(args, "searxng", False):
        return ["searxng"]

    if avail is None:
        avail = _available_backends()
    if env_avail is None:
        env_avail = _env_backends() if avail is not None else {}

    cat = (getattr(args, "categories", None) or "").strip().lower()
    has_duck_engine_override = bool(getattr(args, "backend", None))
    has_web_ops = bool(getattr(args, "filetype", None) or getattr(args, "inurl", None))
    has_engines_flag = bool(getattr(args, "engines", None))

    # An engine list or a category only SearXNG has → SearXNG directly
    if has_engines_flag or (cat and cat not in SHARED_CATEGORIES):
        return ["searxng"]

    # Images / videos: Brave supports them natively; Exa/Tavily/Duck do not.
    if cat in ("images", "videos"):
        order = ["searxng", "brave"]
    # Explicit Duck ddgs engine override (--backend yahoo,brave) → Duck first.
    elif has_duck_engine_override:
        order = ["duck", "searxng", "brave", "exa", "tavily"]
    # Web-operator queries (--filetype / --inurl): Exa and Tavily cannot execute them.
    elif has_web_ops:
        order = ["duck", "searxng", "brave", "exa", "tavily"]
    # General web & news: the own servers first, metered third-party APIs only after them
    # (dev/backend-rationale.md).
    else:
        order = ["duck", "searxng", "exa", "brave", "tavily"]

    # Without a private instance SearXNG means the public ones: the very last resort.
    if not avail.get("private_searxng"):
        order = [b for b in order if b != "searxng"] + ["searxng"]

    # Process env vars beat ambient credgoo keys within the query's eligible backends.
    eligible = [b for b in order if avail.get(b, False)]
    env_first = [b for b in eligible if b != "searxng" and env_avail.get(b, False)]
    rest = [b for b in eligible if b not in env_first]
    return (env_first + rest) or ["searxng"]


def select_backend(args: argparse.Namespace) -> str:
    """Select the primary backend based on args and available credentials."""
    return select_backend_order(args)[0]


def _compose_operator_query(
    query: str,
    site: Optional[str] = None,
    filetype: Optional[str] = None,
    inurl: Optional[str] = None,
    exclude: Optional[str] = None,
    exact: bool = False,
) -> str:
    """Build an operator-enriched query string for engines that parse inline operators."""
    parts: List[str] = []
    q = f'"{query}"' if exact and not (query.startswith('"') and query.endswith('"')) else query
    parts.append(q)
    if site:
        parts.append(f"site:{site}")
    if filetype:
        parts.append(f"filetype:{filetype.lstrip('.')}")
    if inurl:
        parts.append(f"inurl:{inurl}")
    if exclude:
        for term in (t.strip() for t in exclude.split(",") if t.strip()):
            parts.append(f"-{term}")
    return " ".join(parts)


def _start_date_iso(time_word: Optional[str]) -> Optional[str]:
    """Convert day/week/month/year into an ISO-8601 UTC start timestamp."""
    days = {"day": 1, "week": 7, "month": 30, "year": 365}.get(time_word or "")
    if not days:
        return None
    dt = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _country(region: Optional[str]) -> Optional[str]:
    """ISO country of a region code: de-de → DE, uk-en → GB, wt-wt → None."""
    code = (region or "").split("-")[0].upper()
    if len(code) != 2 or code == "WT":
        return None
    return "GB" if code == "UK" else code


def _searxng_language(language: Optional[str], region: Optional[str]) -> str:
    """SearXNG has no region parameter; its language takes one: de-DE."""
    country = _country(region)
    if not country:
        return language or "en"
    parts = (region or "").split("-")
    return f"{language or (parts[1] if len(parts) > 1 else 'en')}-{country}"


def _capped(name: str, wanted: int, cap: int) -> int:
    """Limit a result count to what the backend can deliver — and say so."""
    if wanted > cap:
        print(f"Warning: {name} returns at most {cap} results per search "
              f"(--max {wanted}).", file=sys.stderr)
        return cap
    return wanted


def _split_exclude(exclude: Optional[str]) -> Tuple[List[str], List[str]]:
    """--exclude as (domains, terms)."""
    items = [t.strip() for t in (exclude or "").split(",") if t.strip()]
    domains = [t for t in items if "." in t and " " not in t]
    return domains, [t for t in items if t not in domains]


def _page_by_size(name: str, fetch: Callable[[int], List[Dict[str, Any]]], page: int,
                  size: int, cap: int) -> List[Dict[str, Any]]:
    """Paging for APIs that only know a result count.

    They rank anew for every count, so cutting off the first rows would repeat some. A page is
    what the larger search adds to the smaller ones before it: one request per page up to it.
    """
    if (page - 1) * size >= cap:
        return [{"error": f"{name}: page {page} is beyond its first {cap} results"}]
    seen: set = set()
    rows: List[Dict[str, Any]] = []
    for n in range(1, page + 1):
        rows = fetch(min(n * size, cap))
        if rows and "error" in rows[0]:
            return rows
        rows = [r for r in rows if r["url"] not in seen]
        seen.update(r["url"] for r in rows)
    return rows[:size]


def _drop_terms(results: List[Dict[str, Any]], terms: List[str]) -> List[Dict[str, Any]]:
    """Drop rows naming an excluded term, for backends without a "-term" operator."""
    if not terms:
        return results
    rx = re.compile("|".join(rf"(?<!\w){re.escape(t)}(?!\w)" for t in terms), re.IGNORECASE)
    return [r for r in results
            if not rx.search(" ".join(str(r.get(k) or "") for k in ("title", "url", "content")))]


def _plain(text: Optional[str]) -> str:
    """Text without HTML markup (Brave marks hits with <strong>)."""
    return html.unescape(re.sub(r"</?[a-zA-Z][^>]*>", "", text or "")).strip()


def _sanitize_error(err: Exception, secret: Optional[str] = None) -> str:
    """Strip auth headers and raw API keys from exception text."""
    msg = str(err).split("Authorization")[0].rstrip(": ,")
    if secret:
        msg = msg.replace(secret, "[REDACTED]")
    return msg


# =============================================================================
# Exa API Search (SOTA neural + keyword hybrid)
# =============================================================================

def search_exa(
    query: str,
    api_key: str,
    max_results: int = 10,
    site: Optional[str] = None,
    exclude: Optional[str] = None,
    exact: bool = False,
    time_word: Optional[str] = None,
    categories: Optional[str] = None,
    region: str = "wt-wt",
) -> List[Dict[str, Any]]:
    """Search using Exa API (POST /search with highlights)."""
    if not requests:
        raise RuntimeError("requests library required. Run: uv pip install requests")

    q = f'"{query}"' if exact and not (query.startswith('"') and query.endswith('"')) else query
    payload: Dict[str, Any] = {
        "query": q,
        "numResults": min(max_results, 100),
        "type": "auto",
        "contents": {
            "highlights": {"maxCharacters": 400},
        },
    }
    if site:
        payload["includeDomains"] = [s.strip() for s in site.split(",") if s.strip()]
    excl_domains, excl_terms = _split_exclude(exclude)
    if excl_domains:
        payload["excludeDomains"] = excl_domains
    if country := _country(region):
        payload["userLocation"] = country
    if start_iso := _start_date_iso(time_word):
        payload["startPublishedDate"] = start_iso
    if categories and categories.strip().lower() == "news":
        payload["category"] = "news"

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "x-api-key": api_key,
    }
    try:
        resp = requests.post(EXA_API_URL, json=payload, headers=headers, timeout=(5, 20))
        if resp.status_code in (401, 403):
            return [{"error": f"Exa API auth error {resp.status_code} (check EXA_API_KEY / credgoo exa)"}]
        if resp.status_code == 429:
            return [{"error": "Exa API rate limited (429)"}]
        resp.raise_for_status()
        raw_results = resp.json().get("results", [])
        out: List[Dict[str, Any]] = []
        for item in raw_results:
            highlights = item.get("highlights") or []
            snippet = " … ".join(
                re.sub(r"\s+", " ", h).strip()
                for h in highlights
                if isinstance(h, str) and h.strip()
            )
            if not snippet:
                snippet = re.sub(r"\s+", " ", item.get("text") or item.get("summary") or "").strip()
            out.append({
                "title": item.get("title") or item.get("url") or "No title",
                "url": item.get("url", ""),
                "content": snippet,
                "date": (item.get("publishedDate") or "").strip(),
                "source": "exa",
            })
        return _drop_terms(filter_ads(out), excl_terms)
    except requests.RequestException as e:
        return [{"error": f"Exa API request failed: {_sanitize_error(e, api_key)}"}]
    except Exception as e:
        return [{"error": f"Exa API unexpected error ({type(e).__name__}): {_sanitize_error(e, api_key)}"}]


# =============================================================================
# Brave Search API (independent index: web, news, images, videos)
# =============================================================================

def search_brave(
    query: str,
    api_key: str,
    max_results: int = 10,
    site: Optional[str] = None,
    filetype: Optional[str] = None,
    inurl: Optional[str] = None,
    exclude: Optional[str] = None,
    exact: bool = False,
    time_letter: Optional[str] = None,
    categories: Optional[str] = None,
    region: str = "wt-wt",
    language: str = "en",
    page: int = 1,
) -> List[Dict[str, Any]]:
    """Search using Brave Search API (web, news, images, videos)."""
    if not requests:
        raise RuntimeError("requests library required. Run: uv pip install requests")

    cat = (categories or "").strip().lower()
    endpoint_map = {
        "news": f"{BRAVE_API_BASE}/news/search",
        "images": f"{BRAVE_API_BASE}/images/search",
        "videos": f"{BRAVE_API_BASE}/videos/search",
    }
    endpoint = endpoint_map.get(cat, f"{BRAVE_API_BASE}/web/search")

    q = _compose_operator_query(
        query, site=site, filetype=filetype, inurl=inurl, exclude=exclude, exact=exact,
    )
    max_results = _capped("Brave", max_results, {"images": 100, "news": 50, "videos": 50}.get(cat, 20))
    # Image search has no offset: fetch up to the wanted page and cut the front off.
    start = (page - 1) * max_results if cat == "images" else 0
    if start >= 100 or (cat != "images" and page > 10):
        return [{"error": f"Brave API: page {page} is out of its range"}]
    params: Dict[str, Any] = {"q": q, "count": min(start + max_results, 100)}
    if page > 1 and cat != "images":
        params["offset"] = page - 1
    if cat not in SHARED_CATEGORIES:
        params["text_decorations"] = "false"
    freshness_map = {"d": "pd", "w": "pw", "m": "pm", "y": "py"}
    if time_letter and time_letter in freshness_map:
        params["freshness"] = freshness_map[time_letter]
    if country := _country(region):
        params["country"] = country
    if language and cat not in ("images",):
        params["search_lang"] = language

    headers = {
        "Accept": "application/json",
        "X-Subscription-Token": api_key,
    }
    try:
        resp = requests.get(endpoint, params=params, headers=headers, timeout=(5, 15))
        if resp.status_code in (401, 403):
            return [{"error": f"Brave API auth error {resp.status_code} (check BRAVE_API_KEY / credgoo brave)"}]
        if resp.status_code == 429:
            return [{"error": "Brave API rate limited (429)"}]
        resp.raise_for_status()
        data = resp.json()

        if cat in ("news", "images", "videos"):
            raw = data.get("results", [])
        else:
            raw = (data.get("web") or {}).get("results", [])

        out: List[Dict[str, Any]] = []
        for item in raw[start:start + max_results]:
            snippet = _plain(
                item.get("description")
                or " ".join(item.get("extra_snippets") or [])
                or ""
            )
            meta = item.get("meta_url") or {}
            src = meta.get("hostname") or item.get("source") or "brave"
            image = (item.get("properties") or {}).get("url", "") if cat == "images" else ""
            out.append({
                "title": _plain(item.get("title")) or item.get("url") or "No title",
                "url": item.get("url") or image,
                **({"image": image} if image else {}),
                "content": snippet,
                "date": (item.get("page_age") or item.get("age") or "").strip(),
                "source": src,
            })
        return filter_ads(out)
    except requests.RequestException as e:
        return [{"error": f"Brave API request failed: {_sanitize_error(e, api_key)}"}]
    except Exception as e:
        return [{"error": f"Brave API unexpected error ({type(e).__name__}): {_sanitize_error(e, api_key)}"}]


# =============================================================================
# Tavily API Search (AI-native search excerpts)
# =============================================================================

def search_tavily(
    query: str,
    api_key: str,
    max_results: int = 10,
    site: Optional[str] = None,
    exclude: Optional[str] = None,
    exact: bool = False,
    time_word: Optional[str] = None,
    categories: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Search using Tavily API (POST /search)."""
    if not requests:
        raise RuntimeError("requests library required. Run: uv pip install requests")

    q = f'"{query}"' if exact and not (query.startswith('"') and query.endswith('"')) else query
    payload: Dict[str, Any] = {
        "api_key": api_key,
        "query": q,
        "max_results": min(max_results, 20),
        "topic": "news" if (categories and categories.strip().lower() == "news") else "general",
        "search_depth": "basic",
    }
    if site:
        payload["include_domains"] = [s.strip() for s in site.split(",") if s.strip()]
    excl_domains, excl_terms = _split_exclude(exclude)
    if excl_domains:
        payload["exclude_domains"] = excl_domains
    if time_word in ("day", "week", "month", "year"):
        payload["time_range"] = time_word

    try:
        resp = requests.post(
            TAVILY_API_URL,
            json=payload,
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            timeout=(5, 20),
        )
        if resp.status_code in (401, 403):
            return [{"error": f"Tavily API auth error {resp.status_code} (check TAVILY_API_KEY / credgoo tavily)"}]
        if resp.status_code == 429:
            return [{"error": "Tavily API rate limited (429)"}]
        resp.raise_for_status()
        out: List[Dict[str, Any]] = []
        for item in resp.json().get("results", []):
            out.append({
                "title": item.get("title") or item.get("url") or "No title",
                "url": item.get("url", ""),
                "content": (item.get("content") or "").strip(),
                "date": (item.get("published_date") or "").strip(),
                "source": "tavily",
            })
        return _drop_terms(filter_ads(out), excl_terms)
    except requests.RequestException as e:
        return [{"error": f"Tavily API request failed: {_sanitize_error(e, api_key)}"}]
    except Exception as e:
        return [{"error": f"Tavily API unexpected error ({type(e).__name__}): {_sanitize_error(e, api_key)}"}]


# =============================================================================
# Duck API Search (requires token)
# =============================================================================

def search_duck(
    query: str,
    max_results: int = 10,
    site: Optional[str] = None,
    filetype: Optional[str] = None,
    inurl: Optional[str] = None,
    exclude: Optional[str] = None,
    exact: bool = False,
    timelimit: Optional[str] = None,
    region: str = "wt-wt",
    safesearch: str = "off",
    page: int = 1,
    backend: Optional[str] = None,
    bearer: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Search using Duck API (requires token)."""
    if not requests:
        raise RuntimeError("requests library required. Run: uv pip install requests")

    if not bearer:
        raise ValueError("Bearer token required. Set WEB_SEARCH_BEARER env var.")

    params: Dict[str, Any] = {
        "query": query,
        "max_results": max_results,
        "region": region,
        "safesearch": safesearch,
        "exact": str(exact).lower(),
        "page": page,
    }

    if site:
        params["site"] = site
    if filetype:
        params["filetype"] = filetype
    if inurl:
        params["inurl"] = inurl
    if exclude:
        params["exclude"] = exclude
    if timelimit:
        params["timelimit"] = timelimit
    if backend:
        # ddgs engine override: comma list (yahoo,brave) or "auto"
        params["backend"] = backend

    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {bearer}"
    }

    try:
        resp = requests.get(
            get_duck_search_url(), params=params, headers=headers, timeout=(5, 45),
        )
        if resp.status_code == 404:
            # Server raises 404 for a genuinely empty result set —
            # that's "no results", not an error.
            return []
        if resp.status_code == 502:
            # All upstream backends failed or the box-wide ddgs queue is
            # saturated — retrying immediately just deepens the queue.
            return [{"error": "Duck API error 502 (all upstream backends "
                              "failed or the ddgs queue is saturated). "
                              "Retry in a few seconds."}]
        resp.raise_for_status()
        return filter_ads(resp.json().get("results", []))
    except requests.RequestException as e:
        safe_msg = str(e).split("Authorization")[0].rstrip(": ,")
        host = urllib.parse.urlparse(get_duck_search_url()).netloc
        return [{"error": f"Duck API request failed ({host}): {safe_msg}"}]
    except Exception as e:
        return [{"error": f"Duck API unexpected error "
                         f"({type(e).__name__}): {e}"}]


def search_duck_news(
    topic: str,
    max_results: int = 10,
    timelimit: Optional[str] = None,
    region: str = "wt-wt",
    safesearch: str = "off",
    page: Optional[int] = None,
    backend: Optional[str] = None,
    bearer: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Search news via the Duck API /duck/news endpoint (requires token).

    Rows carry title/url/body/date/source. Server-side timelimit defaults
    to "m" (past month) when unset.
    """
    if not requests:
        raise RuntimeError("requests library required. Run: uv pip install requests")

    if not bearer:
        raise ValueError("Bearer token required. Set WEB_SEARCH_BEARER env var.")

    params: Dict[str, Any] = {
        "topic": topic,
        "max_results": max_results,
        "region": region,
        "safesearch": safesearch,
    }
    if timelimit:
        params["timelimit"] = timelimit
    if page:
        params["page"] = page
    if backend:
        params["backend"] = backend

    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {bearer}",
    }

    try:
        resp = requests.get(
            get_duck_news_url(), params=params, headers=headers, timeout=(5, 45),
        )
        if resp.status_code == 404:
            return []
        if resp.status_code == 502:
            return [{"error": "Duck news API error 502 (all upstream backends "
                              "failed or the ddgs queue is saturated). "
                              "Retry in a few seconds."}]
        resp.raise_for_status()
        return filter_ads(resp.json().get("results", []))
    except requests.RequestException as e:
        safe_msg = str(e).split("Authorization")[0].rstrip(": ,")
        host = urllib.parse.urlparse(get_duck_news_url()).netloc
        return [{"error": f"Duck news API request failed ({host}): "
                         f"{safe_msg}"}]
    except Exception as e:
        return [{"error": f"Duck news API unexpected error "
                         f"({type(e).__name__}): {e}"}]


# =============================================================================
# SearXNG Search (public or private)
# =============================================================================

def _on_site(url: str, site: str) -> bool:
    """True if `url` belongs to `site` (domain incl. subdomains, optional path)."""
    host, _, path = re.sub(r"^https?://", "", site.strip().lower()).partition("/")
    parts = urllib.parse.urlparse(url.lower())
    return (f".{parts.hostname or ''}".endswith("." + host.lstrip(".").removeprefix("www."))
            and parts.path.startswith("/" + path))


def search_searxng(
    query: str,
    max_results: int = 10,
    categories: Optional[str] = None,
    engines: Optional[str] = None,
    time_range: Optional[str] = None,
    language: str = "en",
    instance_url: Optional[str] = None,
    auth: Optional[str] = None,
    page: int = 1,
    public: bool = True,
    site: Optional[str] = None,
) -> Dict[str, Any]:
    """Search using SearXNG (private instance first, then public ones).

    `public=False` stays on the private instance. `auth` belongs to `instance_url` and is sent
    nowhere else, redirects included. `site` drops hits of engines that ignore `site:`.
    """
    params = {
        "q": query,
        "format": "json",
        "language": language,
        "safesearch": 0,
    }

    if categories:
        params["categories"] = categories
    if engines:
        params["engines"] = engines
    if time_range:
        params["time_range"] = time_range
    if page > 1:
        params["pageno"] = page

    # Try private instance first, then public instances
    instances_to_try = []
    if instance_url:
        instances_to_try.append(instance_url)
    if public or not instance_url:
        instances_to_try.extend(PUBLIC_SEARXNG_INSTANCES)

    import ssl

    last_error: Optional[str] = None
    degraded: Optional[Dict[str, Any]] = None
    for i, instance in enumerate(instances_to_try):
        url = f"{instance}/search?{urllib.parse.urlencode(params)}"
        try:
            req = urllib.request.Request(url)
            ssl_ctx = None  # default: certificates are verified
            if instance_url and i == 0:
                if auth:
                    req.add_unredirected_header("Authorization", f"Basic {auth}")
                # Opt-in for a private instance with a self-signed certificate
                if os.environ.get("SEARXNG_INSECURE_TLS") == "1":
                    ssl_ctx = ssl.create_default_context()
                    ssl_ctx.check_hostname = False
                    ssl_ctx.verify_mode = ssl.CERT_NONE

            with urllib.request.urlopen(req, timeout=15, context=ssl_ctx) as resp:
                data = json.loads(resp.read().decode())
                if "results" in data:
                    rows = filter_ads(data["results"])
                    if categories == "images" and not engines:
                        rows = [r for r in rows if r.get("engine") not in _ICON_ENGINES]
                    suspended = not rows
                    if site:
                        rows = [r for r in rows if _on_site(r.get("url", ""), site)]
                    data["results"] = rows[:max_results]
                    data["_instance"] = instance
                    if suspended and data.get("unresponsive_engines"):
                        if degraded is None:
                            degraded = data
                        dead = ", ".join(e for e, _ in data["unresponsive_engines"])
                        last_error = f"{instance}: engines suspended ({dead})"
                        print(f"Warning: {instance}: all engines suspended "
                              f"({dead}).", file=sys.stderr)
                        continue
                return data
        except json.JSONDecodeError:
            last_error = f"{instance}: no JSON (the instance does not serve scripts)"
            continue
        except Exception as exc:
            last_error = f"{instance}: {exc}"
            if instance_url and i == 0:
                print(f"Warning: private SearXNG failed ({last_error}).", file=sys.stderr)
            continue

    if degraded is not None:
        return degraded
    detail = f" — last error: {last_error}" if last_error else ""
    hint = "" if instance_url else (
        ". Public instances mostly block scripts: configure a private SearXNG "
        "(credgoo searx) or an API key, see web-search --help")
    return {"error": f"SearXNG error: all {len(instances_to_try)} instances "
                     f"failed{detail}{hint}"}


# =============================================================================
# Dispatch & Fallback Helpers
# =============================================================================

def _filter_flags(args: argparse.Namespace) -> List[str]:
    """The filter flags that were set (Duck news ignores them)."""
    return [f for f, v in (
        ("--site", args.site), ("--filetype", args.filetype),
        ("--inurl", args.inurl), ("--exclude", args.exclude),
        ("--exact", args.exact),
    ) if v]


def _warn_ignored(args: argparse.Namespace, backend: str, *names: str) -> None:
    """Name the given options that were set although `backend` cannot apply them."""
    used = [f"--{n}" for n in names
            if getattr(args, n, None) and not (n == "region" and args.region == "wt-wt")]
    if used:
        print(f"Warning: {', '.join(used)} ignored (not supported by {backend}).", file=sys.stderr)


def _extract_error(results: Union[List, Dict, None]) -> Optional[str]:
    """Return error string if results carry a backend error payload, else None."""
    if isinstance(results, dict) and "error" in results:
        return str(results["error"])
    if isinstance(results, list) and results and isinstance(results[0], dict) and "error" in results[0]:
        return str(results[0]["error"])
    return None


def _run_searxng_search(args: argparse.Namespace, public: bool = True) -> Dict[str, Any]:
    """One SearXNG pass: private instance (if configured), then public ones if allowed.
    Filters go into the query as operators; the engines behind SearXNG read them."""
    creds = get_searxng_credentials()
    instance_url = creds["url"] if creds else None
    auth = None
    if creds and creds.get("user") and creds.get("pass"):
        auth = base64.b64encode(
            f"{creds['user']}:{creds['pass']}".encode()
        ).decode()
    return search_searxng(
        query=_compose_operator_query(
            args.query, site=args.site, filetype=args.filetype, inurl=args.inurl,
            exclude=args.exclude, exact=args.exact),
        max_results=args.max,
        categories=args.categories,
        engines=args.engines,
        time_range=_time_range_word(args),
        language=_searxng_language(args.language, getattr(args, "region", None)),
        instance_url=instance_url,
        auth=auth,
        page=getattr(args, "page", 1),
        public=public,
        site=args.site,
    )


def _searxng_fallback(
    args: argparse.Namespace, results: List[Dict[str, Any]],
) -> Tuple[Any, bool]:
    """Fall back from a failed Duck API call to SearXNG (one attempt).

    A Duck error row is a backend OUTAGE, not "no results" — retry the query
    via SearXNG instead of giving up. Every error names its origin (Duck API
    vs SearXNG) so the failure trail stays readable.

    Returns (results, fell_back). results is None when both backends failed
    (both errors already printed to stderr, origin-labeled).
    """
    if not (results and isinstance(results[0], dict) and "error" in results[0]):
        return results, False

    duck_error = results[0]["error"]
    print(f"Warning: {duck_error}", file=sys.stderr)

    print("Warning: falling back to SearXNG (private instance first, then "
          "public instances)...", file=sys.stderr)

    sx = _run_searxng_search(args)
    if isinstance(sx, dict) and "error" in sx:
        print(f"Error: Duck API failed first: {duck_error}", file=sys.stderr)
        print(f"Error: SearXNG fallback failed too: {sx['error']}", file=sys.stderr)
        return None, True
    return sx, True


def _run_backend(
    backend: str,
    args: argparse.Namespace,
    explicit: bool = False,
    public: bool = True,
) -> Union[List[Dict[str, Any]], Dict[str, Any]]:
    """Execute one search against the named backend."""
    if backend == "exa":
        key = get_exa_api_key(refresh=explicit)
        if not key:
            return [{"error": "Exa API key not set (set EXA_API_KEY or credgoo exa)"}]
        _warn_ignored(args, "Exa", "filetype", "inurl", "language")
        return _page_by_size("Exa API", lambda count: search_exa(
            query=args.query,
            api_key=key,
            max_results=count,
            site=args.site,
            exclude=args.exclude,
            exact=args.exact,
            time_word=_time_range_word(args),
            categories=args.categories,
            region=args.region,
        ), args.page, _capped("Exa", args.max, 100), 100)

    if backend == "brave":
        key = get_brave_api_key(refresh=explicit)
        if not key:
            return [{"error": "Brave API key not set (set BRAVE_API_KEY or credgoo brave)"}]
        return search_brave(
            query=args.query,
            api_key=key,
            max_results=args.max,
            site=args.site,
            filetype=args.filetype,
            inurl=args.inurl,
            exclude=args.exclude,
            exact=args.exact,
            time_letter=_time_range_letter(args),
            categories=args.categories,
            region=args.region,
            language=args.language or "en",
            page=args.page,
        )

    if backend == "tavily":
        key = get_tavily_api_key(refresh=explicit)
        if not key:
            return [{"error": "Tavily API key not set (set TAVILY_API_KEY or credgoo tavily)"}]
        _warn_ignored(args, "Tavily", "filetype", "inurl", "region", "language")
        return _page_by_size("Tavily API", lambda count: search_tavily(
            query=args.query,
            api_key=key,
            max_results=count,
            site=args.site,
            exclude=args.exclude,
            exact=args.exact,
            time_word=_time_range_word(args),
            categories=args.categories,
        ), args.page, _capped("Tavily", args.max, 20), 20)

    if backend == "duck":
        if not get_duck_api_url():
            return [{"error": "Duck API error: DUCK_API_URL not configured"}]
        bearer = get_bearer_token()
        if not bearer:
            return [{"error": "Duck API error: WEB_SEARCH_BEARER not set"}]
        _warn_ignored(args, "the Duck API", "language")
        duck_timelimit = _time_range_letter(args)
        if args.categories and args.categories.strip() == "news":
            news_flags = _filter_flags(args)
            if news_flags:
                print(f"Warning: {', '.join(news_flags)} ignored "
                      f"(not supported for news).", file=sys.stderr)
            return search_duck_news(
                topic=args.query,
                max_results=args.max,
                timelimit=duck_timelimit,
                region=args.region,
                page=args.page if args.page > 1 else None,
                backend=args.backend,
                bearer=bearer,
            )
        return search_duck(
            query=args.query,
            max_results=args.max,
            site=args.site,
            filetype=args.filetype,
            inurl=args.inurl,
            exclude=args.exclude,
            exact=args.exact,
            timelimit=duck_timelimit,
            region=args.region,
            page=args.page,
            backend=args.backend,
            bearer=bearer,
        )

    return _run_searxng_search(args, public=public)


# =============================================================================
# Output Formatting
# =============================================================================

def format_results(results: Union[List, Dict], backend: str, query: str, limit: int = 10,
                   verbose: bool = False, images: bool = False) -> str:
    """Format search results as markdown."""
    if isinstance(results, dict) and "error" in results:
        return f"**Error:** {results['error']}"
    if isinstance(results, list) and results and "error" in results[0]:
        return f"**Error:** {results[0]['error']}"

    items = results if isinstance(results, list) else results.get("results", [])
    if not items:
        if isinstance(results, dict) and results.get("unresponsive_engines"):
            dead = ", ".join(e for e, _ in results["unresponsive_engines"])
            where = results.get("_instance", "the instance")
            return (f"No results found for '{query}'.\n\n"
                    f"⚠ Instance degraded ({where}): all queried engines "
                    f"suspended — {dead}. Not a query miss; engines usually "
                    f"recover after their suspension window.")
        return f"No results found for '{query}'."

    lines = [f"# Results for '{query}'\n"]

    if verbose and isinstance(results, dict) and "_instance" in results:
        lines.append(f"_Instance: {results['_instance']}_\n")

    for i, r in enumerate(items[:limit], 1):
        title = r.get("title", "No title")
        url = r.get("href") or r.get("url", "")
        snippet = r.get("body") or r.get("content", "") or ""
        source = r.get("engine") or r.get("source") or ""
        date = (r.get("date") or "").strip()

        lines.append(f"{i}. [**{title}**]({url})")
        if date:
            lines.append(f"   _{date[:10]}_")
        image = (r.get("image") or r.get("img_src") or "") if images else ""
        if image and image != url:
            lines.append(f"   Image: {'https:' + image if image.startswith('//') else image}")
        if snippet:
            if len(snippet) > 200:
                snippet = snippet[:197] + "..."
            lines.append(f"   {snippet}")
        if source:
            lines.append(f"   _Source: {source}_")
        lines.append("")

    return "\n".join(lines)


# =============================================================================
# Main
# =============================================================================

def _positive(value: str) -> int:
    """argparse type: a whole number of at least 1."""
    if not value.isdecimal() or int(value) < 1:
        raise argparse.ArgumentTypeError(f"needs a whole number of at least 1, got {value}")
    return int(value)


def _categories(value: str) -> Optional[str]:
    """argparse type: known categories, comma-separated, in any case, singular accepted."""
    out = []
    for item in (c.strip().lower() for c in value.split(",") if c.strip()):
        item = {"image": "images", "video": "videos"}.get(item, item)
        if item not in SEARXNG_CATEGORIES:
            raise argparse.ArgumentTypeError(
                f"unknown category '{item}' (known: {', '.join(SEARXNG_CATEGORIES)})")
        out.append(item)
    return None if out in ([], ["general"]) else ",".join(out)


def main() -> None:
    """CLI entrypoint for web-search."""
    parser = argparse.ArgumentParser(
        description="Web search — auto-detects the ideal available backend (Exa/Brave/Tavily/Duck/SearXNG)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s "react hooks tutorial"
  %(prog)s "python async" --site github.com --max 20
  %(prog)s "cats" --categories images
  %(prog)s "AI news" --categories news --time-range day
  %(prog)s "error fix" --exact

Backends (auto-detected from env / credgoo):
  - Exa:     EXA_API_KEY or `credgoo exa` (neural+keyword hybrid + highlights)
  - Brave:   BRAVE_API_KEY or `credgoo brave` (independent web/news/images/videos)
  - Tavily:  TAVILY_API_KEY or `credgoo tavily` (AI excerpts + news)
  - Duck:    WEB_SEARCH_BEARER + DUCK_API_URL (advanced filters + news)
  - SearXNG: Private (`credgoo searx`); public instances as a last resort (mostly blocked)
        """
    )

    parser.add_argument("query", help="Search query")
    parser.add_argument("--max", type=_positive, default=10, help="Max results (default: 10)")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parser.add_argument("--verbose", "-v", action="store_true", help="Show backend info")

    # Filters
    parser.add_argument("--site", help="Filter by domain")
    parser.add_argument("--filetype", help="Filter by file type (pdf, txt, etc.)")
    parser.add_argument("--inurl", help="Filter by URL fragment")
    parser.add_argument("--exclude", help="Comma-separated terms/domains to exclude")
    parser.add_argument("--exact", action="store_true", help="Exact phrase match")
    parser.add_argument("--timelimit", "--time-limit", choices=["d", "w", "m", "y"],
                        help="Time filter shorthand: d/w/m/y")
    parser.add_argument("--region", default="wt-wt", help="Region (e.g., us-en, de-de)")
    parser.add_argument("--page", type=_positive, default=1, help="Results page")

    # Category / SearXNG options
    parser.add_argument("--categories", type=_categories,
                        help="Category: images, news, videos (SearXNG also: it, science, map, music, ...)")
    parser.add_argument("--engines", help="Comma-separated SearXNG engines")
    parser.add_argument("--time-range", choices=["day", "week", "month", "year"],
                        help="Time range (day/week/month/year)")
    parser.add_argument("--language", help="Search language, e.g. en, de, ja (Brave, SearXNG; default en)")

    # Backend selection
    parser.add_argument("--exa", action="store_true", help="Force Exa API")
    parser.add_argument("--brave", action="store_true", help="Force Brave Search API")
    parser.add_argument("--tavily", action="store_true", help="Force Tavily API")
    parser.add_argument("--api", action="store_true", help="Force Duck API")
    parser.add_argument("--searxng", action="store_true", help="Force SearXNG")
    parser.add_argument("--backend", help="Duck API ddgs engine override: comma "
                        "list (yahoo,brave) or 'auto' (Duck backend only)")

    args = parser.parse_args()

    if not args.query or not args.query.strip():
        print("Error: query must not be empty", file=sys.stderr)
        sys.exit(1)

    explicit = bool(args.exa or args.brave or args.tavily or args.api or args.searxng)
    candidates = select_backend_order(args)
    backend = candidates[0]

    # Preserve loud upfront errors when --api is requested without config
    if args.api and not get_duck_api_url():
        print("Error: DUCK_API_URL not configured. Set the env var or add a "
              "credgoo key (DUCK_API_URL), or use --searxng for public search.",
              file=sys.stderr)
        sys.exit(1)
    if args.api and not get_bearer_token():
        print("Error: WEB_SEARCH_BEARER not set. Use --searxng for public search.", file=sys.stderr)
        sys.exit(1)

    if args.verbose:
        print(f"# Backend: {backend}", file=sys.stderr)

    results: Union[List[Dict[str, Any]], Dict[str, Any], None] = None
    if backend == "duck" and explicit:
        results = _run_backend("duck", args, explicit=explicit)
        if isinstance(results, list):
            results, fell_back = _searxng_fallback(args, results)
            if results is None:
                sys.exit(1)
            if fell_back:
                backend = "searxng"
                if args.verbose:
                    print("# Backend: searxng (fallback)", file=sys.stderr)
    elif explicit:
        results = _run_backend(backend, args, explicit=True)
    else:
        # Auto-detect chain: try candidates in ideal order; fall back loudly on outage.
        errors: List[str] = []
        for idx, cand in enumerate(candidates):
            if idx > 0 and args.verbose:
                print(f"# Backend: {cand} (fallback)", file=sys.stderr)
            # public SearXNG instances only when nothing else is left
            res = _run_backend(cand, args, explicit=False, public=idx + 1 == len(candidates))
            err = _extract_error(res)
            if err is None:
                results = res
                backend = cand
                # One engine finding nothing is no verdict while another backend is left.
                if (res["results"] if isinstance(res, dict) and "results" in res else res) \
                        or idx + 1 == len(candidates):
                    break
                print(f"Warning: {cand} found nothing — trying {candidates[idx + 1]}.", file=sys.stderr)
                continue
            errors.append(err)
            if idx + 1 < len(candidates):
                next_b = candidates[idx + 1]
                print(f"Warning: {err}", file=sys.stderr)
                print(f"Warning: falling back to {next_b}...", file=sys.stderr)
        if results is None:
            for e in errors:
                print(f"Error: {e}", file=sys.stderr)
            sys.exit(1)

    err = _extract_error(results)
    if err is not None:
        print(f"Error: {err}", file=sys.stderr)
        sys.exit(1)

    if args.json:
        if isinstance(results, dict) and "_instance" in results:
            del results["_instance"]
        print(json.dumps(results, indent=2))
    else:
        print(format_results(results, backend, args.query, args.max, args.verbose,
                             images=args.categories == "images"))


if __name__ == "__main__":
    main()
