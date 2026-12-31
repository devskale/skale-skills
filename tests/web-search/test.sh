#!/usr/bin/env bash
# tests/web-search/test.sh — web-search suite: the launcher and code of THIS checkout (the
# installed command may be another copy). Search logic is tested offline in test_unit.py;
# SKILL.md form is covered by tests/skill-metadata.
set -uo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")/../../skills/web-search"

export SKALE_NO_AUTO_UPDATE=1   # a test run never pulls into this checkout
WS="$PWD/search"
T="$(mktemp -d)"; trap 'rm -rf "$T"' EXIT
PASS=0; FAIL=0; WARN=0
ok()     { PASS=$((PASS + 1)); }
bad()    { FAIL=$((FAIL + 1)); echo "  FAIL: $1"; }
warn()   { WARN=$((WARN + 1)); echo "  WARN: $1"; }
assert() { if eval "$2"; then ok; else bad "$1"; fi; }

echo "[1] search logic (offline)"
UNIT="$(UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-$HOME/.cache/skale-skills/web-search}" \
    uv run --quiet python ../../tests/web-search/test_unit.py 2>&1)"; rc=$?
echo "  ${UNIT##*$'\n'}"
if [ $rc -eq 0 ]; then ok; else bad "unit tests"; echo "$UNIT"; fi

echo "[2] launcher"
OUT="$(bash "$WS" --selfcheck 2>&1)"
V="$(grep -m1 '^version' pyproject.toml | grep -o '[0-9][0-9.]*')"
assert "selfcheck, pyproject and SKILL.md agree on $V" "grep -qF 'web-search v$V' <<<\"\$OUT\" && grep -qF 'version: \"$V\"' SKILL.md"
bash "$WS" >"$T/out" 2>&1; rc=$?
assert "no query: usage, exit 2" "[ $rc -eq 2 ] && grep -q 'required: query' '$T/out'"
mkdir "$T/cwd"
( cd "$T/cwd" && bash "$WS" --help >"$T/out" 2>&1 ); rc=$?
assert "runs from any directory, leaves nothing there" "[ $rc -eq 0 ] && grep -q -- --searxng '$T/out' && [ -z \"\$(ls -A '$T/cwd')\" ]"
# A copied launcher (Windows git-bash) finds the skill in the agent dirs, standard dir first.
for d in .agents/skills .pi/agent/skills; do mkdir -p "$T/home/$d"; cp -R "$PWD" "$T/home/$d/web-search"; done
cp search "$T/web-search"
OUT="$(HOME="$T/home" bash "$T/web-search" --selfcheck 2>&1)"
assert "launcher copy finds the skill, standard dir first" "grep -q 'dir:  .*/home/.agents/skills/web-search' <<<\"\$OUT\""

echo "[3] --update (throwaway clone, local origin)"
git init -q --bare "$T/origin.git"
git -C ../.. push -q --no-verify "$T/origin.git" HEAD:refs/heads/main
git clone -q -b main "$T/origin.git" "$T/clone"
C="$T/clone/skills/web-search"; cp search "$C/"
export UV_PROJECT_ENVIRONMENT="$T/venv"
OUT="$(bash "$C/search" --update 2>&1)"; rc=$?
assert "update works and is stamped" "[ $rc -eq 0 ] && grep -q Updated <<<\"\$OUT\" && [ -f '$C/.last-update' ]"
rm "$C/.last-update"; git -C "$T/clone" remote set-url origin "$T/gone.git"
OUT="$(bash "$C/search" --update 2>&1)"; rc=$?
assert "failed update: loud, exit 1, no stamp" "[ $rc -ne 0 ] && grep -q 'git pull failed' <<<\"\$OUT\" && [ ! -f '$C/.last-update' ]"
unset UV_PROJECT_ENVIRONMENT

echo "[4] live (network: a miss is a WARN)"
bash "$WS" "python tutorial" --searxng --max 2 --json >"$T/sx" 2>"$T/sx.err" &
bash "$WS" "technology" --categories news --max 2 -v >"$T/news" 2>"$T/news.err" &
wait
if python3 -c 'import json,sys; sys.exit(not json.load(open(sys.argv[1]))["results"])' "$T/sx" 2>/dev/null; then ok
else warn "SearXNG: $(tail -1 "$T/sx.err")"; fi
if grep -q '^# Results for' "$T/news" && grep -q '^# Backend: ' "$T/news.err"; then ok
else warn "news: $(tail -1 "$T/news.err")"; fi

echo
echo "PASS=$PASS FAIL=$FAIL WARN=$WARN"
[ "$FAIL" -eq 0 ]
