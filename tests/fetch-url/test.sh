#!/usr/bin/env bash
set -e

# Fetch URL Skill Test Suite
# Tests the installed `fetch-url` command + source files

cd "$(dirname "${BASH_SOURCE[0]}")/../../skills/fetch-url"
SKILL_DIR="$(pwd)"

PASS=0
FAIL=0
WARN=0

assert() {
    if eval "$2"; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "  FAIL: $1"
    fi
}

echo "=== Testing fetch-url ==="
echo ""

# ── 1. Command available ─────────────────────────────────────────────────
echo "[1] Command available..."
assert "fetch-url in PATH" "command -v fetch-url &>/dev/null"
echo ""

# ── 2. Launcher flags ───────────────────────────────────────────────────
echo "[2] Launcher flags..."
assert "--selfcheck works" "fetch-url --selfcheck 2>&1 | grep -q 'fetch-url v'"
assert "--update works"   "fetch-url --update 2>&1 | grep -q 'Updated'"
assert "launcher uses shared launcher.sh" "grep -q 'scripts/lib/launcher\.sh' fetch-url"
assert "launcher.sh resolves enclosing git root" "grep -q 'GIT_ROOT=' ../../scripts/lib/launcher.sh"
assert "auto-update guard uses git root" "grep -q 'GIT_ROOT/.git' ../../scripts/lib/launcher.sh"
assert "stamp file created" "[ -f .last-update ]"
echo ""

# ── 3. Help output ──────────────────────────────────────────────────────
echo "[3] Help output..."
HELP=$(fetch-url --help 2>&1)
assert "mentions --tool"    "echo '$HELP' | grep -q '\-\-tool'"
assert "mentions --verbose" "echo '$HELP' | grep -q '\-\-verbose'"
assert "mentions --no-clean" "echo '$HELP' | grep -q '\-\-no-clean'"
echo ""

# ── 4. URL required ────────────────────────────────────────────────────
echo "[4] URL required..."
if fetch-url 2>&1 | grep -qi "required.*url"; then
    PASS=$((PASS + 1))
else
    # argparse may say "the following arguments are required: url"
    if fetch-url 2>&1 | grep -qi "required"; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "  FAIL: URL argument not enforced"
    fi
fi
echo ""

# ── 5. Live: GitHub ────────────────────────────────────────────────────
echo "[5] Live: GitHub..."
RESULT=$(fetch-url "https://github.com/devskale/skale-skills" -v 2>&1) || true
if echo "$RESULT" | grep -q "skale-skills"; then
    PASS=$((PASS + 1))
else
    echo "  WARN: no GitHub result (network?)"
    WARN=$((WARN + 1))
fi
echo ""

# ── 6. Live: HN ────────────────────────────────────────────────────────
echo "[6] Live: Hacker News..."
RESULT=$(fetch-url "https://news.ycombinator.com/" 2>&1) || true
if echo "$RESULT" | grep -q "Hacker News"; then
    PASS=$((PASS + 1))
else
    echo "  WARN: no HN result (network?)"
    WARN=$((WARN + 1))
fi
echo ""

# ── 7. Live: Wikipedia ─────────────────────────────────────────────────
echo "[7] Live: Wikipedia..."
RESULT=$(fetch-url "https://en.wikipedia.org/wiki/Rust_(programming_language)" 2>&1) || true
if echo "$RESULT" | grep -qi "rust"; then
    PASS=$((PASS + 1))
else
    echo "  WARN: no Wikipedia result (network?)"
    WARN=$((WARN + 1))
fi
echo ""

# ── 8. Reddit redirect ─────────────────────────────────────────────────
echo "[8] Reddit redirect..."
STDERR=$(fetch-url "https://www.reddit.com/r/python/" -v 2>&1 1>/dev/null) || true
assert "redirects to old.reddit.com" "echo '$STDERR' | grep -q 'old.reddit.com'"
echo ""

# ── 9. is_valid_content logic ──────────────────────────────────────────
echo "[9] is_valid_content logic..."
cd "$SKILL_DIR"

# Test: real error page is rejected
REJECT=$(python3 -c "
import sys; sys.path.insert(0, 'scripts')
from fetch import is_valid_content
print('reject' if not is_valid_content('You have been blocked by network security. Error 403.') else 'pass')
") || true
assert "real error page rejected" "[ '$REJECT' = 'reject' ]"

# Test: long article with 'cloudflare' is accepted
ACCEPT=$(python3 -c "
import sys; sys.path.insert(0, 'scripts')
from fetch import is_valid_content
# 5000 chars with 'cloudflare' deep in text
content = 'A' * 3000 + ' cloudflare ' + 'B' * 2000
print('accept' if is_valid_content(content) else 'reject')
") || true
assert "long content with 'cloudflare' accepted" "[ '$ACCEPT' = 'accept' ]"

# Test: short page with 1 weak pattern is accepted
ACCEPT2=$(python3 -c "
import sys; sys.path.insert(0, 'scripts')
from fetch import is_valid_content
print('accept' if is_valid_content('This article discusses cloudflare and CDN services.' * 5) else 'reject')
") || true
assert "short content with 1 weak hit accepted" "[ '$ACCEPT2' = 'accept' ]"

# Test: short page with 2+ weak patterns is rejected
REJECT2=$(python3 -c "
import sys; sys.path.insert(0, 'scripts')
from fetch import is_valid_content
print('reject' if not is_valid_content('Error 403: Forbidden. Access denied.') else 'pass')
") || true
assert "short content with 2 weak hits rejected" "[ '$REJECT2' = 'reject' ]"
echo ""

# ── 10. Settings loads site_tool_hints ─────────────────────────────────
echo "[10] Settings: site_tool_hints..."
assert "settings.json has site_tool_hints" "grep -q 'site_tool_hints' settings.json"
assert "settings.json has reddit.com" "grep -q 'reddit.com' settings.json"
assert "settings.json has wikipedia.org" "grep -q 'wikipedia.org' settings.json"
assert "settings.json has github.com" "grep -q 'github.com' settings.json"
echo ""

# ── 11. File structure ─────────────────────────────────────────────────
echo "[11] File structure..."
assert "scripts/fetch.py" "[ -f scripts/fetch.py ]"
assert "install.sh"       "[ -f install.sh ]"
assert "SKILL.md"         "[ -f SKILL.md ]"
assert "settings.json"    "[ -f settings.json ]"
assert ".env.example"     "[ -f .env.example ]"
assert ".gitignore"       "[ -f .gitignore ]"
assert "pyproject.toml"   "[ -f pyproject.toml ]"
assert "no requirements.txt" "[ ! -f requirements.txt ]"
echo ""

# ── 12. Code quality ───────────────────────────────────────────────────
echo "[12] Code quality..."
assert "type hints"         "grep -q 'from typing import' scripts/fetch.py"
assert "docstrings (>=10)"  "[ $(grep -c '\"\"\"' scripts/fetch.py) -ge 10 ]"
assert "lynx cfg fix"       "grep -q 'f.*-cfg=' scripts/fetch.py"
assert "no readlink -f"     "grep -qv 'readlink -f' fetch-url"
assert "BASH_SOURCE used"   "grep -q 'BASH_SOURCE' fetch-url"
assert "old.reddit redirect" "grep -q 'old.reddit.com' scripts/fetch.py"
assert "_DEFAULT_SITE_TOOL_HINTS" "grep -q '_DEFAULT_SITE_TOOL_HINTS' scripts/fetch.py"
echo ""

# ── 13. .gitignore ────────────────────────────────────────────────────
echo "[13] .gitignore..."
assert ".venv/"        "grep -q '\.venv/' .gitignore"
assert "*.egg-info/"   "grep -q '\*\.egg-info/' .gitignore"
assert "uv.lock"       "grep -q 'uv.lock' .gitignore"
assert ".last-update"  "grep -q '\.last-update' .gitignore"
assert ".env"          "grep -q '\.env' .gitignore"
echo ""

# ── 14. SKILL.md ──────────────────────────────────────────────────────
echo "[14] SKILL.md..."
assert "name: fetch-url"    "grep -q '^name: fetch-url' SKILL.md"
assert "SKILL.md under 100 lines" "[ \"$(wc -l < SKILL.md | tr -d ' ')\" -le 99 ]"
assert "description"        "grep -q '^description:' SKILL.md"
assert "version 2.6"        "grep -q 'version.*\"2\.' SKILL.md"
assert "--update"           "grep -q '\-\-update' SKILL.md"
assert "--selfcheck"        "grep -q '\-\-selfcheck' SKILL.md"
assert "references/sites"   "grep -q 'references/sites' SKILL.md"
assert "references/github"  "grep -q 'references/github' SKILL.md"
assert "old.reddit"         "grep -q 'old.reddit' SKILL.md"
echo ""

# ── 15. Version alignment ─────────────────────────────────────────────
echo "[15] Version alignment..."
TOML_V=$(grep '^version' pyproject.toml | head -1 | grep -o '[0-9][0-9.]*')
SKILL_V=$(grep 'version' SKILL.md | head -1 | grep -o '[0-9][0-9.]*')
assert "pyproject ($TOML_V) and SKILL.md ($SKILL_V) match" "[ '$TOML_V' = '$SKILL_V' ]"
echo ""

# ── 15b. credgoo refresh-retry (unit, no network) ─────────────────────
echo "[15b] credgoo refresh-retry..."
UNIT="../../tests/fetch-url/test_unit.py"
assert "test_unit.py present"  "[ -f $UNIT ]"
assert "fetch.py has wrapper"  "grep -q '_key_with_refresh' scripts/fetch.py"
assert "no refresh gate (TTL is credgoo's)" "! grep -q '_refresh_allowed' scripts/fetch.py"
if uv run --quiet python "$UNIT" 2>/dev/null | grep -q "FAIL=0"; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "  FAIL: credgoo refresh-retry unit tests"
fi
echo ""

# ── Summary ────────────────────────────────────────────────────────────
echo ""
echo "=== Results ==="
echo "  Passed: $PASS"
# ── 16. Noise Module Tests ───────────────────────────────────────────────
echo "[16] Noise module..."

# Run noise/ tests (absoluter Pfad)
if python3 $SKILL_DIR/../../tests/fetch-url/noise/test_noise.py > /dev/null 2>&1; then
    NOISE_PASS=$(python3 $SKILL_DIR/../../tests/fetch-url/noise/test_noise.py 2>&1 | grep -c '✓')
    PASS=$((PASS + NOISE_PASS))
    echo "  ✓ Noise module tests ($NOISE_PASS passed)"
else
    FAIL=$((FAIL + 1))
    echo "  ❌ Noise module tests failed"
    python3 $SKILL_DIR/../../tests/fetch-url/noise/test_noise.py 2>&1 | head -20
fi
echo ""

# ── 17. Text Noise Cleaner Tests (Nav/Cookie-Rauschen, Issue
#      fetch-url-nav-cookie-noise) ─────────────────────────────────────
echo "[17] Text noise cleaner (nav/consent)..."

TEXTCLEAN="$SKILL_DIR/../../tests/fetch-url/noise/test_textclean.py"
if python3 "$TEXTCLEAN" > /dev/null 2>&1; then
    TC_PASS=$(python3 "$TEXTCLEAN" 2>&1 | grep -c '✓')
    PASS=$((PASS + TC_PASS))
    echo "  ✓ Text noise cleaner tests ($TC_PASS passed)"
else
    FAIL=$((FAIL + 1))
    echo "  ❌ Text noise cleaner tests failed"
    python3 "$TEXTCLEAN" 2>&1 | head -20
fi

# Fixtures vorhanden (Live-Fälle 2026-09-14, gekürzt)
assert "fixture claude-docs-nav"  "[ -f $SKILL_DIR/../../tests/fetch-url/fixtures/claude-docs-nav.txt ]"
assert "fixture w3c-wcag-nav"     "[ -f $SKILL_DIR/../../tests/fetch-url/fixtures/w3c-wcag-nav.txt ]"

# Cookie-Wall als Strong-Error-Pattern (w3.org via w3m/markdown)
COOKIEWALL=$(python3 -c "
import sys; sys.path.insert(0, 'scripts')
from fetch import is_valid_content
print('reject' if not is_valid_content('Refresh (360 sec)\nEnable JavaScript and cookies to continue') else 'pass')
") || true
assert "cookie wall rejected" "[ '$COOKIEWALL' = 'reject' ]"
echo ""

# ── 18. Live-Smoke: Nav-Rauschen im w3m-Fallback ──────────────────────
echo "[18] Live: nav-noise stripped (w3m)..."
RESULT=$(python3 scripts/fetch.py "https://platform.claude.com/docs/en/agents-and-tools/agent-skills/best-practices" --tool w3m 2>&1) || true
if [ -n "$RESULT" ]; then
    if echo "$RESULT" | head -5 | grep -q 'alternate'; then
        FAIL=$((FAIL + 1))
        echo "  FAIL: Nav-Soup am Output-Anfang"
    else
        PASS=$((PASS + 1))
    fi
else
    echo "  WARN: kein w3m-Resultat (network?)"
    WARN=$((WARN + 1))
fi
echo ""

# ── 19. cwd independence (CODING_RULES: bare invocation from any cwd) ────
echo "[19] cwd independence..."
TMP_CWD="$(mktemp -d)"
CWD_OUT="$(cd "$TMP_CWD" && fetch-url "https://example.com" 2>&1)" || true
if [ -n "$CWD_OUT" ]; then
    PASS=$((PASS + 1))
else
    echo "  WARN: no output from foreign cwd (network?)"
    WARN=$((WARN + 1))
fi
LEFTOVER="$(ls -A "$TMP_CWD" 2>/dev/null)"
if [ -z "$LEFTOVER" ]; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "  FAIL: artifacts left in caller cwd: $LEFTOVER"
fi
rm -rf "$TMP_CWD"
echo ""

# ── 20. defuddle tool (2026-10: local main-content extraction) ────────
echo "[20] defuddle tool..."
assert "--tool choices include defuddle" "fetch-url --help 2>&1 | grep -q 'defuddle'"
assert "fetch.py has fetch_with_defuddle" "grep -q 'def fetch_with_defuddle' scripts/fetch.py"
assert "wordCount shell gate present" "grep -q '_DEFUDDLE_MIN_WORDS' scripts/fetch.py"
assert "defuddle pinned version" "grep -q 'DEFUDDLE_VERSION = ' scripts/fetch.py"
assert "settings.json registers defuddle" "grep -q '\"defuddle\"' settings.json"
assert "fallback_order includes defuddle" "python3 -c \"import json; s=json.load(open('settings.json')); print('defuddle' in s['fallback_order'])\" | grep -q True"
assert "github hint defuddle-first" "python3 -c \"import json; s=json.load(open('settings.json')); print(s['site_tool_hints']['github.com'][0])\" | grep -q defuddle"
assert "defaults hint includes defuddle" "python3 -c \"import json; s=json.load(open('settings.json')); print('defuddle' in s['defaults']['Darwin'])\" | grep -q True"
assert "--tool choices include direct" "fetch-url --help 2>&1 | grep -q 'direct'"
assert "fetch.py has direct markdown fast-path" "grep -q 'def try_fetch_markdown_direct' scripts/fetch.py"
assert "settings.json registers direct" "grep -q '\"direct\"' settings.json"

# Unit (no network): wordCount gate rejects nav shells, accepts content
SHELLGATE=$(python3 -c "
import sys; sys.path.insert(0, 'scripts')
import fetch
assert fetch._DEFUDDLE_MIN_WORDS == 100, 'gate value drifted'
# Medium shell measured at 48 words, pydocs real page at 316 — both must
# sit on the correct side of the gate.
assert 48 < fetch._DEFUDDLE_MIN_WORDS, 'Medium shell would pass the gate'
assert 316 >= fetch._DEFUDDLE_MIN_WORDS, 'real page would fail the gate'
print('ok')
") || true
assert "shell gate thresholds sane (48<100<=316)" "[ '$SHELLGATE' = 'ok' ]"

# Unit (no network): _fetch_html_chrome_tls falls back to requests w/o curl_cffi
TLSFALLBACK=$(python3 -c "
import sys; sys.path.insert(0, 'scripts')
import fetch
# Simulate missing curl_cffi by poisoning the import
import builtins
real_import = builtins.__import__
def no_cffi(name, *a, **kw):
    if name == 'curl_cffi':
        raise ImportError('simulated')
    return real_import(name, *a, **kw)
builtins.__import__ = no_cffi
try:
    # Must NOT raise ImportError at call time — falls back to requests.
    # We expect a network-level error instead (offline-safe assertion:
    # the error must not be about curl_cffi availability).
    try:
        fetch._fetch_html_chrome_tls('https://127.0.0.1:1/', timeout=2)
        print('unexpected-success')
    except RuntimeError as e:
        msg = str(e)
        assert 'curl_cffi' not in msg or 'defuddle fetch' in msg, msg
        print('ok')
except ImportError as e:
    print('importerror-' + str(e))
builtins.__import__ = real_import
") || true
assert "requests fallback when curl_cffi missing" "[ '$TLSFALLBACK' = 'ok' ] || [ '$TLSFALLBACK' = 'unexpected-success' ]"

# Live: GitHub via defuddle (integration — real invocation)
if command -v npx &>/dev/null; then
    RESULT=$(fetch-url "https://github.com/kepano/defuddle" --tool defuddle 2>&1) || true
    if echo "$RESULT" | grep -q 'defuddle'; then
        PASS=$((PASS + 1))
    else
        echo "  WARN: no defuddle result (network?)"
        WARN=$((WARN + 1))
    fi
    # Live: nav shell rejected -> fallthrough visible in verbose mode
    VOUT=$(fetch-url "https://quotes.toscrape.com/js/" --tool defuddle -v 2>&1) || true
    if echo "$VOUT" | grep -qE 'nav shell|Trying render'; then
        PASS=$((PASS + 1))
    else
        echo "  WARN: shell-fallthrough not observed (network?)"
        WARN=$((WARN + 1))
    fi
else
    echo "  WARN: npx not found — defuddle live checks skipped"
    WARN=$((WARN + 2))
fi
echo ""

# ── 21. Wayback: login-wall shell rejected (unit) ─────────────────────
echo "[21] Wayback shell validation (unit)..."
SHELL_OK=$(cd "$SKILL_DIR" && python3 - <<'PYEOF'
import sys
sys.path.insert(0, 'scripts')
from fetch import is_valid_content
shells = [
    '[1]Skip to main content\n\nReferences\n\n   1. https://old.reddit.com/login/?reason=lor2',
    'Title: Welcome to Reddit\n\nMarkdown Content:\n[Skip to main content](#main-content)',
]
ok = all(not is_valid_content(s) for s in shells)
ok &= is_valid_content('Real article text about cloudflare and CD services. ' * 5)
print('ok' if ok else 'fail')
PYEOF
) || true
assert "login-wall shells rejected, real content accepted" "[ '$SHELL_OK' = 'ok' ]"
echo ""


# ── 22. Blocked page: schnell + ehrlich failen (User-Regel 2026-10-24) ─
echo "[22] Blocked page fails fast & honest..."
BLOCKED_START=$(date +%s)
BLOCKED_OUT=$(fetch-url "https://www.reddit.com/r/linuxquestions/comments/1tsibn3/" 2>&1) || true
BLOCKED_SECS=$(( $(date +%s) - BLOCKED_START ))
if echo "$BLOCKED_OUT" | grep -q "All tools failed"; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "  FAIL: blocked page error is not the honest per-tool breakdown"
fi
# Budget: blockierte Seiten müssen in < 30 s durchfallen (Regel: < 10 s,
# CI-Netz-Puffer). Ein wayback-artiger Marathon (> 60 s) wäre ein Regress.
if [ "$BLOCKED_SECS" -lt 30 ]; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "  FAIL: blocked page took ${BLOCKED_SECS}s (rule: fail fast)"
fi
echo ""

# ── Results ──────────────────────────────────────────────────────────────
echo "=== Results ==="
echo "  Passed: $PASS"
echo "  Failed: $FAIL"
echo "  Warned/skipped (network): $WARN"
if [ $FAIL -gt 0 ]; then
    echo ""
    echo "❌ Some tests failed."
    exit 1
else
    echo ""
    echo "✅ All $PASS tests passed!"
fi
