#!/usr/bin/env bash
# pdf2mark test suite
#   bash tests/pdf2mark/test.sh
# Live conversion needs a reachable API + token (credgoo FETCH_URL_BEARER);
# without them those checks WARN honestly. The llamaparse scan path uploads
# the document to LlamaCloud and costs credits — opt in: PDF2MD_TEST_SCAN=1.
set -uo pipefail
cd "$(dirname "$0")/../.."
ROOT=$(pwd)
PM_OUTDIR="$(mktemp -d)"; PM_OUT="$PM_OUTDIR/pdf2mark.out"   # run-private (see visualize suite)

SKILL=skills/pdf2mark
SCRIPT="$SKILL/pdf2mark"
PY="$SKILL/scripts/pdf2mark.py"
PASS=0; FAIL=0; WARN=0

ok()   { PASS=$((PASS+1)); }
bad()  { FAIL=$((FAIL+1)); echo "  FAIL: $1" >&2; }
warn() { WARN=$((WARN+1)); echo "  WARN (network-dependent, skipped honestly): $1" >&2; }

check() { # check <desc> <expected-exit> <cmd...>
    local desc="$1" want="$2"; shift 2
    "$@" >"$PM_OUT" 2>&1
    local got=$?
    if [ "$got" -eq "$want" ]; then ok; else bad "$desc (want exit $want, got $got)"; fi
}

echo "pdf2mark tests"
echo "-------------"

# structure (house convention: SKILL.md, install.sh, install.bat, .gitignore, launcher)
[ -f "$SKILL/SKILL.md" ] && ok || bad "SKILL.md missing"
[ -f "$SKILL/install.sh" ] && ok || bad "install.sh missing"
[ -f "$SKILL/install.bat" ] && ok || bad "install.bat missing"
[ -f "$SKILL/.gitignore" ] && ok || bad ".gitignore missing"
[ -f "$SKILL/pyproject.toml" ] && ok || bad "pyproject.toml missing"
[ -f "$PY" ] && ok || bad "scripts/pdf2mark.py missing"
[ -x "$SCRIPT" ] && ok || bad "launcher not executable"
grep -q 'scripts/lib/launcher\.sh' "$SCRIPT" && ok || bad "launcher must source scripts/lib/launcher.sh"
grep -q 'GIT_ROOT=' scripts/lib/launcher.sh && ok || bad "launcher.sh must resolve enclosing git root (GIT_ROOT)"
grep -q 'GIT_ROOT/.git' scripts/lib/launcher.sh && ok || bad "auto-update guard must use GIT_ROOT/.git"

# frontmatter: name + version, version aligned with pyproject
head -1 "$SKILL/SKILL.md" | grep -q '^---$' && ok || bad "SKILL.md missing frontmatter"
grep -q '^name: pdf2mark' "$SKILL/SKILL.md" && ok || bad "frontmatter name: pdf2mark"
grep -q '^description:' "$SKILL/SKILL.md" && ok || bad "frontmatter description missing"
FMV=$(grep -m1 'version:' "$SKILL/SKILL.md" | grep -o '[0-9][0-9.]*')
PYV=$(grep -m1 '^version' "$SKILL/pyproject.toml" | grep -o '[0-9][0-9.]*')
[ -n "$FMV" ] && [ "$FMV" = "$PYV" ] && ok || bad "version mismatch SKILL.md($FMV) vs pyproject($PYV)"

# progressive disclosure: lean SKILL.md, details in linked references/
LINES=$(wc -l < "$SKILL/SKILL.md")
[ "$LINES" -le 100 ] && ok || bad "SKILL.md too long: $LINES lines (house rule: <100)"
[ -f "$SKILL/references/api.md" ] && ok || bad "references/api.md missing"
grep -q 'references/api.md' "$SKILL/SKILL.md" && ok || bad "SKILL.md does not link references/api.md"

# gitignore guards the venv (pi package updates run git clean -fdx)
grep -q '^\.venv/$' "$SKILL/.gitignore" && ok || bad ".gitignore misses .venv/"
grep -q '^\.last-update$' "$SKILL/.gitignore" && ok || bad ".gitignore misses .last-update"
git check-ignore -q "$SKILL/.last-update" && ok || bad ".last-update not ignored"

# usage / error exits (offline-safe: file check runs before token resolve)
check "no args → exit 2" 2 "$SCRIPT"
check "--help → exit 0" 0 "$SCRIPT" --help
check "missing file → exit 1" 1 "$SCRIPT" /nonexistent.pdf
check "unknown flag → exit 2" 2 "$SCRIPT" --bogus /nonexistent.pdf

# size guard: an oversized file is rejected by stat, not by reading it into RAM
# (regression: convert() used to open()+read() first — a 2GB file was buffered
# before the 10MB check fired). Empty files get their own clean error.
BIG=$(mktemp)
dd if=/dev/zero of="$BIG" bs=1024 count=11264 2>/dev/null   # 11 MB > 10 MB limit
check "oversized file → exit 1" 1 "$SCRIPT" "$BIG"
grep -q "larger than 10MB" "$PM_OUT" && ok || bad "oversized message lacks the limit"
EMPTY=$(mktemp)
check "empty file → exit 1" 1 "$SCRIPT" "$EMPTY"
grep -q "is empty" "$PM_OUT" && ok || bad "empty-file message missing"
rm -f "$BIG" "$EMPTY"

# path handling: relative paths + ~ expansion resolve against the caller's cwd
( cd /tmp && "$ROOT/$SCRIPT" pdf2mark-rel-missing.pdf >"$PM_OUT" 2>&1 )
[ $? -eq 1 ] && ok || bad "missing relative file → exit 1"
"$SCRIPT" '~/pdf2mark-nonexistent.pdf' >"$PM_OUT" 2>&1
[ $? -eq 1 ] && grep -q "$HOME/pdf2mark-nonexistent.pdf" "$PM_OUT" && ok \
    || bad "~/ in arguments not expanded"

# launcher flags (convention: --update/--selfcheck)
check "--selfcheck → exit 0" 0 "$SCRIPT" --selfcheck
grep -q "pdf2mark v" "$PM_OUT" && ok || bad "selfcheck shows version"
grep -q "dir:" "$PM_OUT" && ok || bad "selfcheck shows dir"
check "--update → exit 0" 0 "$SCRIPT" --update
grep -q "Updated" "$PM_OUT" && ok || bad "--update reports Updated"
[ -f "$SKILL/.last-update" ] && ok || bad "stamp file created"

# default output: md/<name>.pdf.md next to the PDF (no --out, no --stdout)
# offline-safe: the file check fires before token resolve, so a missing file
# still exits 1 — and default_out_path is pure path logic, unit-testable.
if command -v python3 >/dev/null 2>&1; then
    OUT=$(python3 -c "
import sys; sys.path.insert(0, '$ROOT/skills/pdf2mark/scripts')
from pdf2mark import default_out_path
print(default_out_path('$ROOT/skills/pdf2mark/abd.pdf'))" 2>&1)
    [ "$OUT" = "$ROOT/skills/pdf2mark/md/abd.pdf.md" ] && ok \
        || bad "default out path wrong: $OUT"
    # --out and --stdout must still exist as flags
    grep -q '"--stdout"' "$PY" && ok || bad "--stdout flag missing"
    grep -q 'default_out_path' "$PY" && ok || bad "default_out_path not used"
    grep -q 'os.makedirs' "$PY" && ok || bad "md/ dir is not created (os.makedirs)"
else
    warn "python3 missing — default-output checks skipped"
fi

make_fixture() { # make_fixture <out.pdf> — text-layer PDF via cupsfilter, ps2pdf fallback
    printf 'Skale pdf2mark Funktionstest\nZeile zwei mit Umlauten: Aoeuess.\n' > /tmp/pdf2mark-fixture.txt
    cupsfilter /tmp/pdf2mark-fixture.txt > "$1" 2>/dev/null
    if [ ! -s "$1" ] && command -v ps2pdf >/dev/null 2>&1; then
        cat > /tmp/pdf2mark-fixture.ps <<'PS'
%!PS
/Helvetica findfont 12 scalefont setfont
72 720 moveto (Skale pdf2mark Funktionstest) show
72 700 moveto (Zeile zwei mit Umlauten: Aoeuess.) show
showpage
PS
        ps2pdf /tmp/pdf2mark-fixture.ps "$1" 2>/dev/null
    fi
}

# token available? (env wins, then credgoo)
TOKEN=no
[ -n "${PDF2MD_BEARER:-}" ] || [ -n "${FETCH_URL_BEARER:-}" ] && TOKEN=env
if [ "$TOKEN" = no ] && command -v credgoo >/dev/null 2>&1 \
        && [ -n "$(credgoo FETCH_URL_BEARER 2>/dev/null | head -1)" ]; then
    TOKEN=credgoo
fi
# the global credgoo CLI can be broken while the skill's own venv credgoo works
# (the launcher installs it via uv sync) — probe the venv the same way the CLI does
if [ "$TOKEN" = no ] && [ -x "$HOME/.cache/skale-skills/pdf2mark/bin/python" ]; then
    if "$HOME/.cache/skale-skills/pdf2mark/bin/python" -c \
        "from credgoo import get_api_key; import sys; sys.exit(0 if get_api_key('FETCH_URL_BEARER') else 1)" 2>/dev/null; then
        TOKEN=credgoo
    fi
fi

# live smoke: text-layer PDF via local pdfplumber (offline, zero token, zero OCR)
FIXTXT=/tmp/pdf2mark-fixture.txt
FIXPDF=/tmp/pdf2mark-fixture.pdf
make_fixture "$FIXPDF"
if [ -s "$FIXPDF" ]; then
    LOC_DIR=$(mktemp -d)
    PDF2MD_CACHE="$LOC_DIR/cache" PDF2MD_BEARER="" FETCH_URL_BEARER="" \
        "$SCRIPT" "$FIXPDF" --method local --stdout >"$LOC_DIR/out.md" 2>"$LOC_DIR/err.log"
    [ $? -eq 0 ] && grep -q "Funktionstest" "$LOC_DIR/out.md" && ok \
        || bad "offline --method local failed (stderr: $(head -2 "$LOC_DIR/err.log"))"
    PDF2MD_CACHE="$LOC_DIR/cache" PDF2MD_BEARER="" FETCH_URL_BEARER="" \
        "$SCRIPT" "$FIXPDF" --out "$LOC_DIR/auto.md" -v >"$LOC_DIR/auto.err" 2>&1
    [ $? -eq 0 ] && grep -q "Funktionstest" "$LOC_DIR/auto.md" && grep -q "local" "$LOC_DIR/auto.err" && ok \
        || bad "auto local-first failed without token (stderr: $(head -3 "$LOC_DIR/auto.err"))"
    rm -rf "$LOC_DIR"
else
    warn "offline local pdfplumber smoke skipped (cannot build PDF fixture)"
fi

# live smoke: text-layer PDF via API (no cloud OCR cost)
if [ "$TOKEN" = no ]; then
    warn "live conversion skipped (no token: PDF2MD_BEARER/FETCH_URL_BEARER/credgoo)"
else
    make_fixture "$FIXPDF"
    if [ ! -s "$FIXPDF" ]; then
        warn "live conversion skipped (cannot build PDF fixture)"
    else
        check "live convert → exit 0" 0 "$SCRIPT" "$FIXPDF" --out /tmp/pdf2mark-out.md
        if [ -s /tmp/pdf2mark-out.md ]; then
            ok
            grep -q "Funktionstest" /tmp/pdf2mark-out.md && ok || bad "markdown lacks fixture text"
        else
            bad "live conversion produced empty output"
        fi
        check "live convert --method pdfplumber → exit 0" 0 \
            "$SCRIPT" "$FIXPDF" --method pdfplumber --out /tmp/pdf2mark-out2.md

        # default output: no --out → md/<name>.pdf.md next to the PDF
        DEFDIR=$(mktemp -d)
        cp "$FIXPDF" "$DEFDIR/abd.pdf"
        ( cd "$DEFDIR" && "$ROOT/$SCRIPT" abd.pdf ) >"$PM_OUT" 2>&1
        [ -s "$DEFDIR/md/abd.pdf.md" ] && ok \
            || bad "default output md/abd.pdf.md not written (stderr: $(head -2 "$PM_OUT"))"
        grep -q "Funktionstest" "$DEFDIR/md/abd.pdf.md" 2>/dev/null && ok \
            || bad "default output lacks fixture text"
        # --stdout restores the old behavior
        ( cd "$DEFDIR" && "$ROOT/$SCRIPT" abd.pdf --stdout ) >"$PM_OUT-stdout" 2>/dev/null
        grep -q "Funktionstest" "$PM_OUT-stdout" && ok \
            || bad "--stdout did not write markdown to stdout"
        rm -rf "$DEFDIR"

        # relative in+out resolve against the caller's cwd, not the skill dir
        TESTCWD=$(mktemp -d)
        cp "$FIXPDF" "$TESTCWD/rel.pdf"
        ( cd "$TESTCWD" && "$ROOT/$SCRIPT" rel.pdf --out rel-out.md ) >"$PM_OUT" 2>&1
        [ -s "$TESTCWD/rel-out.md" ] && ok || bad "relative paths don't resolve against caller cwd"
        rm -rf "$TESTCWD"

        # robustness: network timeout → clean error, never a traceback
        # (blackhole address + tiny timeout; PDF2MD_URL is a supported override.
        # --force: an earlier live check may have cached FIXPDF — a cache hit
        # would never touch the network and defeat the timeout test.)
        PDF2MD_URL="http://10.255.255.1:9/" timeout 30 \
            "$SCRIPT" "$FIXPDF" --timeout 2 --force >"$PM_OUT" 2>&1
        got=$?
        [ "$got" -eq 1 ] && ok || bad "blackhole timeout exit (want 1, got $got)"
        grep -q "Traceback" "$PM_OUT" && bad "timeout leaked a traceback" || ok
        grep -q "retry with a higher --timeout" "$PM_OUT" && ok \
            || bad "timeout message lacks retry hint"
    fi
fi

# --share on an async job: the URL is printed, the markdown NOT downloaded
# (regression: wait_job downloaded the shared result before main() could see
# --share, transferring the whole document for nothing). Mocked API: 202 job ->
# done with markdown_url; the mock COUNTS downloads of that URL.
if command -v python3 >/dev/null 2>&1; then
    # The mock needs a real PDF but NO token — build the fixture independently of
    # the live-token block above (which only runs when a token exists).
    if [ ! -s "$FIXPDF" ]; then
        make_fixture "$FIXPDF"
    fi
    if [ ! -s "$FIXPDF" ]; then
        warn "share-path mock skipped (cannot build PDF fixture)"
    else
    MOCKDIR=$(mktemp -d)
    cat > "$MOCKDIR/mock_api.py" <<'MOCK'
import http.server, json, sys, threading

PORT = int(sys.argv[1])
HITS = {"downloads": 0}

class H(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0))
        self.rfile.read(n)
        body = json.dumps({"job_id": "job-test-123", "status": "queued", "poll": "/pdf/jobs/job-test-123"}).encode()
        self.send_response(202)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)
    def do_GET(self):
        # count ONLY the markdown download, not the job polls
        if not self.path.startswith("/pdf/jobs/"):
            HITS["downloads"] += 1
        if self.path.startswith("/pdf/jobs/"):
            body = json.dumps({"status": "done", "markdown_url": f"http://127.0.0.1:{PORT}/md", "expires_in": 7200}).encode()
            self.send_response(200)
        else:  # the markdown_url itself
            HITS["downloads"] += 1
            body = b"# shared markdown that must NOT be fetched with --share"
            self.send_response(200)
        self.send_header("Content-Type", "application/json" if self.path.startswith("/pdf/jobs/") else "text/plain")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers(); self.wfile.write(body)

import signal
def _bye(*_):
    print("DOWNLOADS=%d" % HITS["downloads"], file=sys.stderr, flush=True)
    raise SystemExit(0)
signal.signal(signal.SIGTERM, _bye)
srv = http.server.HTTPServer(("127.0.0.1", PORT), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
print("ready", flush=True)
import time, atexit
atexit.register(lambda: print("DOWNLOADS=%d" % HITS["downloads"], file=sys.stderr, flush=True))
time.sleep(60)
MOCK
    python3 "$MOCKDIR/mock_api.py" 8731 >"$MOCKDIR/ready" 2>&1 &
    MOCKPID=$!
    for _ in $(seq 1 40); do grep -q ready "$MOCKDIR/ready" 2>/dev/null && break; sleep 0.25; done
    if grep -q ready "$MOCKDIR/ready" 2>/dev/null; then
        # the mock answers 202 -> pdf2mark polls -> done with markdown_url.
        # With --share it must print the URL and NOT download the markdown.
        PDF2MD_URL="http://127.0.0.1:8731/pdf/to_md" PDF2MD_BEARER="test-token" \
            "$SCRIPT" "$FIXPDF" --share --no-wait --timeout 30 --force >"$MOCKDIR/out" 2>&1
        got=$?
        [ "$got" -eq 0 ] && ok || bad "--share async job exit (want 0, got $got): $(head -2 "$MOCKDIR/out")"
        grep -q "http://127.0.0.1:8731/md" "$MOCKDIR/out" && ok || bad "--share did not print the URL"
        grep -q "shared markdown that must NOT be fetched" "$MOCKDIR/out" && bad "--share downloaded the markdown anyway" || ok
    else
        warn "share-path mock could not start — skipped"
    fi
    # the mock reports its markdown-download counter on SIGTERM — read it AFTER
    # the kill, otherwise we grep before the handler flushed.
    kill -TERM $MOCKPID 2>/dev/null
    for _ in $(seq 1 20); do grep -q "DOWNLOADS=" "$MOCKDIR/ready" 2>/dev/null && break; sleep 0.1; done
    if grep -q "DOWNLOADS=0" "$MOCKDIR/ready" 2>/dev/null; then
        ok "share-path mock ran (download counter available)"
        ok "--share did not fetch the markdown URL"
    elif grep -q "DOWNLOADS=[1-9]" "$MOCKDIR/ready" 2>/dev/null; then
        bad "--share fetched the markdown URL (DOWNLOADS>0)"
    else
        warn "share-path mock counter unavailable — download check skipped"
    fi
    kill $MOCKPID 2>/dev/null
    rm -rf "$MOCKDIR"
    fi
else
    warn "python3 missing — share-path mock skipped"
fi

# SSE unit tests (no network): _sse_wait contract — every failure mode
# returns None so polling takes over; SSE never breaks a conversion.
if command -v python3 &>/dev/null && [ -f "tests/pdf2mark/test_unit.py" ]; then
    # the skill's own environment: the converter tests need pdfplumber
    if OUT=$(UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-$HOME/.cache/skale-skills/pdf2mark}" uv run -q --project skills/pdf2mark python "tests/pdf2mark/test_unit.py" 2>&1); then
        check "sse unit tests (FAIL=0)" 0 true
    else
        check "sse unit tests" 1 false
        echo "$OUT" | sed 's/^/    /' >&2
    fi
    check "sse helper present" 0 grep -q "_sse_wait" "$PY"
    check "poll fallback kept" 0 grep -q "_poll_wait" "$PY"
    check "kill switch documented" 0 grep -q "PDF2MD_NO_SSE" "$PY"
else
    warn "python3 or test_unit.py missing — SSE unit tests skipped"
fi

# scan path (llamaparse) — uploads to LlamaCloud + costs credits; opt-in only
if [ "${PDF2MD_TEST_SCAN:-0}" = "1" ]; then
    if [ "$TOKEN" != no ] && [ -s "$FIXPDF" ]; then
        check "live llamaparse → exit 0" 0 "$SCRIPT" "$FIXPDF" --method llamaparse -v
    else
        warn "scan test skipped (no token or fixture)"
    fi
else
    warn "llamaparse scan path not exercised (opt in: PDF2MD_TEST_SCAN=1)"
fi

# ── Result cache + job attach (offline, mock API) ──────────────────────
# A local mock server speaks just enough of the pdf API to exercise the
# client-side cache (hit/miss/--force) and the job registry (202 → attach)
# without any network. Counts POSTs (submissions) and GETs (polls/attaches).
if command -v python3 >/dev/null 2>&1 \
        && command -v uv >/dev/null 2>&1; then
    MOCK_DIR=$(mktemp -d)
    cat > "$MOCK_DIR/server.py" <<'MEOF'
import json, os, sys
from http.server import BaseHTTPRequestHandler, HTTPServer

COUNTERS = os.environ["MOCK_COUNTERS"]
MODEFILE = os.environ["MOCK_MODEFILE"]
JOB_MD = "# converted via job — mock result\n"

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _send(self, code, obj):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def _count(self, key):
        c = {"posts": 0, "gets": 0}
        try: c.update(json.load(open(COUNTERS)))
        except Exception: pass
        c[key] += 1
        json.dump(c, open(COUNTERS, "w"))
    def do_POST(self):
        n = int(self.headers.get("Content-Length", 0)); self.rfile.read(n)
        self._count("posts")
        if os.path.exists(MODEFILE):
            self._send(202, {"job_id": "j1"})
        else:
            self._send(200, {"markdown": "# fresh convert — mock result\n", "pages": 3, "chars": 29,
                             "converter": "pdfplumber"})
    def do_GET(self):
        self._count("gets")
        self._send(200, {"status": "done", "markdown": JOB_MD, "pages": 9, "chars": 19,
                         "converter": "done"})

srv = HTTPServer(("127.0.0.1", 0), H)
print(srv.server_port, flush=True)
srv.serve_forever()
MEOF
    MOCK_COUNTERS="$MOCK_DIR/counters.json"
    MOCK_MODEFILE="$MOCK_DIR/async"
    MOCK_COUNTERS="$MOCK_COUNTERS" MOCK_MODEFILE="$MOCK_MODEFILE" \
        python3 "$MOCK_DIR/server.py" > "$MOCK_DIR/port" 2>/dev/null &    MOCK_PID=$!
    sleep 0.6
    MOCK_PORT=$(cat "$MOCK_DIR/port" 2>/dev/null)
    if [ -n "$MOCK_PORT" ]; then
        export PDF2MD_CACHE="$MOCK_DIR/cache" PDF2MD_BEARER=test-token
        export PDF2MD_URL="http://127.0.0.1:$MOCK_PORT/pdf/to_md"
        export UV_PROJECT_ENVIRONMENT="$HOME/.cache/skale-skills/pdf2mark"
        RUN() { uv run -q --project "$SKILL" "$PY" "$@"; }
        printf '%%PDF-1.4\n%%%%mock-fixture\n' > "$MOCK_DIR/fix.pdf"
        POSTS() { python3 -c "import json;print(json.load(open('$MOCK_COUNTERS'))['posts'])" 2>/dev/null || echo 0; }
        # 1) fresh sync convert: one POST, markdown lands in the output
        OUT1=$(RUN "$MOCK_DIR/fix.pdf" --stdout 2>/dev/null)
        [ "$OUT1" = "# fresh convert — mock result" ] && ok || bad "mock convert output wrong: $OUT1"
        [ "$(POSTS)" -eq 1 ] && ok || bad "expected 1 POST, got $(POSTS)"

        # 2) cache hit: no new POST, identical output, sub-second
        T0=$SECONDS
        OUT2=$(RUN "$MOCK_DIR/fix.pdf" --stdout 2>/dev/null)
        [ "$OUT2" = "$OUT1" ] && [ "$(POSTS)" -eq 1 ] && ok \
            || bad "cache hit did not serve identical output without a POST (posts=$(POSTS))"

        # 3) --force bypasses the cache: new POST
        OUT3=$(RUN "$MOCK_DIR/fix.pdf" --stdout --force 2>/dev/null)
        [ "$(POSTS)" -eq 2 ] && ok || bad "--force did not re-submit (posts=$(POSTS))"

        # 4) async 202 path writes the job registry, then a re-run ATTACHES
        #    (GET on the job, zero new POSTs) once the result cache is gone
        touch "$MOCK_DIR/async"
        rm -f "$MOCK_DIR/cache/"*-pdfplumber.md "$MOCK_DIR/cache/"*-pdfplumber.json
        OUT4=$(RUN "$MOCK_DIR/fix.pdf" --stdout 2>/dev/null)
        [ "$OUT4" = "# converted via job — mock result" ] && ok || bad "async 202 path output wrong: $OUT4"
        [ -f "$MOCK_DIR/cache/jobs.json" ] && grep -q j1 "$MOCK_DIR/cache/jobs.json" \
            && ok || bad "jobs.json missing or lacks job id"
        rm -f "$MOCK_DIR/cache/"*-pdfplumber.md "$MOCK_DIR/cache/"*-pdfplumber.json
        P_BEFORE=$(POSTS)
        OUT5=$(RUN "$MOCK_DIR/fix.pdf" --stdout 2>/dev/null)
        [ "$OUT5" = "# converted via job — mock result" ] && [ "$(POSTS)" -eq "$P_BEFORE" ] && ok \
            || bad "re-run did not attach to job j1 (posts $(POSTS) != $P_BEFORE)"
    else
        warn "mock server did not start — cache/attach checks skipped"
    fi
    kill $MOCK_PID 2>/dev/null
    unset PDF2MD_CACHE PDF2MD_BEARER PDF2MD_URL UV_PROJECT_ENVIRONMENT
else
    warn "python3/uv missing — cache/attach checks skipped"
fi

echo
echo "PASS=$PASS FAIL=$FAIL WARN=$WARN"
[ "$FAIL" -eq 0 ]
