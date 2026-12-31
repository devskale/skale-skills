#!/usr/bin/env bash
# scripts/check.sh — the one gate. Run before every commit; wired as the pre-commit hook.
#   bash scripts/check.sh          # lint + typecheck + docs integrity
#   bash scripts/check.sh --full   # additionally every per-skill suite (slow; also what pre-push runs)
#
# Design note: per-skill suites stay in their own tests/<name>/test.sh — this script is the
# composition, not a reimplementation. Suites print their own PASS/FAIL counters and exit
# non-zero on failure, so failures propagate.
set -uo pipefail
cd "$(dirname "$0")/.."

FAIL=0
warn() { echo "  WARN (skipped honestly): $1"; }

banner() { printf '\n── %s ──\n' "$1"; }

banner "Biome lint + typecheck"
if bash scripts/lint.sh; then echo "ok"; else FAIL=1; echo "FAIL: lint/typecheck" >&2; fi

banner "Shell scripts (bash -n + shellcheck -S error)"
# Bash launchers/CLIs: a parse error or shellcheck ERROR severity bug must never
# reach a commit (style warnings stay out of the gate on purpose). Skipped
# honestly when shellcheck is not installed.
# NOTE macOS bash 3.2: `case` is a syntax error inside < <( ) — if/glob only.
# Scope: *.sh files + suffix-less files that actually start with a bash shebang
# (git ls-files 'skills/*' would swallow every md/svg/ttf — filter by content).
if command -v shellcheck >/dev/null 2>&1; then
    sc_fail=0
    while IFS= read -r f; do
        [ -f "$f" ] || continue
        head -1 "$f" 2>/dev/null | grep -q '^#!.*bash' || continue
        bash -n "$f" || { echo "  ✗ $f: bash -n failed" >&2; sc_fail=1; continue; }
        shellcheck -S error "$f" || sc_fail=1
    done < <(git ls-files 'skills/' 'scripts/lib/'; git ls-files --others --exclude-standard 'skills/' 'scripts/lib/')
    [ "$sc_fail" -eq 0 ] && echo "ok" || { FAIL=1; echo "FAIL: shell scripts" >&2; }
else
    warn "shellcheck not installed — shell gate skipped"
fi

banner "Bash status-leak pattern ([ … ] && exit)"
# `[ $? -ne 0 ] && exit 1` returns 1 on SUCCESS too — the test's own failure
# status leaks when the condition is false. visualize's validate shipped that
# for a year, masked by a trailing command that reset it (found 2026-10-15).
# Propagation goes through `if` / `|| exit`; a `… && exit … || …` fallback on
# the same line is unambiguous and not flagged.
leak=0
while IFS= read -r f; do
    [ -f "$f" ] || continue
    hits=$(grep -nE '^[[:space:]]*\[.*\] && exit' "$f" 2>/dev/null | grep -v '||' || true)
    if [ -n "$hits" ]; then
        echo "$hits" | sed "s|^|  ✗ $f:|" >&2
        leak=1
    fi
done < <(git ls-files 'skills/*' 'tests/*' 'scripts/*' '.githooks/*'; git ls-files --others --exclude-standard 'skills/*' 'tests/*' 'scripts/*')
[ "$leak" -eq 0 ] && echo "ok" || { FAIL=1; echo "FAIL: status-leak pattern" >&2; }

banner "Python scripts (ruff F,E9 — the vet tier)"
# Static bug checks for the skill Python code: pyflakes (F) + syntax (E9).
# Style rules stay OUT of the gate on purpose (same philosophy as shellcheck
# -S error). Skipped honestly when neither ruff nor uvx is available.
PY_FILES=$(git ls-files 'skills/*/scripts/*.py')
if [ -n "$PY_FILES" ]; then
    if command -v ruff >/dev/null 2>&1; then
        # shellcheck disable=SC2086
        ruff check --select F,E9 $PY_FILES || FAIL=1
    elif command -v uvx >/dev/null 2>&1; then
        # shellcheck disable=SC2086
        uvx ruff check --select F,E9 $PY_FILES || FAIL=1
    else
        warn "neither ruff nor uvx installed — python gate skipped"
    fi
else
    echo "  (no python files)"
fi

banner "JSON files (strict — pi dies on invalid package.json)"
# Vorfall 2026-10-06: trailing comma in package.json nach einem Hand-Edit brach
# jeden pi-Start (JSON.parse im ResourceLoader). Jede ge-trackte .json strikt parsen.
# Ten weeks this loop printed "FAIL: invalid JSON" while the gate ended with
# RESULT: PASS — json_bad was never mapped to FAIL (found 2026-12-15). A FAIL
# message sets FAIL=1 on its own line; tests/loud-failures [5] keeps it so.
# Untracked files count too (like the status-leak check below): a new fixture is
# invisible to `git ls-files` until staged, so the gate was green over a file that
# turned it red the moment it was committed (same day, visualize comments fixture).
json_bad=0
while IFS= read -r jf; do
    err=$(python3 -c "import json,sys; json.load(open(sys.argv[1]))" "$jf" 2>&1) \
        || { echo "  FAIL: invalid JSON: $jf — $(printf '%s\n' "$err" | tail -n 1)" >&2; json_bad=1; FAIL=1; }
done < <(git ls-files '*.json'; git ls-files --others --exclude-standard '*.json')
[ "$json_bad" -eq 0 ] && echo "ok"

banner "Skill metadata (description hygiene)"
if bash tests/skill-metadata/test.sh; then echo "ok"; else FAIL=1; echo "FAIL: skill-metadata" >&2; fi

banner "Test suites (temp hygiene, vacuous ok)"
# Two lints born in the 2026-10-15 visualize retro:
#   fixed /tmp asserts — two concurrent suites (two agent sessions) clobber them
#   vacuous ok         — a bare `ok` counts a pass nothing asserted
# (A central coverage-mirror lived here for an hour and was trimmed to explicit
# per-suite command lists — regex-parsing three launcher dialects was 80% of the
# complexity for 0% of the findings; the lists live in the issues/improve-ux/
# visualize suites.)
if python3 - <<'PYEOF'
import re, sys
from pathlib import Path

bad = []

for p in sorted(Path("tests").glob("*/test.sh")):
    for n, line in enumerate(p.read_text().splitlines(), 1):
        if re.search(r">/tmp/", line) and "mktemp" not in line:
            bad.append(f"{p}:{n}: fixed /tmp write — mktemp it (parallel runs clobber it)")

for p in sorted(Path("tests").glob("*/test.sh")):
    prev = ""
    for n, line in enumerate(p.read_text().splitlines(), 1):
        if re.match(r"^\s*ok(\s+#.*)?$", line):
            pl = prev.rstrip()
            if not (pl.endswith("then") or pl.endswith("else")):
                bad.append(f'{p}:{n}: bare "ok" not guarded by then/else — vacuous pass')
        if line.strip() and not line.lstrip().startswith("#"):
            prev = line

if bad:
    for b in bad:
        print(f"  ✗ {b}")
    sys.exit(1)
print("  clean: no fixed /tmp asserts, no vacuous ok")
PYEOF
then echo "ok"; else FAIL=1; echo "FAIL: suite lint" >&2; fi

banner "Watchlist (watchlist.jsonl)"
if python3 - <<'PY'
import json, sys

REQUIRED = {"status", "type", "name", "source", "why", "added"}
STATUSES = {"watch", "review", "adopted", "rejected"}
TYPES = {"skill", "ext"}

lines = open("watchlist.jsonl", encoding="utf-8").read().splitlines()
errors = []
seen_sources = set()
for i, line in enumerate(l for l in lines if l.strip()):
    try:
        e = json.loads(line)
    except json.JSONDecodeError as err:
        errors.append(f"line {i + 1}: invalid JSON: {err}")
        continue
    missing = REQUIRED - e.keys()
    if missing:
        errors.append(f"line {i + 1} ({e.get('name', '?')}): missing {sorted(missing)}")
    if e.get("status") not in STATUSES:
        errors.append(f"line {i + 1}: status {e.get('status')!r} not in {sorted(STATUSES)}")
    if e.get("type") not in TYPES:
        errors.append(f"line {i + 1}: type {e.get('type')!r} not in {sorted(TYPES)}")
    if e.get("source") in seen_sources:
        errors.append(f"line {i + 1}: duplicate source {e['source']!r}")
    seen_sources.add(e.get("source"))

if errors:
    for e in errors:
        print(f"  ✗ {e}")
    sys.exit(1)
print(f"  {len([l for l in lines if l.strip()])} entries OK (required fields, status/type enums, no duplicate sources)")
PY
then echo "ok"; else FAIL=1; echo "FAIL: watchlist" >&2; fi

banner "Docs integrity (dead links, orphans)"
if bash tests/docs/test.sh; then echo "ok"; else FAIL=1; echo "FAIL: docs" >&2; fi

banner "Rodney skill (pure tier: structure, docs, drift, registry — no browser)"
# ~54 asserts, ~1s, zero Chrome. In the gate since 2026-12-06: the GENERATED
# registry.md drifted through five releases because the only test that checks it
# needs Chrome — and no runner may start Chrome on a machine someone is working
# on (this repo has no CI). The live tier runs only with LIVE_OK=1.
if RODNEY_SUITE=pure bash tests/rodney/test.sh >/tmp/check-rodney.log 2>&1; then
    echo "ok ($(grep -hoE 'Passed: *[0-9]+' /tmp/check-rodney.log | tail -1))"
else
    FAIL=1; echo "FAIL: rodney pure tier" >&2; tail -15 /tmp/check-rodney.log | sed 's/^/    /' >&2
fi

if [ "${1:-}" = "--full" ]; then
    banner "Per-skill suites"
    # Live-browser suites drive the user's real desktop Chrome — not a machine-independent
    # gate. Include with LIVE_OK=1 when you actually want them (Chrome open, visible desktop).
    # rodney's live section used to crash the whole suite (exit 2, no results) when a single
    # `rodney title` failed under set -e — fixed 2026-10-11: every live command fails soft
    # and the assert below reports it, so a broken browser costs named FAILs, not silence.
    LIVE_SUITES=" rodney surf "
    for t in tests/*/test.sh; do
        name=$(basename "$(dirname "$t")")
        [ "$name" = "deprecated" ] && continue
        # untracked = another session's WIP (the docs gate's rule for its suite list) — not this checkout's regression
        git ls-files "tests/$name" | grep -q . || { warn "$name skipped (untracked — another session's WIP)"; continue; }
        if [ "${LIVE_OK:-0}" != "1" ] && [[ "$LIVE_SUITES" == *" $name "* ]]; then
            warn "$name skipped (live browser; LIVE_OK=1 to include)"
            continue
        fi
        # Suites skip network-dependent checks honestly (WARN); a WARN is not a failure.
        if bash "$t" >/tmp/check-$name.log 2>&1; then
            echo "ok: $name ($(grep -hoE 'PASS:? *[0-9]+' /tmp/check-$name.log | tail -1))"
        else
            FAIL=1
            echo "FAIL: $name" >&2
            tail -15 "/tmp/check-$name.log" | sed 's/^/    /' >&2
        fi
    done
fi

printf '\n'
# RESULT: is the GATE's verdict — the last line, the one that counts. Suites
# print SUITE: so a grep for the gate's result can never pick up a suite's
# inner verdict (read a false PASS twice on 2026-12-06 that way).
if [ "$FAIL" -ne 0 ]; then
    echo "RESULT: FAIL — fix the above before committing" >&2
    exit 1
fi
echo "RESULT: PASS"
