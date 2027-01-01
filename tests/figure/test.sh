#!/usr/bin/env bash
# Figure skill test suite.
# Gate 1 — unit tests (node:test): geometry, grid, routing, groups, steps, lint, strokes.
# Gate 2 — review_figure --strict on every example spec: no errors, no warnings.
# Gate 3 — composeSVG produces a non-empty, well-formed SVG for every example.
# Gate 4 — the build CLI: output, exit codes, bundled font in the PNG.
# Gate 5 — the figure command: options, exit codes, --steps, --watch, share (local mock store).
set -e

cd "$(dirname "${BASH_SOURCE[0]}")/../../skills/figure"
FIG_DIR="$(pwd)"
FIG_TMP="$(mktemp -d)"   # run-private: parallel suites clobber fixed /tmp paths

PASS=0
FAIL=0
assert() {
    if eval "$2"; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "  FAIL: $1"
    fi
}

echo "=== Testing figure skill ==="
echo ""

# ── 0. SKILL.md conventions ─────────────────────────────────────────────
assert "SKILL.md under 100 lines" "[ \"$(wc -l < SKILL.md | tr -d ' ')\" -le 99 ]"
echo ""

# ── 1. layout() unit tests ──────────────────────────────────────────────
echo "[1] unit tests (node:test)..."
assert "unit tests pass" "node --test build/layout.test.mjs build/review.test.mjs build/route.test.mjs build/steps.test.mjs >'$FIG_TMP/unit.log' 2>&1 || { cat '$FIG_TMP/unit.log'; false; }"
echo ""

# ── 2. every example spec lints clean (bounds + collisions) ─────────────
echo "[2] review_figure on example specs..."
for spec in diagrams/examples/*/*.fig.mjs diagrams/architectures/*/*.fig.mjs diagrams/agentic-rag.fig.mjs; do
    name="$(basename "$(dirname "$spec")")"
    assert "review clean: $name" "node build/review_figure.mjs --strict '$spec' >'$FIG_TMP/review.log' 2>&1 || { cat '$FIG_TMP/review.log'; false; }"
done
echo ""

# ── 3. composeSVG emits a valid SVG for every example ───────────────────
echo "[3] composeSVG emits well-formed SVG..."
for spec in diagrams/examples/*/*.fig.mjs diagrams/architectures/*/*.fig.mjs diagrams/agentic-rag.fig.mjs; do
    name="$(basename "$(dirname "$spec")")"
    assert "composes to <svg>: $name" "node --input-type=module -e \"
        import { composeSVG } from './build/compose.mjs';
        import { pathToFileURL } from 'node:url';
        const m = await import(pathToFileURL('$spec').href);
        const svg = composeSVG(m.default);
        if (!svg.startsWith('<svg') || !svg.includes('</svg>')) process.exit(1);
        if (svg.length < 500) process.exit(1);\" >/dev/null 2>&1"
done
echo ""

# ── 4. build CLI ────────────────────────────────────────────────────────
echo "[4] build CLI..."
export FIGURE_OUT_DIR="$FIG_TMP/out"
node_a="nodes:[{id:'a',x:60,y:110,label:'A'}]"
echo "export default {name:'quoted',title:'The \"best\" flow',$node_a}" > "$FIG_TMP/quoted.fig.mjs"
echo "export default {name:'badicon',nodes:[{id:'a',x:60,y:110,icon:'nope'}]}" > "$FIG_TMP/badicon.fig.mjs"
echo "export default {name:'norender',width:0,height:0,frame:false,nodes:[]}" > "$FIG_TMP/norender.fig.mjs"
build() { node build/build_figures.mjs "$@" >"$FIG_TMP/build.log" 2>&1; }
assert "bad spec fails the build" "! build '$FIG_TMP/badicon.fig.mjs'"
assert "a bad spec does not stop later ones" "! build '$FIG_TMP/badicon.fig.mjs' '$FIG_TMP/quoted.fig.mjs' && [ -s '$FIG_TMP/out/quoted/quoted.svg' ]"
if node -e "import('./build/raster.mjs').then(m => process.exit(m.findRsvg() ? 0 : 1))"; then
    assert "quoted title renders to PNG" "build '$FIG_TMP/quoted.fig.mjs' && [ -s '$FIG_TMP/out/quoted/quoted.png' ]"
    assert "--outline turns text into shapes" "build --outline '$FIG_TMP/quoted.fig.mjs' && [ -s '$FIG_TMP/out/quoted/quoted.outlined.svg' ] && ! grep -q '<text' '$FIG_TMP/out/quoted/quoted.outlined.svg'"
    assert "failed PNG render fails the build" "! build '$FIG_TMP/norender.fig.mjs'"
    # An empty HOME hides fonts installed for the user, so only the bundled file can supply it.
    mkdir "$FIG_TMP/home"
    assert "PNG uses the bundled font without installing it" "HOME='$FIG_TMP/home' node --input-type=module -e \"
        import { renderSVG } from './build/raster.mjs';
        const png = (f) => renderSVG('<svg xmlns=\\\"http://www.w3.org/2000/svg\\\" viewBox=\\\"0 0 300 50\\\" width=\\\"300\\\" height=\\\"50\\\"><text x=\\\"5\\\" y=\\\"35\\\" font-size=\\\"30\\\" font-family=\\\"' + f + '\\\">Sample</text></svg>', 1);
        process.exit(png('Patrick Hand').equals(png('No Such Font')) ? 1 : 0);\""
else
    echo "  WARN: rsvg-convert not installed — PNG checks skipped"
fi
echo ""

# ── 5. figure command ───────────────────────────────────────────────────
echo "[5] figure command..."
export SKALE_NO_AUTO_UPDATE=1
fig() { ./figure "$@" >"$FIG_TMP/fig.log" 2>&1; }
rc() { "$@" && echo 0 || echo $?; }
echo "export default {name:'flow',nodes:[{id:'a',col:1,row:1,label:'A'},{id:'b',col:2,row:1,label:'B'},{id:'c',col:3,row:1,label:'C'}],edges:[{from:'a',to:'b',badge:1},{from:'b',to:'c',badge:2}]}" > "$FIG_TMP/flow.fig.mjs"
assert "no arguments shows help" "fig && grep -q 'Usage:' '$FIG_TMP/fig.log'"
assert "unknown option exits 2" "[ \$(rc fig --nope) -eq 2 ]"
assert "missing file exits 2" "[ \$(rc fig lint '$FIG_TMP/none.fig.mjs') -eq 2 ]"
assert "--out without a folder exits 2" "[ \$(rc fig '$FIG_TMP/flow.fig.mjs' --out) -eq 2 ]"
assert "lint: clean spec passes, bad one fails" "fig lint '$FIG_TMP/flow.fig.mjs' && ! fig lint '$FIG_TMP/badicon.fig.mjs'"
assert "icons lists names" "fig icons && grep -qx server '$FIG_TMP/fig.log'"
ln -s "$FIG_DIR/figure" "$FIG_TMP/linked"
assert "works through a symlink" "'$FIG_TMP/linked' '$FIG_TMP/flow.fig.mjs' --out '$FIG_TMP/o' >/dev/null 2>&1 && [ -s '$FIG_TMP/o/flow/flow.svg' ]"
if node -e "import('./build/raster.mjs').then(m => process.exit(m.findRsvg() ? 0 : 1))"; then
    touch "$FIG_TMP/o/flow/flow.step-03.png"
    assert "--steps: one PNG per badge, leftovers removed" "fig '$FIG_TMP/flow.fig.mjs' --steps --out '$FIG_TMP/o' && [ \$(ls '$FIG_TMP/o/flow' | grep -c step-) -eq 2 ]"
    assert "--steps: the last image is the full figure" "cmp -s '$FIG_TMP/o/flow/flow.step-02.png' '$FIG_TMP/o/flow/flow.png'"
fi
# --watch: a broken save must not end it, the next good one must build
./figure "$FIG_TMP/flow.fig.mjs" --watch --out "$FIG_TMP/w" >"$FIG_TMP/watch.log" 2>&1 &
WATCH_PID=$!
wait_for() { for _ in $(seq 50); do grep -q "$1" "$2" 2>/dev/null && return 0; sleep 0.1; done; return 1; }   # loud-ok: file may not exist yet
assert "--watch starts" "wait_for watching '$FIG_TMP/watch.log'"
sleep 0.3
echo "export default {" > "$FIG_TMP/flow.fig.mjs"
assert "--watch reports a broken spec" "wait_for '✗' '$FIG_TMP/watch.log'"
echo "export default {name:'flow',nodes:[{id:'a',col:1,row:1,label:'Changed'}]}" > "$FIG_TMP/flow.fig.mjs"
assert "--watch rebuilds after a save" "wait_for Changed '$FIG_TMP/w/flow/flow.svg'"
kill "$WATCH_PID"
wait "$WATCH_PID" || true   # loud-ok: we just stopped it
echo ""

# ── 6. share ────────────────────────────────────────────────────────────
echo "[6] figure share (mock store)..."
if command -v python3 >/dev/null && command -v curl >/dev/null && node -e "import('./build/raster.mjs').then(m => process.exit(m.findRsvg() ? 0 : 1))"; then
    mkdir -p "$FIG_TMP/store"
    python3 "$FIG_DIR/../../tests/visualize/throway_mock.py" "$FIG_TMP/store" "$FIG_TMP/port" >"$FIG_TMP/mock.log" 2>&1 &
    MOCK_PID=$!
    assert "mock store starts" "wait_for '[0-9]' '$FIG_TMP/port'"
    share() {   # never the live store, never the user's list of shared pages
        VISUALIZE_THROWAWAY="http://127.0.0.1:$(tr -d ' \n' < "$FIG_TMP/port")/throway" VISUALIZE_SHARES_FILE="$FIG_TMP/shares.tsv" \
            SLOP_API_URL=http://127.0.0.1:1 ./figure share "$@" --out "$FIG_TMP/s" >"$FIG_TMP/share.out" 2>"$FIG_TMP/share.err"
    }
    echo "export default {name:'flow',title:'A & <B>',nodes:[{id:'a',col:1,row:1,label:'A'},{id:'b',col:2,row:1,label:'B'},{id:'c',col:3,row:1,label:'C'}],edges:[{from:'a',to:'b',badge:1},{from:'b',to:'c',badge:2}]}" > "$FIG_TMP/flow.fig.mjs"
    assert "share succeeds" "share '$FIG_TMP/flow.fig.mjs'"
    LINK="$(tail -1 "$FIG_TMP/share.out")"
    curl -s "$LINK" > "$FIG_TMP/page.html"
    assert "the last line is the link to the page" "grep -q '<title>A &amp; &lt;B&gt;</title>' '$FIG_TMP/page.html'"
    assert "one image, no step buttons" "[ \$(grep -c '<img ' '$FIG_TMP/page.html') -eq 1 ] && ! grep -q '<button' '$FIG_TMP/page.html'"
    assert "share again with --steps" "share '$FIG_TMP/flow.fig.mjs' --steps"
    assert "same spec, same link" "[ '$LINK' = \"\$(tail -1 '$FIG_TMP/share.out')\" ]"
    curl -s "$LINK" > "$FIG_TMP/page.html"
    assert "the page now has the steps" "[ \$(grep -c '<img ' '$FIG_TMP/page.html') -eq 2 ] && grep -q '<button' '$FIG_TMP/page.html'"
    mkdir "$FIG_TMP/other" && cp "$FIG_TMP/flow.fig.mjs" "$FIG_TMP/other/"
    assert "same name in another folder gets its own link" "share '$FIG_TMP/other/flow.fig.mjs' && [ '$LINK' != \"\$(tail -1 '$FIG_TMP/share.out')\" ]"
    assert "a broken spec is not shared" "! share '$FIG_TMP/flow.fig.mjs' '$FIG_TMP/badicon.fig.mjs' && ! grep -q http '$FIG_TMP/share.out'"
    assert "share --watch exits 2" "[ \$(rc fig share '$FIG_TMP/flow.fig.mjs' --watch) -eq 2 ]"
    kill "$MOCK_PID"
    wait "$MOCK_PID" || true   # loud-ok: we just stopped it
    assert "store not reachable: exit 1, no link" "! share '$FIG_TMP/flow.fig.mjs' && ! grep -q http '$FIG_TMP/share.out'"
else
    echo "  WARN: python3, curl or rsvg-convert missing — share not tested"
fi
echo ""

echo "==============================="
rm -rf "$FIG_TMP"
echo "PASS: $PASS  FAIL: $FAIL"
if [ "$FAIL" -ne 0 ]; then exit 1; fi
echo "All figure tests passed."
