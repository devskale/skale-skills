#!/usr/bin/env bash
# Figure skill test suite.
# Gate 1 — unit tests (node:test): geometry, grid, routing, groups, lint rules, strokes.
# Gate 2 — review_figure --strict on every example spec: no errors, no warnings.
# Gate 3 — composeSVG produces a non-empty, well-formed SVG for every example.
# Gate 4 — the build CLI: output, exit codes, bundled font in the PNG.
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
assert "unit tests pass" "node --test build/layout.test.mjs build/review.test.mjs build/route.test.mjs >'$FIG_TMP/unit.log' 2>&1 || { cat '$FIG_TMP/unit.log'; false; }"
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

echo "==============================="
rm -rf "$FIG_TMP"
echo "PASS: $PASS  FAIL: $FAIL"
if [ "$FAIL" -ne 0 ]; then exit 1; fi
echo "All figure tests passed."
