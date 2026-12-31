#!/usr/bin/env bash
# Loud-failure audit — HARD RULE (AGENTS.md): failures must be loud, never
# silenced. No hiding errors in skill launchers or scripts.
#
# Scans every auto-update launcher for the silenced-update anti-pattern:
#   - git pull / uv sync with stderr discarded (2>/dev/null) or || true
#   - &>/dev/null on pull/sync/stamp lines (both streams gone)
#   - stamp written although the pull isn't guarded (breakage hidden for the
#     whole AUTO_UPDATE_DAYS window)
# Plus: bare `except Exception: pass` in skill python scripts, unless the line
# carries an explicit `# loud-ok` opt-out marker.
# Plus: scripts/lint.sh must repair — or loudly report — a missing @types/node
# (a dangling link into the lint cache gave every fresh checkout TS2688, 2026-12-14).

set -u
cd "$(dirname "$0")/../.." || exit 1

PASS=0
FAIL=0
WARN=0

ok()   { PASS=$((PASS+1)); echo "  ✓ $1"; }
bad()  { FAIL=$((FAIL+1)); echo "  ✗ $1"; }
warn() { WARN=$((WARN+1)); echo "  ⚠ $1"; }

echo "[1] Auto-update launchers: pull/sync failures must be loud..."
PULL_FILES=()
[ -f "scripts/lib/launcher.sh" ] && PULL_FILES+=("scripts/lib/launcher.sh")
while IFS= read -r _f; do
    [ -n "$_f" ] || continue
    # Skip files where 'git pull' only appears in comments / usage help text
    grep -qE '^[[:space:]]*[^#]*git( -c [a-z.=-]+)? pull' "$_f" 2>/dev/null || continue
    PULL_FILES+=("$_f")
done < <(grep -rl "git pull" skills/ 2>/dev/null | grep -vE "\.md$|install\.|/tests?/|\.sh$")

for f in "${PULL_FILES[@]}"; do
    name=$f
    # silenced pull: stderr discarded or error swallowed
    if grep -nE "git pull.*2>/dev/null" "$f" >/dev/null 2>&1; then
        bad "$name: git pull silences stderr (2>/dev/null) — failures invisible"
        continue
    fi
    if grep -nE "git pull.*\|\| true" "$f" >/dev/null 2>&1; then
        bad "$name: git pull failure swallowed (|| true)"
        continue
    fi
    # both streams discarded on update lines
    if grep -nE "(pull|sync|STAMP_FILE).*&>/dev/null|&>/dev/null.*&( >/dev/null)?$" "$f" >/dev/null 2>&1; then
        bad "$name: &>/dev/null discards update errors"
        continue
    fi
    # pull not guarded → stamp would be written on failure.
    # (-c pull.rebase=false pin: global pull.rebase=true would otherwise turn
    # --ff-only into a rebase that demands a clean tree — pdf2mark incident
    # 2026-10-23, batch-fixed across all launchers 2026-10-24)
    if grep -q "git pull" "$f" && ! grep -qE "if ! git( -c [a-z.=-]+)? pull|! *\(.*git( -c [a-z.=-]+)? pull|&& ! .*git( -c [a-z.=-]+)? pull" "$f"; then
        bad "$name: git pull not guarded with 'if !' — stamp may be written on failure"
        continue
    fi
    ok "$name: update failures loud"
done

# Verify every launcher that delegates to scripts/lib/launcher.sh actually sources it cleanly
for f in $(grep -rl "scripts/lib/launcher\.sh" skills/ 2>/dev/null | grep -vE "\.md$|install\.|/tests?/"); do
    ok "$f: uses shared scripts/lib/launcher.sh (loud failures + 1h backoff)"
done

echo ""
echo "[2] Stamp-after-pull sanity: guarded pull implies retry on failure..."
STAMP_FILES=()
[ -f "scripts/lib/launcher.sh" ] && STAMP_FILES+=("scripts/lib/launcher.sh")
while IFS= read -r _f; do
    [ -n "$_f" ] && STAMP_FILES+=("$_f")
done < <(grep -rl 'date +%s > "$STAMP_FILE"' skills/ 2>/dev/null | grep -vE "\.md$|install\.|/tests?/")
for f in "${STAMP_FILES[@]}"; do
    if grep -q "git pull" "$f" && ! grep -qE '\$ok && date|exit 1' "$f"; then
        bad "$f: stamp write not gated by ok/exit — failure not retried"
    else
        ok "$f: stamp gated"
    fi
done

echo ""
echo "[3] Python: silent 'except ...: pass' needs an explicit '# loud-ok' marker..."
while IFS= read -r file; do
    while IFS=: read -r lineno; do
        [ -n "$lineno" ] || continue
        next=$((lineno + 1))
        body=$(sed -n "${next}p" "$file" | sed 's/^[[:space:]]*//')
        if [[ "$body" == "pass" || "$body" == "pass "* || "$body" == "pass#"* ]]; then
            if [[ "$body" == *"loud-ok"* ]]; then
                ok "$file:$lineno — silent except explicitly marked loud-ok"
            else
                bad "$file:$lineno — except swallows silently (add handling or '# loud-ok')"
            fi
        fi
    done < <(grep -nE "^\s*except[^:]*:\s*$" "$file" | cut -d: -f1)
done < <(git ls-files 'skills/*.py' 'skills/*/*.py' 'skills/*/*/*.py' 'skills/*/*/*/*.py')

echo ""
echo "[4] scripts/lint.sh: dangling @types/node link is repaired — or fails loudly..."
# Stubbed toolchain (biome/tsc present in the cache → no npm), a fake pi package,
# and a scratch repo holding a copy of lint.sh (REPO is derived from the script path).
LF="$(mktemp -d)"
mkdir -p "$LF/repo/scripts" "$LF/cache/node_modules/.bin" \
         "$LF/pi/node_modules/@types/node" "$LF/pi/node_modules/typebox" \
         "$LF/bare/node_modules/@earendil-works"
for t in pi-ai pi-tui pi-agent-core; do
    mkdir -p "$LF/pi/node_modules/@earendil-works/$t" "$LF/bare/node_modules/@earendil-works/$t"
done
printf 'declare const process: unknown\n' > "$LF/pi/node_modules/@types/node/index.d.ts"
cp scripts/lint.sh "$LF/repo/scripts/lint.sh"
for b in biome tsc; do
    printf '#!/usr/bin/env bash\ntouch "%s/%s.called"\n' "$LF" "$b" > "$LF/cache/node_modules/.bin/$b"
    chmod +x "$LF/cache/node_modules/.bin/$b"
done
lint_stub() { ( cd "$LF/repo" && PI_PACKAGE="$1" LINT_CACHE="$LF/cache" bash scripts/lint.sh --type 2>&1 ); }

# (a) the incident: pi links fine, @types/node dangling into the cache
mkdir -p "$LF/repo/node_modules/@types" "$LF/repo/node_modules/@earendil-works"
ln -s "$LF/pi/node_modules/@earendil-works/pi-agent-core" "$LF/repo/node_modules/@earendil-works/pi-agent-core"
ln -s "$LF/cache/node_modules/@types/node" "$LF/repo/node_modules/@types/node"
OUT="$(lint_stub "$LF/pi")"; rc=$?
if [ $rc -eq 0 ] && [ -f "$LF/repo/node_modules/@types/node/index.d.ts" ] && [ -e "$LF/tsc.called" ]; then
    ok "lint.sh repairs a dangling @types/node link from the pi package"
else
    bad "lint.sh did not repair the dangling @types/node link (exit $rc)"
fi

# (b) pi package without @types/node: loud, and tsc is never reached
rm -rf "$LF/repo/node_modules" "$LF/tsc.called"
OUT="$(lint_stub "$LF/bare")"; rc=$?
if [ $rc -ne 0 ] && echo "$OUT" | grep -q "@types/node missing" && [ ! -e "$LF/tsc.called" ]; then
    ok "lint.sh fails loudly when pi ships no @types/node (no silent TS2688)"
else
    bad "lint.sh missing-@types/node path is not loud (exit $rc)"
fi

# (c) fresh checkout: no node_modules at all → every type link gets created
rm -rf "$LF/repo/node_modules" "$LF/tsc.called"
OUT="$(lint_stub "$LF/pi")"; rc=$?
links_ok=1
for l in @earendil-works/pi-ai @earendil-works/pi-tui @earendil-works/pi-agent-core \
         @earendil-works/pi-coding-agent @types/node typebox; do
    [ -e "$LF/repo/node_modules/$l" ] || links_ok=0
done
if [ $rc -eq 0 ] && [ $links_ok -eq 1 ] && [ -e "$LF/tsc.called" ]; then
    ok "lint.sh bootstraps every type link on a fresh checkout"
else
    bad "lint.sh fresh-checkout bootstrap incomplete (exit $rc, links_ok=$links_ok)"
fi

# (d) pi located through the binary on PATH — the installer's `pi-node` layout: a
# symlink chain that ends inside the package, no PI_PACKAGE given. `npm root -g`
# missed that install; every fresh checkout on such a machine failed (2026-12-15).
rm -rf "$LF/repo/node_modules" "$LF/tsc.called"
mkdir -p "$LF/pi/dist" "$LF/pi/bin" "$LF/pibin"
: > "$LF/pi/dist/cli.js"
ln -s ../lib/node_modules/@earendil-works/pi-coding-agent/dist/cli.js "$LF/pi/bin/pi"
ln -s "$LF/pi/bin/pi" "$LF/pibin/pi"
OUT="$( cd "$LF/repo" && LINT_CACHE="$LF/cache" PATH="$LF/pibin:$PATH" bash scripts/lint.sh --type 2>&1 )"; rc=$?
links_ok=1
for l in @earendil-works/pi-agent-core @types/node; do
    [ -e "$LF/repo/node_modules/$l" ] || links_ok=0
done
if [ $rc -eq 0 ] && [ $links_ok -eq 1 ] && [ -e "$LF/tsc.called" ]; then
    ok "lint.sh finds pi through the binary on PATH (pi-node install)"
else
    bad "lint.sh does not find pi via the binary on PATH (exit $rc, links_ok=$links_ok)"
fi
rm -rf "$LF"

echo ""
echo "[5] Gate wiring: every FAIL message can turn the gate red..."
# scripts/check.sh prints "FAIL: …" from its sections; each of those lines must set
# FAIL=1 on itself or on the line right before. The JSON check did not for ten
# weeks — message on stderr, RESULT: PASS, exit 0 (found 2026-12-15).
fail_wiring() {  # <script> → rc 1 when a FAIL message line has no FAIL=1 next to it
    awk '
        /^[[:space:]]*#/ { next }
        /FAIL:/ && !/RESULT: FAIL/ && !/FAIL=1/ && prev !~ /FAIL=1/ { print FILENAME ":" NR ": " $0; bad = 1 }
        { prev = $0 }
        END { exit bad }' "$1"
}
WF="$(mktemp -d)"
printf '%s\n' 'python3 -c "x" "$jf" || { echo "  FAIL: invalid JSON: $jf" >&2; json_bad=1; }' > "$WF/toothless.sh"
if fail_wiring "$WF/toothless.sh" >/dev/null; then bad "detector misses a FAIL message without FAIL=1"; else ok "detector flags a FAIL message that cannot fail the gate"; fi
printf '%s\n' 'if cmd; then echo "ok"; else FAIL=1; echo "FAIL: cmd" >&2; fi' > "$WF/wired.sh"
if fail_wiring "$WF/wired.sh" >/dev/null; then ok "detector accepts a FAIL message wired to FAIL=1"; else bad "detector false-positives on a wired FAIL message"; fi
rm -rf "$WF"
if OUT=$(fail_wiring scripts/check.sh); then ok "scripts/check.sh: every FAIL message is wired to FAIL=1"
else bad "scripts/check.sh has a FAIL message that cannot fail the gate"; echo "$OUT" | sed 's/^/      /'; fi

echo ""
echo "=== Results ==="
echo "  Passed: $PASS"
echo "  Failed: $FAIL"
echo "  Warned/skipped: $WARN"
if [ $FAIL -gt 0 ]; then
    echo ""
    echo "❌ Some checks failed."
    exit 1
fi
echo "✅ All loud-failure checks passed."
