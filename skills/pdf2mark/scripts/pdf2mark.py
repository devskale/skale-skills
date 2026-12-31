# pdf2mark.py - Convert PDFs to Markdown.
# Lightweight local extraction by default (pdfplumber: headings, tables,
# columns; no ML, no OCR — see local_convert.py); remote API (pdfplumber / llamaparse cloud OCR) for scans or
# explicit remote flags.
import argparse
import hashlib
import json
import os
import sys
import threading
import time
from contextlib import contextmanager
from typing import Any, Dict, Optional, Tuple

import requests

# Graceful fallback keeps bare `python3` unit tests runnable without the venv.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
try:
    import local_convert
except ImportError:
    local_convert = None  # type: ignore

API_URL = os.environ.get("PDF2MD_URL", "https://amd.skale.dev/api/pdf/to_md")
API_BASE = API_URL.rsplit("/pdf/", 1)[0]
MAX_BYTES = 10 * 1024 * 1024
LOCAL_CONVERTER = "local/pdfplumber-1"  # bump when local_convert.py changes its output
AUTO_FALLBACK_CHARS = 20  # less than this from pdfplumber -> scan, go llamaparse
# Marker for "the markdown exists but was deliberately not downloaded" (--share).
# main() must not read this as an empty conversion result.
SHARE_SKIPPED_DOWNLOAD = "\x00SHARE_SKIPPED\x00"
DEFAULT_TIMEOUTS = {"pdfplumber": 180, "llamaparse": 600}  # OCR scales with pages
# llamaparse-OCR ist 10× langsamer als lokale pdfplumber-Konversion: real
# gemessen 2026-10-22 (embeddings-Suite): 2.7–9 s/Seite (cc1101 112p ≈ 5 min,
# PN532 222p ≈ 29 min, st7789v 316p >19 min). Das pages-aware Budget nimmt
# den oberen Rand — zu lange warten schadet nicht (der Job läuft serverseitig
# weiter, Re-Run attachet sich erneut), ein zu frühes Exiten bricht Batches.
SECONDS_PER_PAGE_POLL = 10.0
POLL_BUFFER_S = 120


def _poll_budget_for_pages(pages: Any, base: float) -> float:
    """Pages-aware Poll-Budget: große Scans sprengen jede statische Default-
    Grenze (Vorfall 2026-10-22: 222 Seiten > 600 s Budget → Fehler, obwohl der
    Job 2 Minuten später fertig war). Unbekannte/ungültige Seitenzahl → base."""
    try:
        p = int(pages)
    except (TypeError, ValueError):
        return base
    if p <= 0:
        return base
    return max(base, p * SECONDS_PER_PAGE_POLL + POLL_BUFFER_S)

# ── Result cache + job registry (v1.7.0) ──────────────────────────────
# A 100-page PDF takes minutes server-side, and agents re-read the same file
# across follow-ups. Two unblocks, both client-side:
#   1. result cache: markdown keyed by content hash + method (+ tier) — the
#      second read is instant instead of another full conversion
#   2. job registry: async job ids persisted under the same key — a re-run
#      while a job is still running (or finished <2h ago, server-side TTL)
#      re-attaches to it instead of re-uploading and re-converting
CACHE_DIR = os.environ.get(
    "PDF2MD_CACHE", os.path.join(os.path.expanduser("~"), ".cache", "pdf2mark"))
JOBS_PATH = os.path.join(CACHE_DIR, "jobs.json")


def _cache_paths(digest: str, method: str, tier: str):
    key = f"{digest[:20]}-{method}" + (f"-{tier}" if method == "llamaparse" else "")
    base = os.path.join(CACHE_DIR, key)
    return base + ".md", base + ".json"


def _cache_load(digest: str, method: str, tier: str):
    """Return (markdown, meta) on hit, None on miss/corruption."""
    md_path, meta_path = _cache_paths(digest, method, tier)
    try:
        with open(meta_path, encoding="utf-8") as fh:
            meta = json.load(fh)
        with open(md_path, encoding="utf-8") as fh:
            md = fh.read()
    except (OSError, ValueError):
        return None
    if not isinstance(meta, dict) or "ts" not in meta:
        return None
    return md, meta


def _cache_store(digest: str, method: str, tier: str, markdown: str,
                 result: dict) -> None:
    """Best-effort; a full cache dir or a failed write must never fail a
    conversion that already succeeded."""
    if not markdown or markdown == SHARE_SKIPPED_DOWNLOAD:
        return
    md_path, meta_path = _cache_paths(digest, method, tier)
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        tmp_md, tmp_meta = md_path + ".tmp", meta_path + ".tmp"
        with open(tmp_md, "w", encoding="utf-8") as fh:
            fh.write(markdown)
        meta = {"ts": time.time(), "method": method,
                "pages": result.get("pages"), "chars": result.get("chars"),
                "converter": result.get("converter", result.get("status"))}
        with open(tmp_meta, "w", encoding="utf-8") as fh:
            json.dump(meta, fh)
        os.replace(tmp_md, md_path)
        os.replace(tmp_meta, meta_path)
    except OSError:
        pass  # loud-ok: cache write failure must not fail a finished conversion


def _jobs_load() -> dict:
    try:
        with open(JOBS_PATH, encoding="utf-8") as fh:
            jobs = json.load(fh)
        return jobs if isinstance(jobs, dict) else {}
    except (OSError, ValueError):
        return {}


def _jobs_save(jobs: dict) -> None:
    try:
        os.makedirs(CACHE_DIR, exist_ok=True)
        tmp = JOBS_PATH + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(jobs, fh)
        os.replace(tmp, JOBS_PATH)
    except OSError:
        pass  # loud-ok: registry write failure only costs a re-submit


def resolve_bearer() -> str:
    """Bearer token from env or credgoo. No silent fallbacks.

    Same credential the fetch-url 'api' tool uses: FETCH_URL_BEARER.
    credgoo is a declared dependency (uv sync installs it into this skill's
    venv). The try/except only keeps bare `python3` runs from hard-failing on
    the import; a missing token still exits with an error below.
    """
    for env_key in ("PDF2MD_BEARER", "FETCH_URL_BEARER"):
        value = os.environ.get(env_key, "").strip()
        if value:
            return value
    try:
        from credgoo import get_api_key

        key = get_api_key("FETCH_URL_BEARER")
        if isinstance(key, str) and key.strip():
            return key.strip()
    except Exception:
        pass  # loud-ok: handled loudly right below — sys.exit with fix instructions
    sys.exit("error: no token. Set PDF2MD_BEARER/FETCH_URL_BEARER or run: credgoo FETCH_URL_BEARER")


class ApiError(Exception):
    def __init__(self, status, detail=""):
        self.status = status
        self.detail = detail
        super().__init__(f"HTTP {status} {detail}".strip())


def _poll_wait(job_id: str, poll_url: str, headers: dict, deadline: float,
               verbose: bool) -> dict:
    """Klassisches 3s-Polling bis terminal/Deadline (der bewährte Pfad).

    Pages-aware Budget-Erweiterung: sobald der Job seine Seitenzahl meldet,
    wird die Deadline auf max(deadline, now + pages×10s + 120s) angehoben —
    ein 300-Seiten-Scan stirbt nicht mehr an der statischen 600s-Grenze.

    Exits selbst bei 401/HTTP-Fehler/Deadline (mit poll-manual-Hinweis) —
    wie historisch wait_job.
    """
    budget_from_pages = False
    while True:
        r = requests.get(poll_url, headers=headers, timeout=30)
        if r.status_code == 401:
            sys.exit("error: 401 authentication failed while polling. Check the token: credgoo FETCH_URL_BEARER")
        if r.status_code >= 400:
            sys.exit(f"error: job status HTTP {r.status_code}")
        body = r.json()
        status = body.get("status")
        if status == "done":
            return body
        if status in ("failed", "error"):
            sys.exit(f"error: job failed: {body.get('error', 'unknown')}")
        if status == "cancelled":
            sys.exit("error: job was cancelled (DELETE) — submit again if you "
                     "still want the conversion")
        if not budget_from_pages and body.get("pages"):
            budget = _poll_budget_for_pages(body["pages"], 0)
            new_deadline = time.monotonic() + budget
            if new_deadline > deadline:
                deadline = new_deadline
                est = int(body["pages"] * 5)  # Mitte der realen 2.7–9 s/Seite
                print(f"pdf2md: job has {body['pages']} pages — poll budget extended "
                      f"to ~{int(budget)}s (OCR takes minutes at this size; rough ETA "
                      f"~{est // 60}min)", file=sys.stderr)
            budget_from_pages = True
        if time.monotonic() > deadline:
            sys.exit(f"error: job {job_id} not done after poll budget — re-run the "
                     f"same command (it re-attaches to this job) or poll manually "
                     f"(result kept ~2h):\n"
                     f"  curl -s -H 'Authorization: Bearer <token>' {poll_url}")
        time.sleep(3)


def _sse_wait(job_id: str, headers: dict, deadline: float,
              verbose: bool) -> Optional[dict]:
    """Auf den SSE-Stream warten (/pdf/jobs/{id}/events): ein Event pro
    Statuswechsel statt 3s-Poll-Raster — das Warteerlebnis.

    Liefert den finalen Snapshot (done/failed) oder None, wenn SSE nicht
    nutzbar ist (älterer Server → 404/405, Proxy frisst den Stream,
    PDF2MD_NO_SSE=1 gesetzt, Stream endet ohne Terminal-Event): der Caller
    fällt dann automatisch aufs Polling zurück — SSE ist ein Accelerator,
    kein Pflicht-Contract.
    """
    if os.environ.get("PDF2MD_NO_SSE"):
        return None
    events_url = f"{API_BASE}/pdf/jobs/{job_id}/events"
    try:
        with requests.get(events_url, headers=headers, stream=True,
                          timeout=(5, 30)) as resp:
            if resp.status_code != 200:
                return None
            if verbose:
                print(f"pdf2md: streaming events for {job_id[:8]}…",
                      file=sys.stderr)
            event_name = None
            data_line = None
            for line in resp.iter_lines(decode_unicode=True):
                if time.monotonic() > deadline:
                    return None
                if line == "":  # Event-Grenze
                    if event_name == "status" and data_line:
                        data = json.loads(data_line)
                        if data.get("status") in ("failed", "cancelled"):
                            return data  # Fehler-/Cancel-Snapshot, Caller exittet
                        if data.get("status") == "done":
                            return data
                    event_name, data_line = None, None
                elif line.startswith("event: "):
                    event_name = line[len("event: "):]
                elif line.startswith("data: "):
                    data_line = line[len("data: "):]
                # `: ping` Heartbeat-Kommentare: halten den Stream offen,
                # brauchen keine Verarbeitung
    except (requests.RequestException, json.JSONDecodeError):
        return None
    return None  # Stream endete ohne Terminal-Event → Poll-Fallback


def wait_job(queued: dict, bearer: str, verbose: bool, timeout: int, share: bool = False):
    """Warten auf einen async-Job: SSE-first (Statuswechsel-Push, TTL in
    jedem Event), Polling als Fallback — der CLI kann keine Callbacks
    empfangen, aber ein offener Stream ist billiger und schneller als ein
    3s-Poll-Raster.

    The API forces async beyond ~40 pages; llamaparse processes at ~2s/page.
    `timeout` is the total wait budget — results stay retrievable ~2h.
    """
    job_id = queued["job_id"]
    poll_url = f"{API_BASE}/pdf/jobs/{job_id}"
    headers = {"Authorization": f"Bearer {bearer}"}
    deadline = time.monotonic() + timeout
    with heartbeat(f"polling job {job_id[:8]}…", verbose,
                   hint="results are kept ~2h"):
        body = _sse_wait(job_id, headers, deadline, verbose)
        if body is None:
            body = _poll_wait(job_id, poll_url, headers, deadline, verbose)
        if body.get("status") == "cancelled":
            sys.exit("error: job was cancelled (DELETE) — submit again if you "
                     "still want the conversion")
        if body.get("status") in ("failed", "error"):
            sys.exit(f"error: job failed: {body.get('error', 'unknown')}")
    if body.get("markdown_url"):
        if verbose:
            print(f"pdf2md: shared via {body['markdown_url']} (4h TTL)", file=sys.stderr)
        if share:
            # --share only wants the URL: downloading the markdown here would
            # transfer the whole document for nothing (megabytes on big scans).
            # The sentinel keeps main()'s auto-fallback (which treats an empty
            # markdown as "scan detected") from firing on a deliberate skip.
            return SHARE_SKIPPED_DOWNLOAD, body
        try:
            body["markdown"] = requests.get(body["markdown_url"], timeout=60).text
        except requests.exceptions.RequestException as e:
            sys.exit(f"error: could not download shared result: {e}\n"
                     f"  fetch {body['markdown_url']} manually before the 4h TTL expires")
    return body.get("markdown", ""), body


@contextmanager
def heartbeat(label: str, enabled: bool, interval: int = 30, hint: str = ""):
    """While blocked, print a stderr heartbeat every `interval` s — only when enabled.

    Prints the label immediately so a long wait is acknowledged from 0 s;
    `hint` sets the expectation once (e.g. 'large scans take minutes').
    """
    stop = threading.Event()
    thread = None

    def tick():
        start = time.monotonic()
        print(f"pdf2md: {label}" + (f" ({hint})" if hint else ""),
              file=sys.stderr, flush=True)
        while not stop.wait(interval):
            print(f"pdf2md: {label}… {int(time.monotonic() - start)}s elapsed",
                  file=sys.stderr, flush=True)

    try:
        if enabled:
            thread = threading.Thread(target=tick, daemon=True)
            thread.start()
        yield
    finally:
        stop.set()
        if thread is not None:
            thread.join(timeout=0.5)  # no garbled last line on exit


def _sha256_file(path: str) -> str:
    """Compute SHA-256 hex digest of a file in 1 MiB chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


class LocalConvertError(Exception):
    """Raised when local extraction cannot read/convert a file."""


def _should_use_local(args: argparse.Namespace) -> bool:
    """Decide whether to run lightweight local extraction first.

    Structure over heuristic:
      - Explicit --method local → always local (text layer only, never OCR).
      - Explicit remote flags (--method pdfplumber|llamaparse, --share, --no-wait)
        or explicit PDF2MD_URL env override → remote API.
      - Default (--method auto) → local first when pdfplumber is installed.
    """
    if args.method == "local":
        return True
    if args.method in ("pdfplumber", "llamaparse"):
        return False
    if getattr(args, "share", False) or getattr(args, "no_wait", False):
        return False
    if os.environ.get("PDF2MD_URL", "").strip():
        return False
    return local_convert is not None


def convert_local(
    path: str,
    verbose: bool = False,
    force: bool = False,
) -> Tuple[str, Dict[str, Any]]:
    """Convert locally via pdfplumber (text layer only, zero OCR, zero upload)."""
    if local_convert is None:
        raise LocalConvertError(
            "pdfplumber is not installed in this Python environment — run pdf2mark --update"
        )
    try:
        size = os.path.getsize(path)
    except OSError as e:
        sys.exit(f"error: cannot read {path}: {e}")
    if size == 0:
        sys.exit(f"error: {path} is empty")

    digest = _sha256_file(path)
    if not force:
        cached = _cache_load(digest, "local", "")
        # results of an older converter are worse, not just older
        if cached and cached[1].get("converter") == LOCAL_CONVERTER:
            md, meta = cached
            age_min = int((time.time() - meta.get("ts", 0)) / 60)
            if verbose:
                print(f"pdf2md: cache hit (local, {age_min}m old)", file=sys.stderr)
            return md, {
                "pages": meta.get("pages"),
                "chars": meta.get("chars"),
                "converter": f"cache/{meta.get('converter') or LOCAL_CONVERTER}",
            }

    try:
        markdown, pages = local_convert.convert(path)
    except Exception as e:
        raise LocalConvertError(f"local PDF parse failed: {e}") from e

    result: Dict[str, Any] = {
        "pages": pages,
        "chars": len(markdown),
        "converter": LOCAL_CONVERTER,
    }
    if len(markdown.strip()) >= AUTO_FALLBACK_CHARS:
        _cache_store(digest, "local", "", markdown, result)
    return markdown, result


def convert(path: str, method: str, tier: str, language: str, bearer: str,
            timeout: int, verbose: bool = False, no_wait: bool = False,
            share: bool = False, force: bool = False):
    # Size check BEFORE reading: a 2GB file would be buffered in RAM just to be
    # rejected afterwards. os.path.getsize is a stat call, no read.
    try:
        size = os.path.getsize(path)
    except OSError as e:
        sys.exit(f"error: cannot read {path}: {e}")
    if size > MAX_BYTES:
        sys.exit(f"error: {path} is larger than 10MB (API limit)")
    if size == 0:
        sys.exit(f"error: {path} is empty")
    with open(path, "rb") as fh:
        data = fh.read()
    if len(data) > MAX_BYTES:
        # the file grew between stat and read (or a sparse/odd file) — re-check
        sys.exit(f"error: {path} is larger than 10MB (API limit)")
    digest = hashlib.sha256(data).hexdigest()

    # ── cache hit: instant return ────────────────────────────────────────
    if not force:
        cached = _cache_load(digest, method, tier)
        if cached:
            md, meta = cached
            age_min = int((time.time() - meta.get("ts", 0)) / 60)
            if verbose:
                print(f"pdf2md: cache hit ({method}, {age_min}m old) — skipping upload+conversion",
                      file=sys.stderr)
            return md, {"pages": meta.get("pages"), "chars": meta.get("chars"),
                        "converter": f"cache/{meta.get('converter') or method}"}

    # ── job attach: a previous run left a job for exactly this file+method ─
    if not force:
        jobs = _jobs_load()
        entry = jobs.get(f"{digest[:20]}:{method}")
        if isinstance(entry, dict) and entry.get("job_id"):
            job_id = entry["job_id"]
            try:
                r = requests.get(f"{API_BASE}/pdf/jobs/{job_id}",
                                 headers={"Authorization": f"Bearer {bearer}"}, timeout=15)
            except requests.exceptions.RequestException:
                r = None  # loud-ok: attach is an optimization; fall through to a fresh submit
            if r is not None and r.status_code == 200:
                status = r.json().get("status")
                if verbose:
                    print(f"pdf2md: re-attaching to job {job_id[:8]}… (status: {status})",
                          file=sys.stderr)
                # done → wait_job's first poll returns immediately; running →
                # poll it; failed/error/cancelled → wait_job exits loudly.
                md, body = wait_job({"job_id": job_id}, bearer, verbose,
                                    max(timeout, 600), share=share)
                _cache_store(digest, method, tier, md, body)
                return md, body
            # unknown/expired (404) or server error: drop the stale entry, submit fresh
            jobs.pop(f"{digest[:20]}:{method}", None)
            _jobs_save(jobs)

    params = {"method": method}
    if method == "llamaparse":
        params["tier"] = tier
        params["language"] = language
        if no_wait:
            params["wait"] = "false"  # async job: dodges the server-side sync timeout
    if share:
        params["transfer"] = "throway"  # result as 4h link instead of inline text
    resp = requests.post(
        API_URL,
        headers={"Authorization": f"Bearer {bearer}"},
        files={"file": (os.path.basename(path), data, "application/pdf")},
        params=params,
        timeout=timeout,
    )
    detail = ""
    try:
        detail = resp.json().get("detail", "")
    except Exception:
        pass  # loud-ok: optional error detail; the real error below exits loudly
    if resp.status_code == 401:
        sys.exit("error: 401 authentication failed. Check the token: credgoo FETCH_URL_BEARER")
    if resp.status_code == 413:
        sys.exit("error: 413 too large (API limit: 10MB / 500 pages)")
    if resp.status_code == 429:
        sys.exit("error: 429 rate limit, llamaparse quota exhausted, or job queue full — retry later")
    if resp.status_code == 502:
        sys.exit("error: 502 llamaparse failure"
                 + (" or throway transfer failed — retry without --share" if share else " — retry"))
    if resp.status_code == 503:
        if share:
            sys.exit("error: 503 throway transfer disabled server-side (or llamaparse key missing)")
        sys.exit("error: 503 llamaparse key not configured server-side")
    if resp.status_code == 504:
        if method == "pdfplumber":
            sys.exit("error: 504 local conversion exceeded the server-side "
                     "watchdog (60s) — pathological PDF; try --method llamaparse "
                     "(cloud OCR) or split the file")
        sys.exit("error: 504 job deadline exceeded server-side (default 20 min) — retry with --no-wait")
    if resp.status_code == 202:
        # long document -> async job (forced beyond ~40 pages); poll until
        # done. Async conversions outlive the sync timeout by design (local:
        # ~0.5-0.8s/page on the server box) — the poll budget is therefore at
        # least 600s, however small the request timeout was.
        queued = resp.json()
        jobs = _jobs_load()
        jobs[f"{digest[:20]}:{method}"] = {"job_id": queued.get("job_id"),
                                            "ts": time.time(), "file": os.path.basename(path)}
        _jobs_save(jobs)  # re-runs attach to this job instead of re-submitting
        md, body = wait_job(queued, bearer, verbose,
                            max(timeout, 600), share=share)
        _cache_store(digest, method, tier, md, body)
        return md, body
    if resp.status_code >= 400:
        raise ApiError(resp.status_code, detail)
    result = resp.json()
    markdown = result.get("markdown", "")
    _cache_store(digest, method, tier, markdown, result)
    return markdown, result


def default_out_path(pdf_path: str) -> str:
    """Default output location: md/<name>.pdf.md next to the PDF.

    abd.pdf -> ./md/abd.pdf.md — one PDF, one markdown twin, a predictable
    place. The .pdf.md suffix keeps the pair adjacent in listings and makes
    the origin obvious.
    """
    pdf_dir = os.path.dirname(os.path.abspath(pdf_path))
    return os.path.join(pdf_dir, "md", os.path.basename(pdf_path) + ".md")


def convert_or_exit(args, method: str, bearer: str, timeout: int):
    """convert() with a -v heartbeat and clean network-error exits."""
    try:
        with heartbeat(f"waiting for {method}", args.verbose,
                       hint="large scans take minutes"):
            return convert(args.pdf, method, args.tier, args.language, bearer,
                           timeout, verbose=args.verbose, no_wait=args.no_wait,
                           share=args.share, force=args.force)
    except requests.exceptions.Timeout:
        sys.exit(f"error: conversion took >{timeout}s — large documents can take "
                 f"minutes; retry with a higher --timeout")
    except requests.exceptions.RequestException as e:
        sys.exit(f"error: request failed: {e}")


def main():
    parser = argparse.ArgumentParser(
        prog="pdf2md",
        description="Convert a PDF to Markdown — local conversion (pdfplumber), remote OCR only for scans.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=("examples:\n"
                "  pdf2md document.pdf\n"
                "  pdf2md document.pdf --method local\n"
                "  pdf2md scan.pdf --method llamaparse\n"
                "  pdf2md doc.pdf --out doc.md\n"
                "  pdf2md scan.pdf --method llamaparse --tier agentic"),
    )
    parser.add_argument("pdf", help="path to the PDF file")
    parser.add_argument("--method", choices=["auto", "local", "pdfplumber", "llamaparse"],
                        default="auto",
                        help="auto (default): local pdfplumber first, remote llamaparse OCR fallback for scans")
    parser.add_argument("--tier", default="fast",
                        choices=["fast", "cost_effective", "agentic", "agentic_plus"],
                        help="llamaparse tier (default: fast)")
    parser.add_argument("--language", default="de", help="OCR language hint (default: de)")
    parser.add_argument("--out", metavar="FILE",
                        help="write markdown to FILE (default: md/<name>.pdf.md "
                             "next to the PDF)")
    parser.add_argument("--stdout", action="store_true",
                        help="write markdown to stdout instead of a file")
    parser.add_argument("--timeout", type=int, default=None,
                        help="request timeout in seconds (default: 180, 600 for llamaparse)")
    parser.add_argument("--no-wait", action="store_true",
                        help="llamaparse only: submit as async job and poll — use this "
                        "when sync conversion dies with 504 (typical for big scans)")
    parser.add_argument("--share", action="store_true",
                        help="share the result via skale.dev/throway (4h TTL): prints "
                        "the URL instead of the full text")
    parser.add_argument("--force", action="store_true",
                        help="bypass the result cache and the job registry — always "
                             "re-convert")
    parser.add_argument("--verbose", "-v", action="store_true", help="stats to stderr")
    args = parser.parse_args()

    args.pdf = os.path.expanduser(args.pdf)
    if not os.path.isfile(args.pdf):
        sys.exit(f"error: file not found: {args.pdf}")

    markdown = ""
    result: Dict[str, Any] = {}
    local_done = False
    local_scan_detected = False

    # ── Local-first path (pdfplumber: zero OCR, zero upload, zero token) ──
    if _should_use_local(args):
        if args.verbose:
            print("pdf2md: trying local extraction (pdfplumber)", file=sys.stderr)
        try:
            markdown, result = convert_local(args.pdf, verbose=args.verbose, force=args.force)
            if len(markdown.strip()) >= AUTO_FALLBACK_CHARS:
                local_done = True
            else:
                local_scan_detected = True
                if args.method == "local":
                    sys.exit(
                        f"error: local extraction got {len(markdown.strip())} chars "
                        f"(scanned PDF without text layer) — retry with --method llamaparse"
                    )
                if args.verbose:
                    print(
                        f"pdf2md: local got {len(markdown.strip())} chars -> scan? "
                        f"falling back to llamaparse",
                        file=sys.stderr,
                    )
        except LocalConvertError as e:
            if args.method == "local":
                sys.exit(f"error: {e}")
            if args.verbose:
                print(f"pdf2md: {e} — falling back to remote API", file=sys.stderr)

    # ── Remote API path (explicit remote flags, scan OCR, or local parse failure) ──
    if not local_done:
        bearer = resolve_bearer()
        method = args.method
        if method == "auto":
            method = "llamaparse" if local_scan_detected else "pdfplumber"
            if args.verbose:
                print(f"pdf2md: auto -> {method}", file=sys.stderr)
        timeout = args.timeout or DEFAULT_TIMEOUTS[method]

        try:
            markdown, result = convert_or_exit(args, method, bearer, timeout)
        except ApiError as e:
            # auto: a scan (422 no text) falls back to llamaparse below
            if not (args.method == "auto" and method == "pdfplumber" and e.status == 422):
                sys.exit(f"error: {e}")
            markdown, result = "", {"pages": None}

        if (method == "pdfplumber" and args.method == "auto"
                and markdown != SHARE_SKIPPED_DOWNLOAD
                and len(markdown.strip()) < AUTO_FALLBACK_CHARS):
            if args.verbose:
                print(f"pdf2md: pdfplumber got {len(markdown.strip())} chars -> scan? falling back to llamaparse",
                      file=sys.stderr)
            method = "llamaparse"
            timeout = args.timeout or DEFAULT_TIMEOUTS[method]
            try:
                markdown, result = convert_or_exit(args, method, bearer, timeout)
            except ApiError as e:
                sys.exit(f"error: {e}")

    if args.share and result.get("markdown_url"):
        print(result["markdown_url"])
        return
    if markdown == SHARE_SKIPPED_DOWNLOAD:
        # --share on a job whose result we did not download: the URL was already
        # printed above when markdown_url was set; nothing left to write.
        return

    if args.out:
        args.out = os.path.expanduser(args.out)
    elif not args.stdout:
        args.out = default_out_path(args.pdf)
    if args.out:
        out_dir = os.path.dirname(os.path.abspath(args.out))
        os.makedirs(out_dir, exist_ok=True)
        with open(args.out, "w", encoding="utf-8") as fh:
            fh.write(markdown)
        print(f"✓ {os.path.abspath(args.out)}  (pages={result.get('pages')}, chars={result.get('chars')}, "
              f"converter={result.get('converter', result.get('status'))})", file=sys.stderr)
    else:
        sys.stdout.write(markdown)
        if args.verbose:
            print(f"\n--- pages={result.get('pages')} chars={result.get('chars')} "
                  f"converter={result.get('converter', result.get('status'))}", file=sys.stderr)


if __name__ == "__main__":
    main()
