#!/usr/bin/env python3
"""improve-ux — reference sites, ratings, findings ledgers and the axe check.

Standard library only and Python 3.9 compatible: it runs on the `python3` macOS ships.
Reference knowledge lives in `references/`; everything the user creates lives in the data
folder (`$XDG_DATA_HOME/skale-skills/improve-ux`), never in the skill's own checkout.
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Dict, List, NoReturn, Optional, Tuple

REFERENCES = Path(__file__).resolve().parent.parent / "references"
SITES_FILE = REFERENCES / "SITES.md"
QUERIES_FILE = REFERENCES / "discovery-queries.txt"
CACHE_DIR = Path(os.environ.get("XDG_CACHE_HOME") or Path.home() / ".cache") / "skale-skills" / "improve-ux"
DATA_DIR = (Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
            / "skale-skills" / "improve-ux")
RATINGS = DATA_DIR / "ratings.json"
OWN_SITES = DATA_DIR / "sites.md"
LEDGERS = DATA_DIR / "targets"
DISCOVERED = CACHE_DIR / "discovered.txt"

KEPT_CAP = 7          # kept changes per pass; more than that is no longer a reviewable diff
MAX_QUERIES = 6       # web searches per discover run
DEFAULT_GROUP = "Systems & real-world patterns"
AXE_VERSION = "4.10.3"
AXE_URL = f"https://cdn.jsdelivr.net/npm/axe-core@{AXE_VERSION}/axe.min.js"
AXE_CHUNK = 60_000    # one command argument may hold 128 KB on Linux; escaping makes text longer
NOISE = ("x.com", "twitter.com", "google.com", "dev.to", "medium.com", "reddit.com", "youtube.com",
         "npmjs.com", "news.ycombinator.com", "github.com", "linkedin.com", "substack.com", "pinterest.com")

USAGE = """\
improve-ux — UX reference sites, ratings, findings ledger, axe check.

Usage:
  improve-ux sites [<word>]          # all reference sites (shipped + own) with
                                     # ratings, best first; <word> filters
  improve-ux discover [--x] [-n N] [--all]
                                     # search the web for new sites; --x also X
                                     # (peep); --all repeats earlier candidates
  improve-ux add <url> "<focus>" [--group <heading>] [--file <sites.md>] [--force]
                                     # check the URL and append it to your own
                                     # list; --force skips the check
  improve-ux rate <site> [--helped] [--verified] [--note "…"]
                                     # record a use; --helped only when a change
                                     # was kept
  improve-ux rate --top [N]          # rated sites, best first
  improve-ux ledger init <name> [--stack "…"]
                                     # start a ledger; it belongs to this folder
  improve-ux ledger add "<issue>" [--severity blocker|major|minor] [--topic T]
                        [--fix "…"] [--citation C] [--status open|fixed]
                        [--target <name>] [--scope "…"]
  improve-ux ledger set <F-id>… open|fixed [--fix "…"] [--target <name>]
                                     # close or reopen findings
  improve-ux ledger show [<name>]    # the ledger; without name: this project's
  improve-ux axe                     # axe-core on the page open in rodney;
                                     # exit 1 on serious/critical violations
  improve-ux --selfcheck | --update | --help

The workflow (routing, grounding, verification) lives in SKILL.md."""


def die(msg: str, code: int = 1) -> NoReturn:
    print(f"improve-ux: error: {msg}", file=sys.stderr)
    sys.exit(code)


def note(msg: str) -> None:
    print(f"improve-ux: {msg}", file=sys.stderr)


# ── files ──────────────────────────────────────────────────────────────────

def write_text(path: Path, text: str) -> None:
    """Replace a file in one step: a crash never leaves half of it. A link stays a link."""
    target = Path(os.path.realpath(path))
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    tmp.write_text(text, encoding="utf-8")
    if target.exists():
        shutil.copymode(target, tmp)
    os.replace(tmp, target)


def write_json(path: Path, data: Dict[str, Any]) -> None:
    write_text(path, json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def read_json(path: Path) -> Dict[str, Any]:
    """A JSON object from disk. A damaged file stops the run — it is never replaced."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as e:
        die(f"cannot read {path} ({e}) — repair or move it, nothing was changed")
    if not isinstance(data, dict):
        die(f"{path} is not a JSON object — repair or move it, nothing was changed")
    return data


def migrate() -> None:
    """Up to 0.4.0 ratings and ledgers lived in the cache. Copy them once; the old files stay."""
    if DATA_DIR.exists():
        return
    old = [p for p in (CACHE_DIR / "ratings.json", CACHE_DIR / "targets") if p.exists()]
    if not old:
        return
    tmp = DATA_DIR.with_name(f"{DATA_DIR.name}.{os.getpid()}.tmp")
    tmp.mkdir(parents=True)
    for p in old:
        if p.is_dir():
            shutil.copytree(p, tmp / p.name)
        else:
            shutil.copy2(p, tmp / p.name)
    os.replace(tmp, DATA_DIR)
    note(f"ratings and ledgers now live in {DATA_DIR} (copied; the old files in {CACHE_DIR} stay)")


# ── sites ──────────────────────────────────────────────────────────────────

def site_key(url: str) -> str:
    """What counts as one site: the host without `www.`; on GitHub the repository."""
    rest = re.sub(r"^[a-zA-Z]+://", "", url.strip()).split("?")[0].split("#")[0]
    host, _, path = rest.partition("/")
    host = host.split(":")[0].lower()
    host = host[4:] if host.startswith("www.") else host
    if host == "github.com":
        return "/".join([host, *[p for p in path.lower().split("/") if p][:2]])
    return host


_ROW = re.compile(r"^\|\s*\[[^\]]+\]\(\s*(https?://[^)\s]+)\s*\)\s*\|\s*(.*?)\s*\|\s*$")


def read_sites(path: Path) -> List[Tuple[str, str, str]]:
    """(url, focus, group) for every table row of a sites file."""
    out: List[Tuple[str, str, str]] = []
    group = ""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                group = line[3:].strip()
            m = _ROW.match(line)
            if m:
                out.append((m.group(1), m.group(2).replace("\\|", "|"), group))
    return out


def site_groups(path: Path) -> List[str]:
    """Headings of a sites file that hold a table."""
    out: List[str] = []
    group = ""
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("## "):
                group = line[3:].strip()
            elif re.match(r"^\|[-| ]+\|$", line) and group and group not in out:
                out.append(group)
    return out


def pick_group(wanted: str, known: List[str]) -> str:
    """The heading meant by `wanted`: exact, else the only one containing it, else a new one."""
    low = wanted.strip().lower()
    for g in known:
        if g.lower() == low:
            return g
    hits = [g for g in known if low in g.lower()]
    if len(hits) > 1:
        die(f"--group '{wanted}' fits several headings: {', '.join(hits)}", 2)
    return hits[0] if hits else wanted.strip()


def insert_row(text: str, group: str, row: str) -> str:
    """`text` with `row` on top of the table under `## group`; the section is added if missing."""
    lines = text.splitlines()
    in_group = False
    for i, line in enumerate(lines):
        if line.startswith("## "):
            in_group = line[3:].strip() == group
        elif in_group and re.match(r"^\|[-| ]+\|$", line):
            return "\n".join([*lines[:i + 1], row, *lines[i + 1:]]) + "\n"
    if any(line.startswith("## ") and line[3:].strip() == group for line in lines):
        die(f"'## {group}' has no site table — pick another --group", 2)
    return "\n".join([*lines, "", f"## {group}", "", "| Site | Focus |", "|------|-------|", row]) + "\n"


def http_status(url: str) -> str:
    """HTTP code of a page, `000` when nothing answers."""
    if shutil.which("curl") is None:
        die("curl not found")
    code = "000"
    for head in (["-I"], []):
        r = subprocess.run(["curl", "-sL", *head, "-o", os.devnull, "-w", "%{http_code}", "--max-time", "8", url],
                           capture_output=True, text=True, check=False)
        code = r.stdout.strip() or "000"
        if code[0] in "23":
            break
    return code


def reach(code: str) -> str:
    """`reachable`, `blocks scripts` (a browser probably gets in) or `unreachable`."""
    if code[0] in "23":
        return "reachable"
    return f"blocks scripts ({code})" if code in ("401", "403", "429") else f"unreachable ({code})"


def cmd_add(a: argparse.Namespace) -> None:
    if not re.match(r"^https?://[^/\s]+", a.url):
        die(f"url must start with http(s):// — {a.url}", 2)
    if not a.focus.strip():
        die("the focus text is empty", 2)
    target = Path(a.file) if a.file else OWN_SITES
    if a.file and not target.is_file():
        die(f"sites file not found: {target}", 2)
    key = site_key(a.url)
    for f in dict.fromkeys([SITES_FILE, target]):
        if any(site_key(u) == key for u, _focus, _group in read_sites(f)):
            die(f"already listed: {key} ({f})")
    group = pick_group(a.group, list(dict.fromkeys(site_groups(target) + site_groups(SITES_FILE))))
    if not a.force:
        state = reach(http_status(a.url))
        if state.startswith("unreachable"):
            die(f"{state}: {a.url} — --force adds it anyway")
        if state != "reachable":
            note(f"{key} {state} — open it in a browser to check the focus text")
    focus = " ".join(a.focus.split()).replace("|", "\\|")
    row = f"| [{key}]({a.url}) | {focus} (added {datetime.date.today().isoformat()} — unverified) |"
    text = target.read_text(encoding="utf-8") if target.exists() else "# Own UI/UX reference sites\n"
    write_text(target, insert_row(text, group, row))
    print(f"added {key} under '{group}' → {target}")


def site_score(s: Dict[str, Any]) -> float:
    """Share of helpful uses, pulled towards one half for sites with few uses: 9 of 9 beats 1 of 1."""
    return (s.get("helped", 0) + 1) / (s.get("uses", 0) + 2)


def load_ratings() -> Dict[str, Dict[str, Any]]:
    """Ratings by site key; entries written with and without `www.` count as one site."""
    if not RATINGS.exists():
        return {}
    sites = read_json(RATINGS).get("sites", {})
    out: Dict[str, Dict[str, Any]] = {}
    for name, s in sites.items():
        e = out.setdefault(site_key(name), {"uses": 0, "helped": 0})
        e.update({k: v for k, v in s.items() if k not in ("uses", "helped")})
        e["uses"] += s.get("uses", 0)
        e["helped"] += s.get("helped", 0)
    return out


def cmd_rate(a: argparse.Namespace) -> None:
    ratings = load_ratings()
    if a.top is not None:
        if a.site or a.helped or a.verified or a.note:
            die("rate --top only lists — leave the site and the other options out", 2)
        if not ratings:
            print("(no ratings yet — improve-ux rate <site> [--helped])")
            return
        print("Rated sites, best first (helped/uses):")
        for key, s in sorted(ratings.items(), key=lambda kv: -site_score(kv[1]))[:a.top]:
            print(f"  {s['helped']}/{s['uses']}  {key}{'  — ' + s['note'] if s.get('note') else ''}")
        return
    if not a.site:
        die("rate: expected <site> (or --top)", 2)
    key = site_key(a.site)
    if not re.match(r"^[^\s/]+\.[^\s/]+(/\S+)?$", key):
        die(f"not a site: {a.site}", 2)
    e = ratings.setdefault(key, {"uses": 0, "helped": 0})
    e["uses"] += 1
    e["helped"] += 1 if a.helped else 0
    if a.verified:
        e["verified"] = True
    if a.note:
        e["note"] = a.note
    write_json(RATINGS, {"sites": ratings})
    print(f"rated {key}: uses={e['uses']} helped={e['helped']}{'' if a.helped else '  (recorded as: did not help)'}")
    if not any(site_key(u) == key for f in (SITES_FILE, OWN_SITES) for u, _f, _g in read_sites(f)):
        note(f"{key} is in no list yet — improve-ux add <url> \"<focus>\"")


def cmd_sites(a: argparse.Namespace) -> None:
    ratings = load_ratings()
    word = (a.word or "").lower()
    rows = [(u, f, g) for p in (SITES_FILE, OWN_SITES) for u, f, g in read_sites(p)
            if word in f"{u} {f} {g}".lower()]
    if not rows:
        die(f"no site matches '{a.word}'" if word else "no sites listed")
    rows.sort(key=lambda r: -site_score(ratings.get(site_key(r[0]), {})))
    for url, focus, group in rows:
        s = ratings.get(site_key(url))
        print(f"{'%d/%d' % (s['helped'], s['uses']) if s else '-':>5}  {url}  [{group}]  {focus}")


# ── discover ───────────────────────────────────────────────────────────────

def _search(job: Tuple[str, List[str]]) -> Tuple[str, List[Tuple[str, str]], str]:
    """Run one search. (label, [(url, title)], error) — the error is empty when it worked."""
    label, cmd = job
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, check=False, timeout=90)
    except subprocess.TimeoutExpired:
        return label, [], "no answer within 90 s"
    last = (r.stderr.strip().splitlines() or [f"exit {r.returncode}"])[-1]
    if r.returncode != 0:
        return label, [], last
    try:
        data = json.loads(r.stdout)
    except ValueError:
        return label, [], "the output is not JSON"
    if isinstance(data, dict):
        data = data.get("results") or data.get("tweets") or ([data] if data.get("error") else [])
    rows: List[Tuple[str, str]] = []
    for item in data if isinstance(data, list) else []:
        if not isinstance(item, dict):
            continue
        if item.get("error"):
            return label, [], str(item["error"])
        url = item.get("href") or item.get("url") or item.get("link") or ""
        text = str(item.get("title") or item.get("text") or "")
        if label.startswith("X: "):   # a post: the sites are the links in its text
            rows += [(u, "") for u in re.findall(r"https?://[^\s\"\\\])>]+", json.dumps(item))]
        elif url.startswith("http"):
            rows.append((url, " ".join(text.replace("|", "/").split())[:90]))
    return label, rows, ""


def cmd_discover(a: argparse.Namespace) -> None:
    if shutil.which("web-search") is None:
        die("'web-search' not installed (sibling skill)")
    if a.x and shutil.which("peep") is None:
        die("--x needs 'peep' (sibling skill)")
    queries = [q.strip() for q in QUERIES_FILE.read_text(encoding="utf-8").splitlines()
               if q.strip() and not q.strip().startswith("#")]
    if not queries:
        die(f"no queries in {QUERIES_FILE}")
    if len(queries) > MAX_QUERIES:
        note(f"using the first {MAX_QUERIES} of {len(queries)} queries")
        queries = queries[:MAX_QUERIES]
    jobs = [(q, ["web-search", "--json", "--max", str(a.n), q]) for q in queries]
    if a.x:
        jobs += [(f"X: {q}", ["peep", "search", q, "--json", "-n", "10"]) for q in queries]
    with ThreadPoolExecutor(3) as pool:
        results = list(pool.map(_search, jobs))
    failed = [(label, err) for label, _rows, err in results if err]
    for label, err in failed:
        note(f"search failed: {label} — {err}")
    if len(failed) == len(jobs):
        die(f"all {len(jobs)} searches failed")

    listed = {site_key(u) for p in (SITES_FILE, OWN_SITES) for u, _f, _g in read_sites(p)}
    shown = {site_key(line.split()[0]) for line in
             (DISCOVERED.read_text(encoding="utf-8").splitlines() if DISCOVERED.exists() else []) if line.split()}
    found: Dict[str, Tuple[str, str]] = {}
    hidden = set()
    for _label, rows, _err in results:
        for url, title in rows:
            key = site_key(url)
            if not key or key in listed or any(key == d or key.endswith("." + d) or key.startswith(d + "/")
                                               for d in NOISE):
                continue
            if key in shown and not a.all:
                hidden.add(key)
            else:
                found.setdefault(key, (url, title))
    with ThreadPoolExecutor(8) as pool:
        codes = list(pool.map(http_status, [u for u, _t in found.values()]))
    today = datetime.date.today().isoformat()
    print(f"## Candidates {today}\n")
    for (key, (url, title)), code in zip(found.items(), codes):
        print(f"- {url}  {title}  ({reach(code)})")
    print(f"\n{len(found)} candidate(s)" + (f", {len(hidden)} shown in an earlier run (--all repeats them)"
                                           if hidden else ""))
    if found:
        print("Next: open the ones that fill a gap (fetch-url), then improve-ux add <url> \"<focus>\" --group <heading>")
    new = [k for k in found if k not in shown]
    if new:
        DISCOVERED.parent.mkdir(parents=True, exist_ok=True)
        with DISCOVERED.open("a", encoding="utf-8") as fh:
            fh.writelines(f"{k} {today}\n" for k in new)


# ── ledger ─────────────────────────────────────────────────────────────────

def slugify(name: str) -> str:
    """File name of a ledger: lower case, letters of every script kept, the rest `-`."""
    slug = re.sub(r"[\W_]+", "-", unicodedata.normalize("NFC", name).lower()).strip("-")
    if not slug:
        die(f"'{name}' has no letters or digits to name the ledger after", 2)
    return slug


def ledger_path(name: str) -> Path:
    return LEDGERS / f"{slugify(name)}.json"


def project_folders() -> List[Path]:
    """This folder and its parents up to the git root; only this folder outside a repo."""
    here = Path.cwd().resolve()
    chain = [here, *here.parents]
    for i, d in enumerate(chain):
        if (d / ".git").exists():
            return chain[:i + 1]
    return [here]


def project_ledger() -> Optional[Path]:
    """The ledger of the current project: started in, or named after, the nearest folder."""
    owned: Dict[str, List[Path]] = {}
    for p in sorted(LEDGERS.glob("*.json")) if LEDGERS.is_dir() else []:
        owned.setdefault(str(read_json(p).get("dir") or ""), []).append(p)
    for d in project_folders():
        hits = list(owned.get(str(d), []))
        named = LEDGERS / f"{re.sub(r'[^a-z0-9]+', '-', d.name.lower()).strip('-')}.json"
        for p in dict.fromkeys([named, ledger_path(d.name) if re.search(r"[^\W_]", d.name) else named]):
            # A ledger named like this folder but started elsewhere belongs to the other project.
            if p.exists() and p not in hits and not read_json(p).get("dir"):
                hits.append(p)
        if len(hits) > 1:
            die(f"several ledgers belong to {d}: {', '.join(p.stem for p in hits)} — name one")
        if hits:
            return hits[0]
    return None


def no_ledger(what: str) -> NoReturn:
    known = ", ".join(sorted(p.stem for p in LEDGERS.glob("*.json"))) if LEDGERS.is_dir() else ""
    die(f"no ledger for {what} — start one: improve-ux ledger init <name>" + (f" · there are: {known}" if known else ""))


def find_ledger(name: Optional[str]) -> Path:
    """The named ledger, or the current project's. Dies when there is none."""
    path = ledger_path(name) if name else project_ledger()
    if path is None or not path.exists():
        no_ledger(f"'{name}'" if name else f"this project ({Path.cwd()})")
    return path


def new_ledger(name: str, stack: Optional[str]) -> Dict[str, Any]:
    return {"target": name, "stack": stack, "dir": str(Path.cwd().resolve()), "passes": []}


def warn_cap(p: Dict[str, Any]) -> None:
    kept = sum(f.get("status") == "fixed" for f in p.get("findings", []))
    if kept > KEPT_CAP:
        note(f"pass '{p.get('scope', '?')}' has {kept} kept changes (cap ~{KEPT_CAP}) — leave the rest open, "
             "or start the next pass with --scope")


def cmd_ledger_init(a: argparse.Namespace) -> None:
    path = ledger_path(a.name)
    if path.exists():
        die(f"ledger exists: {path}")
    write_json(path, new_ledger(a.name, a.stack))
    print(f"ledger started: {a.name} → {path}")


def cmd_ledger_add(a: argparse.Namespace) -> None:
    if not a.issue.strip():
        die("the issue text is empty", 2)
    path = ledger_path(a.target) if a.target else project_ledger()
    if path is None:
        name = project_folders()[-1].name
        path = ledger_path(name)
        if path.exists():
            die(f"ledger '{path.stem}' belongs to another folder ({read_json(path).get('dir')}) — "
                "use --target, or ledger init <name> here")
    if path.exists():
        d = read_json(path)
    else:
        d = new_ledger(a.target or project_folders()[-1].name, None)
        note(f"new ledger: {path}")
    passes = d.setdefault("passes", [])
    findings = [f for p in passes for f in p.get("findings", [])]
    for f in findings:
        if f.get("issue") == a.issue and f.get("status") != "fixed":
            die(f"{f['id']} says the same and is open — improve-ux ledger set {f['id']} fixed")
    ids = [int(f["id"][1:]) for f in findings if re.match(r"^F\d+$", str(f.get("id")))]
    finding = {"id": f"F{max(ids, default=0) + 1}", "severity": a.severity, "topic": a.topic, "issue": a.issue,
               "fix": a.fix, "citation": a.citation, "status": a.status}
    today = datetime.date.today().isoformat()
    last = passes[-1] if passes else None
    if last is None or last.get("date") != today or (a.scope and last.get("scope") != a.scope):
        last = {"date": today, "scope": a.scope or "current pass", "findings": []}
        passes.append(last)
    last.setdefault("findings", []).append(finding)
    write_json(path, d)
    print(f"{path.stem} {finding['id']} [{a.severity}] {a.status}: {a.issue}")
    warn_cap(last)


def cmd_ledger_set(a: argparse.Namespace) -> None:
    path = find_ledger(a.target)
    d = read_json(path)
    by_id = {str(f.get("id")): (f, p) for p in d.get("passes", []) for f in p.get("findings", [])}
    ids = [i.upper() for i in a.ids]
    missing = [i for i in ids if i not in by_id]
    if missing:
        die(f"{path.stem} has no {', '.join(missing)}")
    if a.fix and len(ids) > 1:
        die("--fix describes one finding — set them one by one", 2)
    for i in ids:
        by_id[i][0]["status"] = a.status
        if a.fix:
            by_id[i][0]["fix"] = a.fix
    write_json(path, d)
    for i in ids:
        print(f"{path.stem} {i} {a.status}: {by_id[i][0].get('issue')}")
    warn_cap(by_id[ids[-1]][1])


def cmd_ledger_show(a: argparse.Namespace) -> None:
    path = find_ledger(a.name)
    d = read_json(path)
    passes = d.get("passes", [])
    print(f"Ledger: {d.get('target')}  (stack: {d.get('stack') or '—'})  {path}")

    def line(f: Dict[str, Any]) -> str:
        fix = f" → {f['fix']}" if f.get("fix") else ""
        cite = f" ({f['citation']})" if f.get("citation") else ""
        return f"  {f.get('id')} [{f.get('severity', '?')}] {f.get('issue')}{fix}{cite}"
    rank = {"blocker": 0, "major": 1, "minor": 2}
    still = [f for p in passes for f in p.get("findings", []) if f.get("status") != "fixed"]
    print(f"\n{len(still)} open item(s) — the next pass starts here:")
    for f in sorted(still, key=lambda f: rank.get(str(f.get("severity")), 3)):
        print(line(f))
    for p in passes:
        fixed = [f for f in p.get("findings", []) if f.get("status") == "fixed"]
        print(f"\n{p.get('date')} — {p.get('scope', '?')}: {len(fixed)} fixed")
        for f in fixed:
            print(line(f))
    if passes:
        warn_cap(passes[-1])


# ── axe ────────────────────────────────────────────────────────────────────

def rodney_js(code: str) -> str:
    """Evaluate JavaScript on the page open in rodney."""
    try:
        r = subprocess.run(["rodney", "js", code], capture_output=True, text=True, check=False, timeout=60)
    except subprocess.TimeoutExpired:
        die("the page did not answer within 60 s")
    if r.returncode != 0:
        die(f"rodney: {(r.stderr or r.stdout).strip() or 'exit ' + str(r.returncode)}")
    return r.stdout.strip()


def cmd_axe(_a: argparse.Namespace) -> None:
    """Load axe-core from this side, not with a <script> tag: pages that forbid foreign scripts work too."""
    if shutil.which("rodney") is None:
        die("'rodney' not installed (sibling skill)")
    lib = CACHE_DIR / f"axe-{AXE_VERSION}.min.js"
    if not lib.exists():
        try:
            with urllib.request.urlopen(AXE_URL, timeout=30) as r:
                source = r.read().decode("utf-8")
        except OSError as e:
            die(f"cannot load axe-core: {e}")
        write_text(lib, source)
    source = lib.read_text(encoding="utf-8")
    rodney_js("(window.__axeSource = '', 1)")
    for i in range(0, len(source), AXE_CHUNK):
        rodney_js(f"(window.__axeSource += {json.dumps(source[i:i + AXE_CHUNK])}, 1)")
    out = rodney_js("(async()=>{(0,eval)(window.__axeSource);delete window.__axeSource;const r=await axe.run();"
                    "return JSON.stringify({url:location.href,v:r.violations.map(v=>({id:v.id,impact:v.impact,"
                    "help:v.help,at:v.nodes.map(n=>n.target.join(' '))}))})})()")
    try:
        data = json.loads(out)
    except ValueError:
        die(f"axe gave no result: {out[:200]}")
    print(f"axe-core {AXE_VERSION} — {data['url']}")
    for v in data["v"]:
        where = ", ".join(v["at"][:3]) + (f" … ({len(v['at'])} places)" if len(v["at"]) > 3 else "")
        print(f"  [{v['impact']}] {v['id']}: {v['help']} — {where}")
    hard = sum(v["impact"] in ("serious", "critical") for v in data["v"])
    print(f"{len(data['v'])} violation(s), {hard} serious or critical")
    sys.exit(1 if hard else 0)


# ── command line ───────────────────────────────────────────────────────────

def positive(value: str) -> int:
    if not value.isdecimal() or int(value) < 1:
        raise argparse.ArgumentTypeError(f"needs a whole number of at least 1, got: {value}")
    return int(value)


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="improve-ux", allow_abbrev=False)
    subs = top.add_subparsers(dest="cmd", metavar="sites|discover|add|rate|ledger|axe", required=True)

    def command(parent: Any, name: str, run: Any, text: str) -> argparse.ArgumentParser:
        p: argparse.ArgumentParser = parent.add_parser(name, help=text, description=text, allow_abbrev=False)
        p.set_defaults(run=run)
        return p

    p = command(subs, "sites", cmd_sites, "List the reference sites with ratings, best first.")
    p.add_argument("word", nargs="?")
    p = command(subs, "discover", cmd_discover, "Search the web for new reference sites.")
    p.add_argument("--x", action="store_true", help="search X as well (peep)")
    p.add_argument("-n", "--max", dest="n", type=positive, default=5, help="results per query (default 5)")
    p.add_argument("--all", action="store_true", help="repeat candidates shown in earlier runs")
    p = command(subs, "add", cmd_add, "Add a site to your own list.")
    p.add_argument("url")
    p.add_argument("focus")
    p.add_argument("--group", default=DEFAULT_GROUP)
    p.add_argument("--file", help="another sites file, e.g. the skill's SITES.md in a checkout")
    p.add_argument("--force", action="store_true", help="skip the reachability check")
    p = command(subs, "rate", cmd_rate, "Record the use of a site, or list the rated ones.")
    p.add_argument("site", nargs="?")
    p.add_argument("--helped", action="store_true", help="a change taken from it was kept")
    p.add_argument("--verified", action="store_true")
    p.add_argument("--note")
    p.add_argument("--top", nargs="?", type=positive, const=8)

    led = subs.add_parser("ledger", help="findings per target", allow_abbrev=False)
    ls = led.add_subparsers(dest="sub", metavar="init|add|set|show", required=True)
    p = command(ls, "init", cmd_ledger_init, "Start a ledger for this folder.")
    p.add_argument("name")
    p.add_argument("--stack")
    p = command(ls, "add", cmd_ledger_add, "Add a finding.")
    p.add_argument("issue")
    p.add_argument("--severity", choices=["blocker", "major", "minor"], default="minor")
    p.add_argument("--status", choices=["open", "fixed"], default="open")
    for flag in ("--topic", "--fix", "--citation", "--scope", "--target"):
        p.add_argument(flag)
    p = command(ls, "set", cmd_ledger_set, "Close or reopen findings.")
    p.add_argument("ids", nargs="+", metavar="F-id")
    p.add_argument("status", choices=["open", "fixed"])
    p.add_argument("--fix")
    p.add_argument("--target")
    p = command(ls, "show", cmd_ledger_show, "Show a ledger, open findings first.")
    p.add_argument("name", nargs="?")
    command(subs, "axe", cmd_axe, "Run axe-core on the page open in rodney.")
    return top


def main(argv: List[str]) -> None:
    if not argv:
        print(USAGE, file=sys.stderr)
        sys.exit(2)
    if argv[0] in ("--help", "-h", "help"):
        print(USAGE)
        return
    args = parser().parse_args(argv)
    migrate()
    args.run(args)


if __name__ == "__main__":
    main(sys.argv[1:])
