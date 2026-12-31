#!/usr/bin/env python3
"""Unit tests for SSE job waiting in pdf2mark.py (_sse_wait) — no network.

The SSE path is an ACCELERATOR with a hard contract: any failure mode
(older server, proxy eating the stream, stream ending without a terminal
event, env kill switch, deadline) must return None so the caller falls
back to proven 3s polling. These tests pin exactly that: SSE never
breaks a conversion, it can only make waiting snappier.

Runs under any python3 (monkeypatches requests.get in the module).
Invoked by tests/pdf2mark/test.sh.
"""
import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "pdf2mark" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import pdf2mark  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
    else:
        FAIL += 1
        print(f"  FAIL: {name}", file=sys.stderr)


class FakeSSE:
    """Simulates requests.get(stream=True) for an SSE endpoint."""

    def __init__(self, events, status_code=200):
        self.events = events  # list[str]: complete SSE wire lines
        self.status_code = status_code

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def iter_lines(self, decode_unicode=True):
        return iter(self.events)


def wire(status, **extra):
    """One complete SSE status event as wire lines (incl. trailing blank)."""
    payload = {"status": status, "expires_in": 7000}
    payload.update(extra)
    return ["event: status", "data: " + json.dumps(payload), ""]


def sse(events, status_code=200):
    fake = FakeSSE(events, status_code)

    def getter(url, **kw):
        return fake

    pdf2mark.requests.get = getter
    return fake


HDRS = {"Authorization": "Bearer x"}
DEADLINE = time.monotonic() + 60

# 1. happy path: transitions streamed, done snapshot returned
sse(wire("queued") + [": ping", ""] + wire("running") + wire("done", chars=12345))
body = pdf2mark._sse_wait("job123", HDRS, DEADLINE, False)
check("done snapshot returned", body and body["status"] == "done")
check("payload carried (chars)", body.get("chars") == 12345)
check("ttl carried (expires_in)", body.get("expires_in") == 7000)

# 2. failed event -> failed snapshot (caller exits with its error)
sse(wire("queued") + wire("failed", error="conversion failed: boom"))
body = pdf2mark._sse_wait("job123", HDRS, DEADLINE, False)
check("failed snapshot returned", body and body["status"] == "failed")
check("error carried", body.get("error") == "conversion failed: boom")

# 3. older server without the endpoint (404) -> None -> polling fallback
sse([], status_code=404)
check("404 -> None (fallback)", pdf2mark._sse_wait("job123", HDRS, DEADLINE, False) is None)

# 4. stream ends without terminal event -> None (fallback)
sse(wire("queued") + wire("running"))
check("stream end without terminal -> None", pdf2mark._sse_wait("job123", HDRS, DEADLINE, False) is None)

# 5. kill switch env -> None without any request
called = []

def boom(url, **kw):
    called.append(url)
    raise AssertionError("must not be called with PDF2MD_NO_SSE")

pdf2mark.requests.get = boom
os.environ["PDF2MD_NO_SSE"] = "1"
check("PDF2MD_NO_SSE -> None", pdf2mark._sse_wait("job123", HDRS, DEADLINE, False) is None)
check("kill switch makes no request", not called)
del os.environ["PDF2MD_NO_SSE"]

# 6. deadline already passed -> None without consuming the stream
sse(wire("queued") + wire("done"))
check("deadline passed -> None", pdf2mark._sse_wait("job123", HDRS, time.monotonic() - 1, False) is None)

# 7. request error (proxy reset) -> None, never an exception
def broken(url, **kw):
    raise pdf2mark.requests.RequestException("connection reset")

pdf2mark.requests.get = broken
try:
    check("request error -> None", pdf2mark._sse_wait("job123", HDRS, DEADLINE, False) is None)
except Exception as e:
    check(f"request error must not raise ({e})", False)

# 8. malformed data line -> None, never an exception
sse(["event: status", "data: {not json", ""])
try:
    check("malformed json -> None", pdf2mark._sse_wait("job123", HDRS, DEADLINE, False) is None)
except Exception as e:
    check(f"malformed json must not raise ({e})", False)


# ── 9. pages-aware poll budget (_poll_budget_for_pages) ──────────────────
# Vorfall 2026-10-22: 222 Seiten > 600s statisches Budget -> Fehler, obwohl
# der Job kurz danach fertig war. Real gemessen: 2.7–9 s/Seite -> Budget
# pages×10s+120s (großzügiger oberer Rand).
B = pdf2mark._poll_budget_for_pages
check("222 pages -> 2220+120=2340s (covers the observed ~29min)",
      B(222, 600) == 222 * 10 + 120)
check("316 pages -> 3280s (st7789v case, >19min observed)",
      B(316, 600) == 316 * 10 + 120)
check("small doc keeps base when pages-budget is smaller",
      B(30, 600) == 600)  # 30×10+120=420 < 600 -> base wins
check("unknown pages -> base", B(None, 600) == 600)
check("zero pages -> base", B(0, 600) == 600)
check("garbage pages -> base", B("many", 600) == 600)
check("negative pages -> base", B(-5, 600) == 600)

# ── 10. _poll_wait extends the deadline once pages are known ─────────────
# Simulierter Job: 1. Poll running(222 pages), 2. Poll done. time.sleep wird
# gepatcht (kein echtes Warten); requests.get liefert die Fake-Antworten.
class _FakeResp:
    def __init__(self, payload, status_code=200):
        self._p = payload
        self.status_code = status_code
    def json(self):
        return self._p

_poll_calls = {"n": 0}
_real_sleep = pdf2mark.time.sleep
pdf2mark.time.sleep = lambda s: None

def _seq_get(url, **kw):
    _poll_calls["n"] += 1
    if _poll_calls["n"] == 1:
        return _FakeResp({"status": "running", "pages": 222})
    return _FakeResp({"status": "done", "markdown": "ok", "pages": 222})

pdf2mark.requests.get = _seq_get
_short_deadline = pdf2mark.time.monotonic() + 1  # would expire next loop!
try:
    body = pdf2mark._poll_wait("jobX", "http://x/jobs/jobX", {}, _short_deadline, False)
    check("_poll_wait survives a short deadline via pages-extension",
          body.get("status") == "done" and _poll_calls["n"] == 2)
except SystemExit as e:
    check(f"_poll_wait must not exit while pages-budget covers the job ({e})", False)
finally:
    pdf2mark.time.sleep = _real_sleep

# ── 11. Local-first routing (_should_use_local) ─────────────────────────
def _pm_args(method="auto", share=False, no_wait=False):
    return argparse.Namespace(method=method, share=share, no_wait=no_wait)


orig_url = os.environ.pop("PDF2MD_URL", None)
orig_mod = pdf2mark.local_convert
pdf2mark.local_convert = object()
try:
    check("auto uses local when pdfplumber present and no PDF2MD_URL",
          pdf2mark._should_use_local(_pm_args("auto")) is True)
    check("--method local always uses local",
          pdf2mark._should_use_local(_pm_args("local")) is True)
    check("--method pdfplumber uses remote API",
          pdf2mark._should_use_local(_pm_args("pdfplumber")) is False)
    check("--method llamaparse uses remote API",
          pdf2mark._should_use_local(_pm_args("llamaparse")) is False)
    check("--share routes to remote API",
          pdf2mark._should_use_local(_pm_args("auto", share=True)) is False)
    check("--no-wait routes to remote API",
          pdf2mark._should_use_local(_pm_args("auto", no_wait=True)) is False)
    os.environ["PDF2MD_URL"] = "http://127.0.0.1:9999/pdf/to_md"
    check("explicit PDF2MD_URL routes auto to remote API",
          pdf2mark._should_use_local(_pm_args("auto")) is False)
    check("explicit --method local still stays local even with PDF2MD_URL",
          pdf2mark._should_use_local(_pm_args("local")) is True)
    del os.environ["PDF2MD_URL"]
    pdf2mark.local_convert = None
    check("auto falls back to remote when pdfplumber absent",
          pdf2mark._should_use_local(_pm_args("auto")) is False)
finally:
    pdf2mark.local_convert = orig_mod
    if orig_url is not None:
        os.environ["PDF2MD_URL"] = orig_url

# ── 12. Local converter: structure from a real (hand-made) PDF ──────────
def _pdf(pages):
    """Minimal PDF; pages = [[(font, size, x, y, text)] or raw content strings]."""
    objs = ["<< /Type /Catalog /Pages 2 0 R >>", None,
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
            "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold >>"]
    kids = []
    for items in pages:
        body = "\n".join(i if isinstance(i, str) else "BT /%s %s Tf %s %s Td (%s) Tj ET" % i for i in items)
        objs.append("<< /Length %d >>\nstream\n%s\nendstream" % (len(body), body))
        objs.append("<< /Type /Page /Parent 2 0 R /MediaBox [0 0 600 800] /Contents %d 0 R "
                    "/Resources << /Font << /F 3 0 R /B 4 0 R >> >> >>" % len(objs))
        kids.append("%d 0 R" % len(objs))
    objs[1] = "<< /Type /Pages /Count %d /Kids [%s] >>" % (len(kids), " ".join(kids))
    out, offs = "%PDF-1.4\n", []
    for i, o in enumerate(objs, 1):
        offs.append(len(out))
        out += "%d 0 obj\n%s\nendobj\n" % (i, o)
    xref = len(out)
    out += "xref\n0 %d\n0000000000 65535 f \n" % (len(objs) + 1) + "".join("%010d 00000 n \n" % o for o in offs)
    out += "trailer << /Size %d /Root 1 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objs) + 1, xref)
    f = tempfile.NamedTemporaryFile(suffix=".pdf", delete=False)
    f.write(out.encode("latin-1"))
    f.close()
    return f.name


def _md(pages):
    path = _pdf(pages)
    try:
        return pdf2mark.local_convert.convert(path)[0]
    finally:
        os.unlink(path)


if pdf2mark.local_convert is None:
    print("  WARN: pdfplumber missing here - converter tests skipped (run via uv)")
else:
    rows = [("Model", "2023", "2024"), ("Alpha", "1,410.0", "112.7"), ("Beta", "9.5", "41.1"), ("Gamma", "7.0", "8.0")]
    grid = [("F", 10, x, 600 - 14 * r, c) for r, row in enumerate(rows) for x, c in zip((60, 200, 300), row)]
    md = _md([[("B", 18, 60, 740, "Annual Report"), ("F", 10, 60, 700, "This is an exam-"),
               ("F", 10, 60, 688, "ple paragraph over two lines."), *grid]])
    check("local: big line becomes a heading", "# Annual Report" in md)
    check("local: paragraph joined, hyphen removed", "This is an example paragraph over two lines." in md)
    check("local: number rows become a table", "| Alpha | 1,410.0 | 112.7 |" in md and "| --- | --- | --- |" in md)
    rules = ["60 %d m 400 %d l S" % (y, y) for y in (612, 596, 552)]
    md = _md([[*rules, *grid, ("F", 10, 60, 500, "Text after it.")]])
    check("local: table between rules, text stays outside",
          "| Beta | 9.5 | 41.1 |" in md and md.rstrip().endswith("Text after it."))
    left = [("F", 10, 50, 700 - 12 * i, "left column line number %s here" % "abcdefghijklmnop"[i]) for i in range(16)]
    right = [("F", 10, 330, 700 - 12 * i, "right column line number %s here" % "abcdefghijklmnop"[i]) for i in range(16)]
    md = _md([left + right])
    check("local: two columns are read one after the other", md.rindex("left column") < md.index("right column"))
    side = "BT /F 20 Tf 0 1 -1 0 20 300 Tm (arXiv stamp) Tj ET"
    pages = [[("F", 8, 60, 780, "Bulletin page %d" % n), side, ("F", 10, 60, 600, "Body of sheet %d stays." % n)]
             for n in range(1, 5)]
    md = _md(pages)
    check("local: running header and margin stamp dropped, body and page marks kept",
          "Bulletin" not in md and "stamp" not in md and md.count("stays.") == 4 and "<!-- page 4 -->" in md)
    check("local: no text layer gives an empty result", _md([["0 0 10 10 re f"]]) == "")
    long_pdf = _pdf([[("F", 10, 60, 600, "Sheet %d content." % n)] for n in range(1, 25)])
    many = subprocess.run([sys.executable, str(SCRIPTS / "pdf2mark.py"), long_pdf, "--method", "local", "--stdout",
                           "--force"], capture_output=True, text=True, check=False).stdout
    os.unlink(long_pdf)
    check("local: long documents (worker processes) keep the page order",
          [int(x) for x in re.findall(r"Sheet (\d+)", many)] == list(range(1, 25)))

# Tombstone: super-lightweight local only — zero heavy ML/OCR deps locally
_pyproject = (Path(pdf2mark.__file__).resolve().parents[1] / "pyproject.toml").read_text(encoding="utf-8").lower()
for _heavy in ("pymupdf", "onnxruntime", "tesseract", "rapidocr", "docling", "easyocr"):
    check(f"no heavy/local-OCR dep {_heavy} in pyproject.toml", _heavy not in _pyproject)

print("")
print(f"PASS={PASS} FAIL={FAIL}")
sys.exit(0 if FAIL == 0 else 1)
