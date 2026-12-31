#!/usr/bin/env bash
# chrome-autoallow test suite — offline and hermetic: no Chrome window is touched.
# [5]/[6] need the real osascript (macOS): the watcher is started against a process
# name that does not exist, so it can only idle out; pid/log live under a private
# TMPDIR. [7b]–[7d] swap the watcher binary for stubs and run on every OS. The real
# click is covered by the live MCP spawn, not here.
set -u

cd "$(dirname "${BASH_SOURCE[0]}")/../../skills/chrome-autoallow" || exit 1

PASS=0
FAIL=0
WARN=0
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
    WARN=$((WARN + 1))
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
    WARN=$((WARN + 1))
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
    WARN=$((WARN + 1))
    echo "  WARN: no osascript — run roundtrip skipped"
fi
echo ""

echo "[7] run: no binary and no npx → honest exit 127..."
# PATH holds bash and nothing else. /usr/bin:/bin was assumed npx-free, but a distro
# nodejs ships /usr/bin/npx: the launcher then really ran chrome-devtools-mcp@latest
# and the suite went red (found 2026-12-15, Ubuntu).
mkdir -p "$TMP/bin"; ln -s "$(command -v bash)" "$TMP/bin/bash"
env -i HOME="$HOME" TMPDIR="$TMP" PATH="$TMP/bin" \
    CHROME_AUTOALLOW_PROCESS="$CHROME_AUTOALLOW_PROCESS" CHROME_DEVTOOLS_MCP_BIN=/nonexistent \
    "$L" run --version >"$TMP/run2.out" 2>"$TMP/run2.err"
rc=$?
if [ $rc -eq 127 ] && grep -q "npx not found" "$TMP/run2.err"; then
    PASS=$((PASS + 1))
else
    FAIL=$((FAIL + 1))
    echo "  FAIL: expected exit 127 + 'npx not found', got rc=$rc stderr=$(head -c 120 "$TMP/run2.err")" >&2
fi
assert "no osascript on PATH: run says the watcher is NOT armed" "grep -q 'watcher NOT armed' \"$TMP/run2.err\""
assert "no watcher was spawned"                                  "[ ! -f \"$TMP/chrome-autoallow.pid\" ]"
echo ""

echo "[7b] arm fails loudly when no watcher can run..."
# CHROME_AUTOALLOW_OSASCRIPT swaps the watcher binary, so these paths run on every OS.
# The real watcher logs its reason (Accessibility, Automation) before it exits. A sh
# stub also sees the "-" as $1 — the log path is $7 here, where osascript hands it out as item 6.
printf '%s\n' '#!/bin/sh' 'cat >/dev/null 2>&1' \
    'echo "2026-01-01T00:00:00 watcher stopped: Accessibility is off (stub)" >> "$7"' 'exit 3' > "$TMP/osascript-dead"
printf '%s\n' '#!/bin/sh' 'cat >/dev/null 2>&1' 'trap "kill \$child 2>/dev/null; exit 0" TERM' \
    'sleep 5 &' 'child=$!' 'wait "$child"' > "$TMP/osascript-alive"
chmod +x "$TMP/osascript-dead" "$TMP/osascript-alive"
"$L" disarm >/dev/null 2>&1
CHROME_AUTOALLOW_OSASCRIPT="$TMP/osascript-dead" "$L" arm >"$TMP/arm2.out" 2>"$TMP/arm2.err"; rc=$?
assert "arm: watcher dying at start → exit 1"        "[ \$rc -eq 1 ]"
assert "arm: says NOT armed"                         "grep -q 'died at start — NOT armed' \"$TMP/arm2.err\""
assert "arm: surfaces the watcher's own log line"    "grep -q 'Accessibility is off (stub)' \"$TMP/arm2.err\""
assert "arm: nothing on stdout"                      "[ ! -s \"$TMP/arm2.out\" ]"
assert "arm: no pidfile written"                     "[ ! -f \"$TMP/chrome-autoallow.pid\" ]"
assert "status: not armed after a failed arm"        "\"$L\" status | grep -q 'not armed'"
env CHROME_AUTOALLOW_OSASCRIPT=/nonexistent/osascript "$L" arm >"$TMP/arm3.out" 2>"$TMP/arm3.err"; rc=$?
assert "arm: no osascript → exit 1"                  "[ \$rc -eq 1 ]"
assert "arm: no osascript says why"                  "grep -q 'cannot arm: .*osascript not found' \"$TMP/arm3.err\""
assert "--selfcheck names the missing osascript"     "CHROME_AUTOALLOW_OSASCRIPT=/nonexistent/osascript \"$L\" --selfcheck | grep -q 'osascript: NONE'"
echo ""

echo "[7c] run still starts the server when the watcher cannot be armed..."
env CHROME_AUTOALLOW_OSASCRIPT="$TMP/osascript-dead" CHROME_DEVTOOLS_MCP_BIN=/bin/echo "$L" run --autoConnect --channel=beta >"$TMP/run3.out" 2>"$TMP/run3.err"
rc=$?
assert "run: server exit code passes through (0)"    "[ \$rc -eq 0 ]"
assert "run: stdout is the server's alone"           "[ \"\$(cat \"$TMP/run3.out\")\" = \"--autoConnect --channel=beta\" ]"
assert "run: says the watcher is NOT armed"          "grep -q 'watcher NOT armed' \"$TMP/run3.err\""
echo ""

echo "[7d] arm → status → disarm with a living (stubbed) watcher..."
CHROME_AUTOALLOW_OSASCRIPT="$TMP/osascript-alive" "$L" arm >"$TMP/arm4.out" 2>"$TMP/arm4.err"; rc=$?
assert "arm: living watcher → exit 0, nothing on stdout" "[ \$rc -eq 0 ] && [ ! -s \"$TMP/arm4.out\" ]"
assert "arm: reports armed"                          "grep -q '^armed (watcher pid' \"$TMP/arm4.err\""
assert "status: armed"                               "\"$L\" status | grep -q '^armed (pid'"
"$L" disarm >"$TMP/disarm2.out" 2>"$TMP/disarm2.err"
assert "disarm: stops the stubbed watcher"           "grep -q '^disarmed' \"$TMP/disarm2.err\""
assert "status: not armed after disarm"              "\"$L\" status | grep -q 'not armed'"
# recycled pid: a foreign process whose name says osascript is not our watcher — and must survive disarm
printf '%s\n' '#!/bin/sh' 'sleep 20' > "$TMP/osascript-foreign"; chmod +x "$TMP/osascript-foreign"
"$TMP/osascript-foreign" & fpid=$!
echo "$fpid" > "$TMP/chrome-autoallow.pid"
assert "status: foreign osascript pid is not armed"  "\"$L\" status | grep -q 'not armed'"
echo "$fpid" > "$TMP/chrome-autoallow.pid"
"$L" disarm >/dev/null 2>&1
assert "disarm: leaves a foreign pid alone"          "kill -0 $fpid"
pkill -P "$fpid" 2>/dev/null; kill "$fpid" 2>/dev/null; wait "$fpid" 2>/dev/null   # loud-ok: cleanup of our own stub
echo ""

echo "[8] install.sh contract..."
assert "refuses non-macOS (guard text)"  "grep -q 'macOS-only' install.sh"
assert "symlinks, never copies"          "grep -q 'ln -sf' install.sh && ! grep -q 'install -m 755' install.sh"
assert "keeps a replaced copy (backup)"  "grep -q 'chrome-autoallow.bak-' install.sh"
echo ""

"$L" disarm >/dev/null 2>&1
rm -rf "$TMP"

echo "==============================="
echo "  PASS: $PASS   FAIL: $FAIL   WARN: $WARN"
echo "==============================="
[ "$FAIL" -eq 0 ] && exit 0 || exit 1
