#!/usr/bin/env bash
# tests/video-transcript-downloader/test.sh — vtd suite: the launcher and code of THIS checkout.
# Behaviour is tested offline in test_unit.py; SKILL.md form is covered by tests/skill-metadata,
# the shared launcher's --update by tests/web-search.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../../skills/video-transcript-downloader"

export SKALE_NO_AUTO_UPDATE=1   # a test run never pulls into this checkout
VTD="$PWD/vtd"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
PASS=0; FAIL=0; WARN=0
ok()     { PASS=$((PASS + 1)); }
bad()    { FAIL=$((FAIL + 1)); echo "  FAIL: $1"; }
warn()   { WARN=$((WARN + 1)); echo "  WARN: $1"; }
assert() { if eval "$2"; then ok; else bad "$1"; fi; }

echo "[1] behaviour (offline)"
UNIT="$(python3 ../../tests/video-transcript-downloader/test_unit.py 2>&1)"; rc=$?
echo "  $(grep '^Ran ' <<<"$UNIT")"
if [ $rc -eq 0 ]; then ok; else bad "unit tests"; echo "$UNIT"; fi

echo "[2] launcher"
OUT="$(bash "$VTD" --selfcheck 2>&1)"
V="$(grep -m1 '"version"' package.json | grep -o '[0-9][0-9.]*')"
assert "selfcheck, package.json and SKILL.md agree on $V" "grep -qF 'vtd v$V' <<<\"\$OUT\" && grep -qF 'version: \"$V\"' SKILL.md"
assert "dependencies live outside the repo" "grep -q 'venv: .*skale-skills/video-transcript-downloader' <<<\"\$OUT\""
mkdir -p "$T/cwd/lists"
printf '## Picks\n' >"$T/cwd/lists/empty.md"
( cd "$T/cwd" && bash "$VTD" transcript --list lists/empty.md >"$T/out" 2>&1 )
assert "relative paths start in the caller's directory" "grep -q \"no '## Picks' entries\" '$T/out'"

echo "[3] live (network: a miss is a WARN)"
mkdir "$T/noenv"
( bash "$VTD" transcript --url 'https://www.youtube.com/watch?v=dQw4w9WgXcQ' --no-file >"$T/fast" 2>&1 ) &
( VTD_ENV_DIR="$T/noenv" bash "$VTD" transcript --url 'https://www.youtube.com/watch?v=jNQXAC9IVRw' --no-file >"$T/subs" 2>&1 ) &
wait
if grep -qi 'never gonna give you up' "$T/fast"; then ok; else warn "youtube-transcript-plus: $(tail -1 "$T/fast")"; fi
if grep -qi 'elephants' "$T/subs"; then ok; else warn "yt-dlp subtitles: $(tail -1 "$T/subs")"; fi

echo
echo "PASS=$PASS FAIL=$FAIL WARN=$WARN"
[ "$FAIL" -eq 0 ]
