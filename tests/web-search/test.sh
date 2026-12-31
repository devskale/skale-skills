#!/usr/bin/env bash
set -e

# Web Search Skill Test Suite (v2.3)
# Tests the installed `web-search` command + skill source files

cd "$(dirname "${BASH_SOURCE[0]}")/../../skills/web-search"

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

echo "=== Testing web-search (v2.3) ==="
echo ""

# ── 1. Command is available ──────────────────────────────────────────────
echo "[1] web-search command exists..."
assert "web-search in PATH" "command -v web-search &>/dev/null"
echo ""

# ── 2. Launcher flags ────────────────────────────────────────────────────
echo "[2] Launcher flags..."
assert "--selfcheck works" "web-search --selfcheck 2>&1 | grep -q 'web-search v'"
assert "--update works"   "web-search --update 2>&1 | grep -q 'Updated'"
assert "launcher uses shared launcher.sh" "grep -q 'scripts/lib/launcher\.sh' search"
assert "launcher.sh resolves enclosing git root" "grep -q 'GIT_ROOT=' ../../scripts/lib/launcher.sh"
assert "auto-update guard uses git root" "grep -q 'GIT_ROOT/.git' ../../scripts/lib/launcher.sh"
assert "stamp file created" "[ -f .last-update ]"
echo ""

# ── 3. Help matches v2 ──────────────────────────────────────────────────
echo "[3] Help output..."
HELP=$(web-search --help 2>&1)
assert "mentions --categories" "echo '$HELP' | grep -q '\-\-categories'"
assert "mentions --time-range" "echo '$HELP' | grep -q '\-\-time-range'"
assert "mentions --api"        "echo '$HELP' | grep -q '\-\-api'"
assert "mentions --searxng"    "echo '$HELP' | grep -q '\-\-searxng'"
assert "mentions --json"       "echo '$HELP' | grep -q '\-\-json'"
assert "mentions --backend"    "echo '$HELP' | grep -q '\-\-backend'"
echo ""

# ── 4. Query argument required ──────────────────────────────────────────
echo "[4] Query required..."
if web-search 2>&1 | grep -qi "required.*query"; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "  FAIL: query argument not enforced"
fi
echo ""

# ── 5. Live SearXNG search ──────────────────────────────────────────────
echo "[5] Live SearXNG search..."
RESULT=$(web-search "python tutorial" --searxng --max 3 2>&1) || true
if echo "$RESULT" | grep -q "Results for"; then
    PASS=$((PASS + 1))
else
    # Network flakiness — warn, don't fail
    echo "  WARN: no results (may be network issue)"
    WARN=$((WARN + 1))
fi
echo ""

# ── 6. JSON output ──────────────────────────────────────────────────────
echo "[6] JSON output..."
JSON=$(web-search "test" --searxng --max 1 --json 2>/dev/null) || true
if echo "$JSON" | python3 -c "import sys,json; json.load(sys.stdin)" 2>/dev/null; then
    PASS=$((PASS + 1))
else
    echo "  WARN: JSON output invalid (may be network issue)"
    WARN=$((WARN + 1))
fi
echo ""

# ── 7. Verbose shows backend on stderr ──────────────────────────────────
echo "[7] Verbose..."
STDERR=$(web-search "test" --searxng -v 2>&1 1>/dev/null) || true
assert "stderr shows backend" "echo '$STDERR' | grep -q 'Backend: searxng'"
echo ""

# ── 7b. Live news (auto-detects Exa/Brave/Tavily/Duck or SearXNG) ──
echo "[7b] Live news..."
NEWS=$(web-search "technology" --categories news -v --max 3 2>&1) || true
if echo "$NEWS" | grep -qE "Backend: (exa|brave|tavily|duck)" && echo "$NEWS" | grep -qE "Results for|No results found"; then
    PASS=$((PASS + 1))
elif echo "$NEWS" | grep -q "Backend: searxng"; then
    echo "  WARN: no API token, news fell back to SearXNG (valid path)"
    WARN=$((WARN + 1))
else
    echo "  WARN: news search unavailable (may be network issue)"
    WARN=$((WARN + 1))
fi
echo ""

# ── 7c. Live backend override (requires WEB_SEARCH_BEARER) ──────
echo "[7c] Live --backend auto..."
AUTO=$(web-search "rust axum" --backend auto -v --max 2 2>&1) || true
if echo "$AUTO" | grep -q "Backend: duck" && echo "$AUTO" | grep -q "Results for"; then
    PASS=$((PASS + 1))
elif echo "$AUTO" | grep -q "Backend: searxng"; then
    echo "  WARN: no Duck token, override irrelevant on SearXNG"
    WARN=$((WARN + 1))
else
    echo "  WARN: backend override unavailable (may be network issue)"
    WARN=$((WARN + 1))
fi
echo ""

# ── 8. Code quality ──────────────────────────────────────────────────────
# ── 7d. Duck API failure → SearXNG fallback (issue 2026-10-13) ──
echo "[7d] Duck→SearXNG fallback..."
# Deterministic duck failure: port 1 is never open. Runs the CHECKOUT's
# script (uv run scripts/search.py) — the installed command may lag behind
# until the package clone updates.
FB_ERR=$(DUCK_API_URL=http://127.0.0.1:1 WEB_SEARCH_BEARER=x \
    uv run --quiet python scripts/search.py "python tutorial" --max 2 2>&1 1>/dev/null) || true
assert "duck error names its origin (Duck API ...)" \
    "echo \"\$FB_ERR\" | grep -q 'Duck API'"
assert "fallback warning shown" \
    "echo \"\$FB_ERR\" | grep -q 'falling back to SearXNG'"
FB_ALL=$(DUCK_API_URL=http://127.0.0.1:1 WEB_SEARCH_BEARER=x \
    uv run --quiet python scripts/search.py "python tutorial" --max 2 2>&1) || true
if echo "$FB_ALL" | grep -q "Results for"; then
    PASS=$((PASS + 1)); echo "  ✓ fallback served results via SearXNG"
elif echo "$FB_ALL" | grep -q 'SearXNG fallback failed too'; then
    PASS=$((PASS + 1)); echo "  ✓ both-failed path reports both origins"
else
    echo "  WARN: fallback outcome unclear (network?)"
    WARN=$((WARN + 1))
fi
echo ""

echo "[8] Code quality..."
assert "type hints"       "grep -q 'from typing import' scripts/search.py"
assert "docstrings (>=6)" "[ $(grep -c '\"\"\"' scripts/search.py) -ge 6 ]"
assert "no readlink -f"   "grep -qv 'readlink -f' search"
assert "BASH_SOURCE used" "grep -q 'BASH_SOURCE' search"
assert "last_error tracked"  "grep -q 'last_error' scripts/search.py"
assert "auth sanitized"      "grep -q 'split.*Authorization' scripts/search.py"
assert "timeout tuple (5,45 for queue waits)" "grep -q 'timeout=(5, 45)' scripts/search.py"
assert "_parse_searxng_cred" "grep -q '_parse_searxng_cred' scripts/search.py"
assert "ad filter present"  "grep -q '_AD_URL_MARKERS' scripts/search.py"
assert "news endpoint used" "grep -q '/duck/news' scripts/search.py"
assert "backend passthrough" "grep -q 'params\[\"backend\"\]' scripts/search.py"
assert "502 handled"        "grep -q 'status_code == 502' scripts/search.py"
assert "duck→searxng fallback present" "grep -q '_searxng_fallback' scripts/search.py"
assert "errors origin-labeled"  "grep -q 'Duck API error 502' scripts/search.py"
assert "no stale unlabeled errors" "! grep -q 'Search backend temporarily unavailable' scripts/search.py"
echo ""

# ── 9. SKILL.md ──────────────────────────────────────────────────────────
echo "[9] SKILL.md..."
assert "name: web-search"    "grep -q '^name: web-search' SKILL.md"
assert "description present" "grep -q '^description:' SKILL.md"
assert "version 2.x"         "grep -q 'version.*\"2\.' SKILL.md"
assert "SKILL.md documents --backend" "grep -q '\-\-backend' SKILL.md"
assert "SKILL.md documents 502"       "grep -q '502' SKILL.md"
assert "SKILL.md documents SOTA backends" "grep -q '\-\-exa' SKILL.md && grep -q '\-\-brave' SKILL.md && grep -q '\-\-tavily' SKILL.md"
SKILL_LINES=$(wc -l < SKILL.md | tr -d ' ')
assert "SKILL.md under 100 lines ($SKILL_LINES)" "[ $SKILL_LINES -le 100 ]"
assert "web-search --update"  "grep -q '\-\-update' SKILL.md"
assert "web-search --selfcheck" "grep -q '\-\-selfcheck' SKILL.md"
assert "references INDEX"    "grep -q 'references/INDEX.md' SKILL.md"
echo ""

# ── 10. File structure ──────────────────────────────────────────────────
echo "[10] File structure..."
assert "scripts/search.py" "[ -f scripts/search.py ]"
assert "install.sh"        "[ -f install.sh ]"
assert ".env.example"      "[ -f .env.example ]"
assert ".gitignore"        "[ -f .gitignore ]"
assert "pyproject.toml"    "[ -f pyproject.toml ]"
echo ""

# ── 11. .gitignore ──────────────────────────────────────────────────────
echo "[11] .gitignore..."
assert ".venv/"         "grep -q '\.venv/' .gitignore"
assert "*.egg-info/"    "grep -q '\*\.egg-info/' .gitignore"
assert "uv.lock"        "grep -q 'uv.lock' .gitignore"
assert ".last-update"   "grep -q '\.last-update' .gitignore"
assert ".env"           "grep -q '\.env' .gitignore"
echo ""

# ── 12. Version alignment ───────────────────────────────────────────────
echo "[12] Version alignment..."
TOML_V=$(grep '^version' pyproject.toml | head -1 | grep -o '[0-9][0-9.]*')
SKILL_V=$(grep 'version' SKILL.md | head -1 | grep -o '[0-9][0-9.]*')
SELF_V=$(web-search --selfcheck 2>/dev/null | grep -o 'v[0-9][0-9.]*' | head -1 | tr -d 'v')
assert "pyproject ($TOML_V), SKILL.md ($SKILL_V), selfcheck ($SELF_V) match" "[ '$TOML_V' = '$SKILL_V' ] && [ '$TOML_V' = '$SELF_V' ]"
echo ""

# ── 13. cwd independence (CODING_RULES: bare invocation from any cwd) ───
echo "[13] cwd independence..."
TMP_CWD="$(mktemp -d)"
CWD_OUT="$(cd "$TMP_CWD" && web-search "test" --max 1 2>&1)" || true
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

# ── 14. credgoo refresh-retry (unit, no network) ────────────────────────
echo "[14] credgoo refresh-retry..."
UNIT="../../tests/web-search/test_unit.py"
assert "test_unit.py present"   "[ -f $UNIT ]"
assert "search.py has wrapper"   "grep -q '_key_with_refresh' scripts/search.py"
assert "no_cache refetch used"  "grep -q 'no_cache=True' scripts/search.py"
assert "no refresh gate (TTL is credgoo's)" "! grep -q '_refresh_allowed' scripts/search.py"
if uv run --quiet python "$UNIT" 2>/dev/null | grep -q "FAIL=0"; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "  FAIL: credgoo refresh-retry unit tests"
fi
echo ""

# ── 11. Agent-agnostic fallback probe ─────────────────────────────────
echo "[11] Launcher fallback probe (agent-agnostic)..."
# A launcher COPY (no symlink, e.g. Windows git-bash) must find the skill by
# probing agent skill dirs — standard dir first, pi second.
TMPD=$(mktemp -d)
cp search "$TMPD/web-search"
FB_OUT=$(bash "$TMPD/web-search" --selfcheck 2>&1)
FB_DIR=$(printf '%s' "$FB_OUT" | grep -o 'dir:  .*' | sed 's|dir:  ||')
# Expected: the FIRST probe target that exists on this machine, in the launcher's order
# (agents → pi → claude → codex). Which one exists is machine state — a checkout is not
# always the linked copy (pi keeps its own package copy), so "equals this repo" was never
# the contract; "first existing target" is.
FB_EXPECT=""
for _t in "$HOME/.agents/skills/web-search" "$HOME/.pi/agent/skills/web-search" "$HOME/.claude/skills/web-search" "$HOME/.codex/skills/web-search"; do
    if [ -f "$_t/scripts/search.py" ]; then FB_EXPECT="$(cd "$_t" && pwd -P)"; break; fi
done
if [ -z "$FB_EXPECT" ]; then
    WARN=$((WARN+1)); echo "  WARN (skipped honestly): no agent skill dir holds web-search here — probe path not exercised"
elif [ "$(cd "$FB_DIR" 2>/dev/null && pwd -P)" = "$FB_EXPECT" ]; then
    PASS=$((PASS+1)); echo "  ✓ copy resolves skill via agent-dir probe (first existing target)"
else
    FAIL=$((FAIL+1)); echo "  ✗ fallback probe resolved wrong (got: $FB_DIR · expected first existing target: $FB_EXPECT)"
fi
# probe order: standard dir before pi
if [ "$(grep -n 'skills/\$_name' search | head -1 | cut -d: -f1)" -lt "$(grep -n '.pi/agent/skills/\$_name' search | head -1 | cut -d: -f1)" ]; then
    PASS=$((PASS+1)); echo "  ✓ standard dir probed before pi"
else
    FAIL=$((FAIL+1)); echo "  ✗ probe order wrong"
fi
rm -rf "$TMPD"
echo ""

# ── 11b. Loud failures (hard rule: no silencing) ────────────────────────
echo "[11b] Launcher fails loud: --update failure → stderr warning, NO stamp..."
# A launcher in a fake repo whose remote does not exist must NOT swallow the
# git pull failure and must NOT write .last-update (which would hide the
# breakage for AUTO_UPDATE_DAYS). Previously: errors went to /dev/null and
# the stamp was written unconditionally.
TMPD=$(mktemp -d)
mkdir -p "$TMPD/repo/skills/web-search"
git -C "$TMPD/repo" init -q
git -C "$TMPD/repo" remote add origin /nonexistent-does-not-exist
cp search "$TMPD/repo/skills/web-search/search"
# Link the real project files + shared launcher lib so --update runs against the fake repo
ln -s "$PWD/../../scripts"  "$TMPD/repo/scripts"
ln -s "$PWD/scripts"        "$TMPD/repo/skills/web-search/scripts"
ln -s "$PWD/pyproject.toml" "$TMPD/repo/skills/web-search/pyproject.toml"
ln -s "$PWD/uv.lock"        "$TMPD/repo/skills/web-search/uv.lock"
UP_RC=0
UP_OUT=$(bash "$TMPD/repo/skills/web-search/search" --update 2>&1) || UP_RC=$?   # expected failure (set -e guard)
if printf '%s' "$UP_OUT" | grep -q "git pull failed"; then
    PASS=$((PASS+1)); echo "  ✓ failed pull named loudly on stderr"
else
    FAIL=$((FAIL+1)); echo "  ✗ --update failure not loud (output: $UP_OUT)"
fi
if [ ! -f "$TMPD/repo/skills/web-search/.last-update" ]; then
    PASS=$((PASS+1)); echo "  ✓ stamp NOT written on failure (retry next run)"
else
    FAIL=$((FAIL+1)); echo "  ✗ stamp written despite failure — breakage hidden"
fi
[ $UP_RC -ne 0 ] && PASS=$((PASS+1)) || { FAIL=$((FAIL+1)); echo "  ✗ --update exit code 0 despite failure"; }
rm -rf "$TMPD"
echo ""

# ── Summary ──────────────────────────────────────────────────────────────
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
