#!/usr/bin/env bash
# improve-ux test suite
#   bash tests/improve-ux/test.sh
set -uo pipefail
cd "$(dirname "$0")/../.."

SKILL=skills/improve-ux
SCRIPT="$SKILL/improve-ux"
UX_OUTDIR="$(mktemp -d)"; UX_OUT="$UX_OUTDIR/improve-ux.out"   # run-private (see visualize suite)
PASS=0; FAIL=0; WARN=0

ok()   { PASS=$((PASS+1)); }
bad()  { FAIL=$((FAIL+1)); echo "  FAIL: $1" >&2; }
warn() { WARN=$((WARN+1)); echo "  WARN: $1" >&2; }

check() { # check <desc> <expected-exit> <cmd...>
    local desc="$1" want="$2"; shift 2
    "$@" >"$UX_OUT" 2>&1
    local got=$?
    if [ "$got" -eq "$want" ]; then ok; else bad "$desc (want exit $want, got $got)"; fi
}

echo "improve-ux tests"
echo "---------------"

# structure
[ -f "$SKILL/SKILL.md" ] && ok || bad "SKILL.md missing"
[ -x "$SCRIPT" ] && ok || bad "improve-ux launcher not executable"
grep -q 'scripts/lib/launcher\.sh' "$SCRIPT" && ok || bad "launcher must source scripts/lib/launcher.sh"
grep -q 'GIT_ROOT=' scripts/lib/launcher.sh && ok || bad "launcher.sh must resolve enclosing git root (GIT_ROOT)"
grep -q 'GIT_ROOT/.git' scripts/lib/launcher.sh && ok || bad "auto-update guard must use GIT_ROOT/.git"

# every command: listed in --help AND exercised in this suite (explicit list —
# a new command fails here until both are true)
for c in sites discover add rate ledger axe; do
    if "$SCRIPT" --help 2>&1 | grep -q "improve-ux $c " && grep -q "ux(\"$c\"" tests/improve-ux/test_unit.py; then ok
    else bad "command '$c' must be in --help AND exercised in this suite"; fi
done
[ -f "$SKILL/install.sh" ] && ok || bad "install.sh missing"
[ -f "$SKILL/install.bat" ] && ok || bad "install.bat missing"
[ -f "$SKILL/.gitignore" ] && ok || bad ".gitignore missing"
for f in references/SITES.md references/verify.md references/ledger.md \
         references/deep-review.md references/discovery-queries.txt \
         references/sota/a11y.md references/sota/motion.md \
         references/sota/tokens.md references/sota/states.md \
         references/sota/tooling.md; do
    [ -f "$SKILL/$f" ] && ok || bad "$f missing"
done
[ ! -f "$SKILL/references/SOTA.md" ] && ok || bad "old monolithic SOTA.md still present — should be sota/"

# frontmatter
head -6 "$SKILL/SKILL.md" | grep -q '^name: improve-ux' && ok || bad "frontmatter name"
sed -n '/^---$/,/^---$/p' "$SKILL/SKILL.md" | grep -q '^metadata:' && ok || bad "frontmatter metadata (version lives under metadata per Agent Skills spec)"
[ "$(wc -l < "$SKILL/SKILL.md" | tr -d ' ')" -le 99 ] && ok || bad "SKILL.md over 99 lines — disclose detail to references/ (progressive disclosure), don't compress"

# body size (convention: under 100 lines)
lines=$(wc -l < "$SKILL/SKILL.md" | tr -d ' ')
[ "$lines" -le 100 ] && ok || bad "SKILL.md is $lines lines (convention: <100)"

# progressive disclosure: every reference file linked from SKILL.md (no orphans)
while IFS= read -r f; do
    grep -qF "$f" "$SKILL/SKILL.md" && ok || bad "unlinked reference: $f"
done < <(cd "$SKILL" && find references -type f | sort)

# every relative link in SKILL.md resolves
for p in $(grep -oE '\]\((references/[^)#]+)\)' "$SKILL/SKILL.md" | sed 's/](//; s/)$//' | sort -u); do
    [ -f "$SKILL/$p" ] && ok || bad "broken link in SKILL.md: $p"
done

# usage / errors
check "no args → exit 2" 2 "$SCRIPT"
check "unknown cmd → exit 2" 2 "$SCRIPT" bogus
check "--help → exit 0" 0 "$SCRIPT" --help
check "--selfcheck → exit 0" 0 "$SCRIPT" --selfcheck
grep -q "improve-ux v" "$UX_OUT" && ok || bad "selfcheck shows version"
grep -q "web-search:" "$UX_OUT" && ok || bad "selfcheck shows web-search dep"
grep -qi "syntax error" "$UX_OUT" && bad "selfcheck emits bash syntax errors" || ok
check "--update → exit 0" 0 "$SCRIPT" --update
grep -q "Updated" "$UX_OUT" && ok || bad "--update reports Updated"
[ -f "$SKILL/.last-update" ] && ok || bad "stamp file created"

# behaviour: whole runs against throwaway folders and fake tools — also with the python3 macOS
# ships (3.9), since the launcher takes whatever python3 is first on PATH
pys=(); pids=()
for py in python3 /usr/bin/python3; do
    command -v "$py" >/dev/null || { warn "$py missing — skipped unit tests with it"; continue; }
    "$py" -B tests/improve-ux/test_unit.py >"$UX_OUT-unit${#pys[@]}" 2>&1 &
    pids+=($!); pys+=("$py")
done
for i in "${!pys[@]}"; do
    if wait "${pids[$i]}"; then ok; else bad "unit tests ($("${pys[$i]}" --version 2>&1))"; cat "$UX_OUT-unit$i" >&2; fi
done

# discovery queries file is usable
[ -s "$SKILL/references/discovery-queries.txt" ] && ok || bad "discovery-queries.txt empty"
grep -cvE '^[[:space:]]*(#|$)' "$SKILL/references/discovery-queries.txt" | grep -q '[1-9]' && ok || bad "no queries in discovery-queries.txt"

# live: discover in its own cache (the real one must not remember test candidates)
if command -v web-search >/dev/null 2>&1; then
    if curl -sf --max-time 10 -o /dev/null -I "https://cdn.jsdelivr.net/npm/axe-core@4/axe.min.js"; then
        check "discover live → exit 0" 0 env XDG_CACHE_HOME="$UX_OUTDIR/cache" XDG_DATA_HOME="$UX_OUTDIR/data" "$SCRIPT" discover -n 3
        grep -q "candidate(s)" "$UX_OUT" && ok || bad "discover prints candidates"
    else
        warn "network unreachable — skipped live discover"
    fi
else
    warn "web-search missing — skipped live discover"
fi

# live: axe on a real page (own browser session)
if command -v rodney >/dev/null 2>&1; then
    export RODNEY_SESSION="improve-ux-test-$$"
    printf '<!doctype html><html lang="en"><title>t</title><main><h1>t</h1><img src="x"></main></html>' >"$UX_OUTDIR/p.html"
    if rodney start >"$UX_OUT-r" 2>&1 && rodney open "file://$UX_OUTDIR/p.html" >"$UX_OUT-r" 2>&1; then
        check "axe finds the missing alt text → exit 1" 1 env XDG_CACHE_HOME="$UX_OUTDIR/cache" XDG_DATA_HOME="$UX_OUTDIR/data" "$SCRIPT" axe
        grep -q "image-alt" "$UX_OUT" && ok || bad "axe reports image-alt: $(cat "$UX_OUT")"
    else
        warn "rodney did not start — skipped live axe: $(tail -1 "$UX_OUT-r")"
    fi
    rodney stop >"$UX_OUT-r" 2>&1 || warn "rodney stop: $(tail -1 "$UX_OUT-r")"
else
    warn "rodney missing — skipped live axe"
fi

echo "---------------"
echo "PASS: $PASS  FAIL: $FAIL  WARN: $WARN"
rm -rf "$UX_OUTDIR"
[ "$FAIL" -eq 0 ]
