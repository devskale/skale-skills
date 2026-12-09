#!/usr/bin/env bash
# chrome-autoallow test suite — offline and hermetic: no Chrome window is touched.
# The watcher is started against a process name that does not exist, so it can only
# idle out; its pid/log files live under a private TMPDIR. The real click is covered
# by the live MCP spawn, not here.
set -u

cd "$(dirname "${BASH_SOURCE[0]}")/../../skills/chrome-autoallow" || exit 1

PASS=0
FAIL=0
assert() {
    if eval "$2" >/dev/null 2>&1; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "  FAIL: $1" >&2
    fi
}

# Every launcher command: must appear in --help AND be exercised below (CODING_RULES).
COMMANDS="run arm disarm status"

TMP="$(mktemp -d)"
export TMPDIR="$TMP"                                   # isolate pid/log from any live session
export CHROME_AUTOALLOW_PROCESS="chrome-autoallow-test-no-such-process"
L="$PWD/chrome-autoallow"

echo "=== Testing chrome-autoallow ==="
echo ""

echo "[1] File structure..."
assert "SKILL.md"                     "[ -f SKILL.md ]"
assert "launcher"                     "[ -f chrome-autoallow ]"
assert "install.sh"                   "[ -f install.sh ]"
assert "install.bat"                  "[ -f install.bat ]"
assert ".gitignore"                   "[ -f .gitignore ]"
assert ".gitignore covers .last-update" "grep -q '^\.last-update' .gitignore"
assert "launcher executable bit"      "[ -x chrome-autoallow ]"
echo ""

echo "[2] Syntax..."
assert "bash -n launcher"             "bash -n chrome-autoallow"
assert "bash -n install.sh"           "bash -n install.sh"
if command -v shellcheck >/dev/null 2>&1; then
    assert "shellcheck -S error"      "shellcheck -S error chrome-autoallow install.sh"
else
    echo "  WARN: shellcheck not installed — skipped"
fi
echo ""

echo "[3] SKILL.md..."
assert "name matches directory"       "[ \"\$(grep -m1 '^name:' SKILL.md | sed 's/^name:[[:space:]]*//')\" = chrome-autoallow ]"
assert "description present"          "grep -q '^description:' SKILL.md"
assert "Use-when clause"              "grep -qE 'Use when|Use it when' SKILL.md"
assert "macOS-only noted"             "grep -qi 'macOS only' SKILL.md"
lines=$(wc -l < SKILL.md | tr -d ' ')
if [ "$lines" -le 100 ]; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "  FAIL: SKILL.md is $lines lines (max 100)" >&2
fi
echo ""

echo "[4] Launcher meta..."
assert "--version"                    "\"$L\" --version | grep -q '^chrome-autoallow [0-9]'"
v_launcher=$("$L" --version | awk '{print $2}')
v_skill=$(grep -m1 'version:' SKILL.md | grep -oE '[0-9][0-9.]*')
assert "version matches SKILL.md ($v_launcher vs $v_skill)" "[ -n '$v_launcher' ] && [ '$v_launcher' = '$v_skill' ]"
assert "--selfcheck exits 0"          "\"$L\" --selfcheck 2>\"$TMP/sc.err\" && [ ! -s \"$TMP/sc.err\" ]"
assert "--selfcheck names itself"     "\"$L\" --selfcheck | grep -q 'chrome-autoallow v'"
assert "--selfcheck reports watcher"   "\"$L\" --selfcheck | grep -q 'watcher:  not armed'"
assert "--help exits 0"               "\"$L\" --help"
for c in $COMMANDS; do
    assert "--help lists '$c'"        "\"$L\" --help | grep -q -- '$c'"
done
assert "unknown command → exit 1, usage on stderr" \
    "! \"$L\" nope 2>\"$TMP/usage.txt\" && grep -q usage \"$TMP/usage.txt\""
echo ""

echo "[5] status / arm / disarm (real watcher, no-op process name)..."
if [ -x /usr/bin/osascript ]; then
    assert "status: not armed at start"   "\"$L\" status | grep -q 'not armed'"
    "$L" arm >"$TMP/arm.out" 2>"$TMP/arm.err"
    rc=$?
    if [ $rc -eq 0 ] && [ ! -s "$TMP/arm.out" ] && grep -q "armed" "$TMP/arm.err"; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "  FAIL: arm → rc=$rc stdout=$(wc -c <"$TMP/arm.out" | tr -d ' ')b stderr=$(head -c 80 "$TMP/arm.err")" >&2
    fi
    assert "status: armed"                 "\"$L\" status | grep -q '^armed (pid'"
    "$L" disarm >"$TMP/disarm.out" 2>&1
    assert "disarm → watcher gone"         "\"$L\" status | grep -q 'not armed'"
else
    echo "  WARN: no osascript — watcher roundtrip skipped"
fi
echo ""

echo "[6] run: arg passthrough, clean stdout, disarm on exit (fake server binary)..."
if [ -x /usr/bin/osascript ]; then
    env CHROME_DEVTOOLS_MCP_BIN=/bin/echo "$L" run --autoConnect --channel=beta >"$TMP/run.out" 2>"$TMP/run.err"
    rc=$?
    if [ $rc -eq 0 ] && [ "$(cat "$TMP/run.out")" = "--autoConnect --channel=beta" ] && grep -q "armed" "$TMP/run.err"; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "  FAIL: run → rc=$rc stdout=$(head -c 120 "$TMP/run.out") stderr=$(head -c 120 "$TMP/run.err")" >&2
    fi
    assert "run: watcher disarmed on exit" "\"$L\" status | grep -q 'not armed'"
else
    echo "  WARN: no osascript — run roundtrip skipped"
fi
echo ""

echo "[7] run: no binary and no npx → honest exit 127..."
env -i HOME="$HOME" TMPDIR="$TMP" PATH=/usr/bin:/bin \
    CHROME_AUTOALLOW_PROCESS="$CHROME_AUTOALLOW_PROCESS" CHROME_DEVTOOLS_MCP_BIN=/nonexistent \
    "$L" run --version >"$TMP/run2.out" 2>"$TMP/run2.err"
rc=$?
if [ $rc -eq 127 ] && grep -q "npx not found" "$TMP/run2.err"; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "  FAIL: expected exit 127 + 'npx not found', got rc=$rc stderr=$(head -c 120 "$TMP/run2.err")" >&2
fi
echo ""

echo "[8] install.sh contract..."
assert "refuses non-macOS (guard text)"  "grep -q 'macOS-only' install.sh"
assert "symlinks, never copies"          "grep -q 'ln -sf' install.sh && ! grep -q 'install -m 755' install.sh"
assert "keeps a replaced copy (backup)"  "grep -q 'chrome-autoallow.bak-' install.sh"
echo ""

"$L" disarm >/dev/null 2>&1
rm -rf "$TMP"

echo "==============================="
echo "  PASS: $PASS   FAIL: $FAIL"
echo "==============================="
[ "$FAIL" -eq 0 ] && exit 0 || exit 1
