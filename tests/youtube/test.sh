#!/usr/bin/env bash
# tests/youtube/test.sh — youtube suite: the launcher and code of THIS checkout (the installed
# command may be another copy). Behaviour is tested offline in test_unit.py; SKILL.md form is
# covered by tests/skill-metadata, the shared launcher's --update by tests/web-search.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../../skills/youtube"

export SKALE_NO_AUTO_UPDATE=1   # a test run never pulls into this checkout
YT="$PWD/youtube"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
PASS=0; FAIL=0; WARN=0
ok()     { PASS=$((PASS + 1)); }
bad()    { FAIL=$((FAIL + 1)); echo "  FAIL: $1"; }
warn()   { WARN=$((WARN + 1)); echo "  WARN: $1"; }
assert() { if eval "$2"; then ok; else bad "$1"; fi; }

echo "[1] behaviour (offline)"
UNIT="$(python3 ../../tests/youtube/test_unit.py 2>&1)"; rc=$?
echo "  $(grep '^Ran ' <<<"$UNIT")"
if [ $rc -eq 0 ]; then ok; else bad "unit tests"; echo "$UNIT"; fi

echo "[2] launcher"
OUT="$(bash "$YT" --selfcheck 2>&1)"
V="$(grep -m1 '^version' pyproject.toml | grep -o '[0-9][0-9.]*')"
assert "selfcheck, pyproject and SKILL.md agree on $V" "grep -qF 'youtube v$V' <<<\"\$OUT\" && grep -qF 'version: \"$V\"' SKILL.md"
bash "$YT" >"$T/out" 2>&1; rc=$?
assert "no query: usage, exit 2" "[ $rc -eq 2 ] && grep -q 'query is required' '$T/out'"
mkdir "$T/cwd"
( cd "$T/cwd" && bash "$YT" --help >"$T/out" 2>&1 ); rc=$?
assert "runs from any directory, leaves nothing there" "[ $rc -eq 0 ] && grep -q -- --anonymous '$T/out' && [ -z \"\$(ls -A '$T/cwd')\" ]"

echo "[3] live (network: a miss is a WARN)"
for backend in invidious ytdlp; do
    ( mkdir "$T/$backend" && cd "$T/$backend" && bash "$YT" "linux kernel" --num 2 --pool 8 --fresh all \
        --any-length --backend $backend --save live >out 2>err ) &
done
wait
for backend in invidious ytdlp; do
    if grep -q 'youtube.com/watch?v=' "$T/$backend/lists/live.md" 2>/dev/null; then ok   # loud-ok: reported as WARN
    else warn "$backend found nothing:"; sed 's/^/      /' "$T/$backend/err"; fi
done

echo
echo "PASS=$PASS FAIL=$FAIL WARN=$WARN"
[ "$FAIL" -eq 0 ]
