#!/usr/bin/env bash
# visualize test suite
#   bash tests/visualize/test.sh
set -uo pipefail
cd "$(dirname "$0")/../.."

SKILL=skills/visualize
SCRIPT="$SKILL/visualize"
# Run-private assert file: check() writes, later greps read. A fixed /tmp path
# let two concurrent suites (two agent sessions) clobber each other's asserts.
OUTDIR="$(mktemp -d)"; OUT="$OUTDIR/visualize.out"
PASS=0; FAIL=0

ok()   { PASS=$((PASS+1)); }
bad()  { FAIL=$((FAIL+1)); echo "  FAIL: $1" >&2; }
warn() { echo "  WARN: $1" >&2; }

check() { # check <desc> <expected-exit> <cmd...>
    local desc="$1" want="$2"; shift 2
    "$@" >"$OUT" 2>&1
    local got=$?
    if [ "$got" -eq "$want" ]; then ok; else bad "$desc (want exit $want, got $got)"; fi
}

# Fresh stamp for the whole run (1.16.0): no launcher call may spawn the background
# auto-update. It inherits this run's stderr and wrote late into the shared $OUT
# (GitHub timeout after a minute) — a flake that garbled an unrelated check. The
# stale-stamp path itself is covered below ("--update with a stale stamp").
date +%s > "$SKILL/.last-update"

echo "visualize tests"
echo "---------------"

# structure
[ -f "$SKILL/SKILL.md" ] && ok || bad "SKILL.md missing"
[ -f "$SKILL/install.sh" ] && ok || bad "install.sh missing"
[ -f "$SKILL/install.bat" ] && ok || bad "install.bat missing"
[ -x "$SCRIPT" ] && ok || bad "visualize not executable"
grep -q 'scripts/lib/launcher\.sh' "$SCRIPT" && ok || bad "launcher must source scripts/lib/launcher.sh"
grep -q 'GIT_ROOT=' scripts/lib/launcher.sh && ok || bad "launcher.sh must resolve enclosing git root (GIT_ROOT)"
grep -q 'GIT_ROOT/.git' scripts/lib/launcher.sh && ok || bad "auto-update guard must use GIT_ROOT/.git"
[ -f "$SKILL/references/structures.md" ] && ok || bad "structures.md missing"
[ -f "$SKILL/references/modules.md" ] && ok || bad "modules.md missing"
[ -f "$SKILL/references/report.md" ] && ok || bad "report.md missing"
[ -f "$SKILL/references/promptlib.md" ] && ok || bad "promptlib.md missing"
[ -f "$SKILL/references/patterns.md" ] && ok || bad "patterns.md missing"
[ -f "$SKILL/references/output.md" ] && ok || bad "output.md missing"
[ -f "$SKILL/references/html-patterns.md" ] && ok || bad "html-patterns.md missing"
[ -f "$SKILL/references/routing.md" ] && ok || bad "routing.md missing"
[ -f "$SKILL/references/code-forms.md" ] && ok || bad "code-forms.md missing"
# SKILL.md convention: under 100 lines (routing depth lives in references/)
[ "$(wc -l < "$SKILL/SKILL.md" | tr -d ' ')" -le 99 ] && ok || bad "SKILL.md over 99 lines — disclose detail to references/ (progressive disclosure), don't compress"
# delivery default (user mandate 2026-12-11): throway + commentable, not opt-in
grep -q 'visualize share --update' "$SKILL/SKILL.md" && ok || bad "SKILL.md: delivery default (share --update) not named"

# modules.md — class-based catalog (instantiate blocks, don't hand-roll inline CSS)
grep -q 'class="card"' "$SKILL/references/modules.md" && ok || bad "modules.md card pattern is class-based"
grep -q -e '--ink:#1a1a1a' "$SKILL/references/modules.md" && ok || bad "modules.md base carries the canonical ink token"
grep -q 'style="background:#fff;border:1px solid var(--line);border-radius:.75rem' "$SKILL/references/modules.md" \
    && bad "modules.md still inline-duplicates card CSS" || ok
for m in header legend card-grid tree flow table section exec-summary recommendations mermaid footer; do
    grep -q "^### $m$" "$SKILL/references/modules.md" && ok || bad "modules.md missing module docs: $m"
done
# one canonical token family (#1a1a1a) across references — no drifted slate ink
grep -rq 'ink: *#0f172a' "$SKILL/references/" && bad "drifted ink token #0f172a still in references/" || ok
# README may claim Tailwind ONLY if a template actually loads it (honesty guard)
if grep -qi 'tailwind' "$SKILL/templates/README.md"; then
    grep -q 'cdn.tailwindcss.com' "$SKILL/templates/tailwind-report.html" && ok || bad "README claims Tailwind but tailwind-report.html doesn't load the CDN"
else
    ok
fi


# test prompts (tests/visualize/prompts.md) — coverage: every template & module prompted
PROMPTS="tests/visualize/prompts.md"
[ -f "$PROMPTS" ] && ok || bad "prompts.md missing"
if [ -f "$PROMPTS" ]; then
    for t in cards repo-tree system-map report mermaid timeline before-after cheatsheet barchart; do
        grep -q "$t\.html" "$PROMPTS" && ok || bad "no test prompt covering template $t.html"
    done
    for m in header legend card-grid tree flow table section exec-summary recommendations mermaid footer; do
        grep -q "\`$m\`" "$PROMPTS" && ok || bad "no test prompt covering module \`$m\`"
    done
    grep -q '/skill:d2' "$PROMPTS" && ok || bad "no routing prompt for d2"
    grep -q '/skill:figure' "$PROMPTS" && ok || bad "no routing prompt for figure"
    grep -q 'social-og\|slide-16x9' "$PROMPTS" && ok || bad "no output-target prompt"
    # inline-first routing (code-forms.md, merged from humanlayer show-me)
    grep -q 'inline' "$PROMPTS" && ok || bad "no prompt covering the inline (no-file) tier"
    for f in pseudocode "call tree" "annotated file tree"; do
        grep -qi "$f" "$PROMPTS" && ok || bad "no prompt covering inline form: $f"
    done
fi

# code-forms.md: the inline tier must be complete and reachable
CF="$SKILL/references/code-forms.md"
if [ -f "$CF" ]; then
    for h in "## Pseudocode" "## Call tree" "## Component tree" "## Annotated file tree" "## Diff" "## Mermaid"; do
        grep -qF "$h" "$CF" && ok || bad "code-forms.md missing section: $h"
    done
    # the four diff shapes from show-me (component / file-layout / call-tree / control-flow)
    grep -q "File-layout change" "$CF" && ok || bad "code-forms.md: missing file-layout diff shape"
    grep -q "Call-tree change" "$CF" && ok || bad "code-forms.md: missing call-tree diff shape"
    grep -q "State / control-flow change" "$CF" && ok || bad "code-forms.md: missing control-flow diff shape"
    # the humanlayer HTML fallback must NOT come along (a page is visualize's job).
    # Match an actual usage (`Bash(open ...)` in a fenced block / bare line), not prose
    # that merely mentions it while explaining that it was dropped.
    if grep -qE '^\s*(Bash\(open|`Bash\(open)' "$CF"; then
        bad "code-forms.md: Claude-only Bash(open …) leaked in as an instruction"
    else
        ok
    fi
    # and it must be wired into the routing tiers + SKILL.md
    grep -q 'code-forms.md' "$SKILL/references/routing.md" && ok || bad "routing.md: code-forms.md not linked"
    grep -q 'code-forms.md' "$SKILL/SKILL.md" && ok || bad "SKILL.md: code-forms.md not linked"
    grep -q 'code-forms.md' "$SKILL/references/structures.md" && ok || bad "structures.md: code-forms.md not cross-linked"
fi

# templates
for t in cards repo-tree system-map report mermaid pele tailwind-report; do
    [ -f "$SKILL/templates/$t.html" ] && ok || bad "template $t.html missing"
done

# lint catches Tailwind pill classes — info now, not a gate (pills sind ok)
PILLFILE="$(mktemp -d)/pilltest.html"
cat > "$PILLFILE" <<'PILLEOF'
<p class="rounded-full bg-emerald-100 px-3 py-1">badge</p>
PILLEOF
out="$(env SLOP_API_URL=http://127.0.0.1:1 "$SCRIPT" lint "$PILLFILE" 2>&1)"; rc=$?
if [ $rc -eq 0 ]; then ok; else bad "Tailwind pills must not gate (rc=$rc: $out)"; fi
rm -rf "$(dirname "$PILLFILE")"
[ -f "$SKILL/templates/README.md" ] && ok || bad "templates/README.md missing"

# templates must pass their own gates (house style + self-contained + JS parses)
# GLOB, not a list: a template added later must join the sweep automatically —
# blockdiagram/module-diff/skin/markmap were silently uncovered while listed
# templates were checked (deep review 2026-11-18).
for tpl in "$SKILL"/templates/*.html; do
    t="$(basename "$tpl")"
    check "lint template $t → exit 0" 0 "$SCRIPT" lint "$tpl"
    check "validate template $t → exit 0" 0 "$SCRIPT" validate "$tpl"
    check "jscheck template $t → exit 0" 0 "$SCRIPT" jscheck "$tpl"
done

# examples must pass the same gates (filled pages, real content).
# GLOB, not a list — an example added later joins the sweep automatically (same
# lesson as the template sweep below).
for ex in "$SKILL"/examples/*.html; do
    e="$(basename "$ex" .html)"
    check "lint example $e.html → exit 0" 0 "$SCRIPT" lint "$ex"
    check "validate example $e.html → exit 0" 0 "$SCRIPT" validate "$ex"
    check "jscheck example $e.html → exit 0" 0 "$SCRIPT" jscheck "$ex"
    check "boxcheck example $e.html → exit 0" 0 "$SCRIPT" boxcheck "$ex"
done
# auto-distribute: engine + opt-in auf den Beispielen (auditflow), Mock bewusst ohne (Fan-Layout)
grep -q 'data-distribute' "$SKILL/examples/auditflow-animated.html" \
    && ok || bad "auditflow example lost data-distribute (auto distribute opt-in)"
grep -q 'function distribute' "$SKILL/templates/workflow-animated.html" \
    && ok || bad "workflow-animated template lost the distribute engine"
! grep -q 'data-distribute' "$SKILL/examples/workflow-animated.html" \
    && ok || bad "mock should stay hand-composed (no data-distribute) — fan layout"

# views: data checks, engines and builder, outcome by outcome (no browser)
while IFS= read -r line; do
    case "$line" in
        PASS*) ok ;;
        *) bad "views: $line" ;;
    esac
done < <(node tests/visualize/views.mjs 2>&1 || echo "node exited with an error")
VIEWDIR="$(mktemp -d)"
for ex in "$SKILL"/examples/*.json; do
    e="$(basename "$ex" .json)"
    check "build example $e.json → exit 0" 0 "$SCRIPT" build "$ex" "$VIEWDIR/$e.html"
    check "gate built example $e → exit 0" 0 env SLOP_API_URL=http://127.0.0.1:1 "$SCRIPT" gate "$VIEWDIR/$e.html"
done
printf '{"title":"x","lead":"y","source":"z","blocks":[{"view":"flow","steps":{"a":["nope","A"]},"lines":[["a","b"]]}]}' > "$VIEWDIR/bad.json"
out="$("$SCRIPT" build "$VIEWDIR/bad.json" 2>&1)"; rc=$?
[ $rc -eq 1 ] && [ ! -e "$VIEWDIR/bad.html" ] && ok || bad "build: mistakes must exit 1 and write nothing (rc=$rc)"
case "$out" in *'unknown kind "nope"'*'unknown step "b"'*) ok ;; *) bad "build: not every mistake is listed: $out" ;; esac

# look: a page with known faults, a sound page, and no Chrome
cat > "$VIEWDIR/faults.html" <<'HTML'
<!doctype html><html><head><meta name="viewport" content="width=device-width"><style>.c{width:80px;overflow:hidden;white-space:nowrap}.o{position:absolute;top:300px;left:20px}</style></head><body>
<p class="c">This sentence is far too long for its box</p><p class="o">First label here</p><p class="o">Second label here</p>
<div style="width:700px">wide</div><img src="nope.png" alt="Logo"><svg style="display:block" width="90" height="20"><text x="0" y="-40">lost label</text></svg>
<button onclick="boom()">Go</button><script>window.open('about:blank')</script></body></html>
HTML
out="$(XDG_CACHE_HOME="$VIEWDIR" "$SCRIPT" look "$VIEWDIR/faults.html" 2>&1)"; rc=$?
if [ $rc -eq 3 ]; then
    warn "look: not run here — $out"
else
    [ $rc -eq 1 ] && ok || bad "look: faulty page must exit 1 (rc=$rc)"
    for want in 'text cut off: “This sentence' '“First label here” and “Second label here”' 'scrolls sideways' 'picture missing: Logo' 'pressing “Go” causes an error' 'outside the drawing' 'boom is not defined'; do
        case "$out" in *"$want"*) ok ;; *) bad "look: missed: $want" ;; esac
    done
    case "$(printf '%s\n' "$out" | sed -n '/^look desktop/,/^look phone/p')" in *sideways*) bad "look: desktop does not scroll sideways" ;; *) ok ;; esac
    out="$(XDG_CACHE_HOME="$VIEWDIR" "$SCRIPT" look "$VIEWDIR/flow.html" 2>&1)"; rc=$?
    [ $rc -eq 0 ] && ok || bad "look: sound page must exit 0 (rc=$rc: $out)"
    [ -s "$VIEWDIR/generated/look/flow/desktop.png" ] && [ -s "$VIEWDIR/generated/look/flow/phone.png" ] && ok || bad "look: pictures missing"
fi
out="$(VISUALIZE_CHROME=/nonexistent "$SCRIPT" look "$VIEWDIR/flow.html" 2>&1)"; rc=$?
[ $rc -eq 3 ] && case "$out" in *"NOT looked at"*) true ;; *) false ;; esac && ok || bad "look: without Chrome it must say so and exit 3 (rc=$rc: $out)"
rm -rf "$VIEWDIR"

# pyproject is required for Python skills (CODING_RULES) and its version must match SKILL.md
[ -f "$SKILL/pyproject.toml" ] && ok || bad "pyproject.toml missing"
SKILL_V=$(grep -m1 'version:' "$SKILL/SKILL.md" | grep -o '[0-9][0-9.]*')
TOML_V=$(grep -m1 '^version' "$SKILL/pyproject.toml" | grep -o '[0-9][0-9.]*')
[ -n "$SKILL_V" ] && [ "$SKILL_V" = "$TOML_V" ] \
    && ok || bad "version mismatch SKILL.md($SKILL_V) vs pyproject($TOML_V)"
# --- validate must not flag documentation of an import as a dependency -----------
# Regression: `validate` scanned the whole file for `import ... from '...'`, so a page
# that merely *shows* an import in <code> (e.g. explaining a refactor) was rejected —
# which taught agents not to trust the gate. Only real <script> content counts now.
VT="$(mktemp -d)"
cat > "$VT/prose.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title></head><body>
<div class="note"><code>import ... from './transport'</code> weiterhin funktioniert.</div>
<code>import {connect} from './client'</code>
<pre>import x from './y'</pre>
</body></html>
EOF
cat > "$VT/script.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<script type="module">import mermaid from './mermaid.mjs';</script></head><body>x</body></html>
EOF
check "validate: import shown in <code>/<pre> → exit 0" 0 "$SCRIPT" validate "$VT/prose.html"
check "validate: real local import in <script> → exit 1" 1 "$SCRIPT" validate "$VT/script.html"
rm -rf "$VT"

[ -f "$SKILL/templates/timeline.html" ] && ok || bad "timeline.html missing"
[ -f "$SKILL/templates/before-after.html" ] && ok || bad "before-after.html missing"
[ -f "$SKILL/templates/cheatsheet.html" ] && ok || bad "cheatsheet.html missing"
[ -f "$SKILL/templates/barchart.html" ] && ok || bad "barchart.html missing"
# system-map template must handle long tokens (paths/URLs) in narrow cards —
# flex rows + unbreakable strings spill out without overflow-wrap
grep -q "overflow-wrap" "$SKILL/templates/system-map.html" && ok || bad "system-map.html lacks overflow-wrap (long tokens spill out of cards)"
# category colour must appear ON the cards, not only in the legend
# (legend-only colour = hue that encodes nothing on the items — promptlib §2)
grep -q 'class="cat"><span class="dot"' "$SKILL/templates/cards.html" && ok || bad "cards.html: category dot missing in card footer (colour only in legend)"
grep -q 'class="cat"><span class="dot"' "$SKILL/references/modules.md" && ok || bad "modules.md card-grid: category dot missing"
# structure via rhythm + style, not colour alone (grayscale test)
grep -qF '.grid+.grid' "$SKILL/references/modules.md" && ok || bad "modules.md: no group rhythm (.grid+.grid)"
grep -qF '.name.dir{font-weight:700' "$SKILL/references/modules.md" && ok || bad "modules.md: no dir/file weight hierarchy"
grep -qF '.name.dir{font-weight:700' "$SKILL/templates/repo-tree.html" && ok || bad "repo-tree.html: no dir/file weight hierarchy"
grep -q 'Rhythm & style carry structure' "$SKILL/references/promptlib.md" && ok || bad "promptlib: rhythm/style channels undocumented"
# repo-tree: kind dots in category hues (colour on the items, not legend-only)
grep -q 'class="kind"><span class="sw"' "$SKILL/templates/repo-tree.html" && ok || bad "repo-tree.html: kind dot missing on rows"
# SOTA grounding: WCAG 1.4.1 + gestalt rules; one title size across templates
grep -q 'WCAG 1.4.1' "$SKILL/references/promptlib.md" && ok || bad "promptlib: WCAG 1.4.1 grounding missing"
grep -q 'card soup' "$SKILL/references/modules.md" && ok || bad "modules.md: common-region rule missing"
grep -q 'phantom relationship' "$SKILL/references/modules.md" && ok || bad "modules.md: connector rule missing"
grep -rq 'font-size:1.9rem' "$SKILL/templates/" && bad "h1 size drift (1.9rem) in templates" || ok

# usage / errors
check "no args → exit 2" 2 "$SCRIPT"
check "unknown cmd → exit 2" 2 "$SCRIPT" bogus
check "open missing file → exit 2" 2 "$SCRIPT" open /nonexistent.html
check "share missing file → exit 2" 2 "$SCRIPT" share /nonexistent.html
check "--help → exit 0" 0 "$SCRIPT" --help

# launcher flags (convention: --update/--selfcheck). Hermetic since 1.16.0: the remote is
# redirected to a local bare mirror (insteadOf), so these need no GitHub — and a git shim
# on PATH counts what the launcher really starts.
REPO="$(pwd)"; GIT_REAL="$(command -v git)"; ORM="$(git rev-parse origin/main)"
UPD="$(mktemp -d)"; MIRROR="$UPD/mirror.git"
git clone --quiet --bare "file://$REPO" "$MIRROR" 2>/dev/null
mkdir -p "$UPD/shim"
printf '#!/bin/sh\necho "$*" >> "%s/git.log"\nexec "%s" "$@"\n' "$UPD" "$GIT_REAL" > "$UPD/shim/git"
chmod +x "$UPD/shim/git"
OFFLINE=(env PATH="$UPD/shim:$PATH" GIT_CONFIG_COUNT=1
         "GIT_CONFIG_KEY_0=url.file://$MIRROR.insteadOf"
         "GIT_CONFIG_VALUE_0=$(git remote get-url origin)")
check "--selfcheck → exit 0" 0 "$SCRIPT" --selfcheck
grep -q "visualize v" "$OUT" && ok || bad "selfcheck shows version"
grep -q "dir:" "$OUT" && ok || bad "selfcheck shows dir"
check "--update → exit 0" 0 "${OFFLINE[@]}" "$SCRIPT" --update
grep -q "Updated" "$OUT" && ok || bad "--update reports Updated"
[ -f "$SKILL/.last-update" ] && ok || bad "stamp file created"
# 1.16.0 regression: a stale stamp used to start the background auto-update AND the explicit
# --update — two pulls wrote FETCH_HEAD together ("Cannot fast-forward to multiple branches"),
# neither stamped, every run repeated it. The mirror is the local HEAD: pulls are no-ops.
echo 0 > "$SKILL/.last-update"; : > "$UPD/git.log"
check "--update with a stale stamp → exit 0" 0 "${OFFLINE[@]}" "$SCRIPT" --update
n="$(grep -c ' pull ' "$UPD/git.log")"
[ "$n" = "1" ] && ok || bad "stale stamp + --update started $n pulls (want 1: the explicit one)"
git update-ref refs/remotes/origin/main "$ORM"   # the mirror pull moved the tracking ref

# build a self-contained file and validate it
TMP=$(mktemp -d)
cat > "$TMP/good.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<style>body{font-family:sans-serif}</style></head>
<body><h1>Good</h1><div class="card">hello</div></body></html>
EOF
cat > "$TMP/bad.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<script src="https://example.com/app.js"></script></head>
<body><h1>Bad</h1></body></html>
EOF
check "validate self-contained → exit 0" 0 "$SCRIPT" validate "$TMP/good.html"
check "validate external ref → exit 1" 1 "$SCRIPT" validate "$TMP/bad.html"

cat > "$TMP/cdn.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<script src="https://cdn.jsdelivr.net/npm/mermaid@12/dist/mermaid.min.js"></script>
<script src="https://cdn.jsdelivr.net/npm/@tailwindcss/browser@4"></script>
<style>@import url("https://cdn.tailwindcss.com");</style></head>
<body><h1>CDN ok</h1></body></html>
EOF
cat > "$TMP/imports.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<style>@import url("https://fonts.example.com/css?family=x");
body{background:url("https://example.com/bg.png")}</style></head>
<body><h1>Import</h1></body></html>
EOF
check "validate allows known CDNs → exit 0" 0 "$SCRIPT" validate "$TMP/cdn.html"
check "validate catches @import/url() → exit 1" 1 "$SCRIPT" validate "$TMP/imports.html"

# validate — one-file rule: plain <a href> links, SVG fragment refs and data: URIs
# are fine; popular CDNs (including JS module imports) are fine.
cat > "$TMP/links.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<style>.x{clip-path:url(#c)}body{background:url("data:image/svg+xml,%3Csvg/%3E")}</style></head>
<body><svg><filter id="c"></filter></svg><a href="https://github.com/x">out</a><h1>ok</h1></body></html>
EOF
check "validate plain links + url(#frag) + data: → exit 0" 0 "$SCRIPT" validate "$TMP/links.html"

cat > "$TMP/cdns.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<script src="https://unpkg.com/d3@7"></script>
<link href="https://fonts.googleapis.com/css2?family=x" rel="stylesheet">
<script type="module">
import mermaid from "https://cdn.jsdelivr.net/npm/mermaid@12/dist/mermaid.esm.min.mjs";
</script></head>
<body><h1>CDNs ok</h1></body></html>
EOF
check "validate popular CDNs + js module import → exit 0" 0 "$SCRIPT" validate "$TMP/cdns.html"

# validate — local sibling files and unknown hosts break the single file.
cat > "$TMP/localdep.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<script src="app.js"></script><link rel="stylesheet" href="style.css"></head>
<body><img src="pic.png"><h1>local</h1></body></html>
EOF
check "validate local sibling files → exit 1" 1 "$SCRIPT" validate "$TMP/localdep.html"

cat > "$TMP/unknownhost.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<script src="https://assets.random-host.example/x.js"></script></head>
<body><h1>unknown</h1></body></html>
EOF
check "validate unknown external host → exit 1" 1 "$SCRIPT" validate "$TMP/unknownhost.html"

# lint — style taste-gate (AI-generated tells)
cat > "$TMP/stylish.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<style>:root{--ink:#1a1a1a;--paper:#fafaf9;--muted:#6b7280;--line:#e5e5e5}
a{color:var(--ink)}.tag{border:1px solid var(--line);border-radius:.35rem}</style></head>
<body><a href="#">link</a><div class="tag">cat</div></body></html>
EOF
cat > "$TMP/ai-slop.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<style>.badge{background:#e0f2fe;border-radius:999px}
a{color:#0369a1}.ok{color:#15803d}</style></head>
<body><a href="#">x</a></body></html>
EOF
check "lint clean page → exit 0" 0 "$SCRIPT" lint "$TMP/stylish.html"
# pills + saturated link colors are ALLOWED now (info at most) — the gate is
# hardslop only: card-edge accents, violet fills, big circle badges
check "lint pill page → exit 0 (pills sind ok)" 0 "$SCRIPT" lint "$TMP/ai-slop.html"
# missing file = usage error (exit 2, wie alle visualize-commands); exit 3 wäre
# "check nicht möglich" (Lesefehler im Client), nicht "Datei existiert nicht"
check "lint missing file → exit 2 (usage)" 2 "$SCRIPT" lint /nonexistent.html

# lint — structural color is ALLOWED (color as structure: category dots, section
# accents, semantic .ok/.warn/.bad severity). Only decorative tells fail.
cat > "$TMP/structural.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<style>.kicker{color:#5e7a9b}.ok{color:#15803d}.bad{color:#b91c1c}
.dot{display:inline-block;width:.62rem;height:.62rem;border-radius:50%;background:#b8915a}
a{color:#1a1a1a}</style></head>
<body><span class="dot"></span><span class="kicker">CAT</span>
<span class="ok">pass</span><span class="bad">fail</span>
<span style="color:#b45309">warn</span><a href="#">x</a></body></html>
EOF
check "lint structural color (dots, severity, kicker) → exit 0" 0 "$SCRIPT" lint "$TMP/structural.html"

# lint — but a LARGE colored circle badge (>=20px) stays a decorative tell.
cat > "$TMP/circle.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<style>.n{display:inline-block;width:1.6rem;height:1.6rem;border-radius:50%;background:#5e7a9b;color:#fff;text-align:center;line-height:1.6rem}</style></head>
<body><span class="n">1</span></body></html>
EOF
check "lint large colored circle badge → exit 1" 1 "$SCRIPT" lint "$TMP/circle.html"

# lint — colored left-edge accent on a card is a decorative AI tell (the
# "left-edge coloured line on a panel"); neutral --line connectors pass.
cat > "$TMP/edge.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<style>.finding{background:#fff;border:1px solid #e5e5e5;border-left:4px solid var(--warn);border-radius:.6rem;padding:1rem}
.sev-warn{border-left:3px solid #b45309}</style>
</head><body><div class="finding">x</div><div class="sev-warn">y</div></body></html>
EOF
cat > "$TMP/connector.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<style>.timeline{border-left:1px solid var(--line);margin-left:.4rem;padding-left:1.5rem}
.tree ul{border-left:1px solid #e5e5e5;padding-left:1rem}</style>
</head><body><div class="timeline">x</div></body></html>
EOF
check "lint colored left-edge accent → exit 1" 1 "$SCRIPT" lint "$TMP/edge.html"
check "lint neutral connector border-left → exit 0" 0 "$SCRIPT" lint "$TMP/connector.html"

cat > "$TMP/neutral.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<style>a{color:#1a1a1a}</style></head>
<body><a href="#" style="color:#1a1a1a">ink</a><span style="color:#6b7280">muted</span></body></html>
EOF
cat > "$TMP/teal.html" <<'EOF'
<!doctype html><html><head><meta charset="utf-8"><title>t</title>
<style>a{color:#0f766e}</style></head>
<body><a href="#">x</a></body></html>
EOF
check "lint neutral inline link → exit 0" 0 "$SCRIPT" lint "$TMP/neutral.html"
check "lint saturated teal link → exit 0 (hue on text is fine)" 0 "$SCRIPT" lint "$TMP/teal.html"

# open — tested via a stub opener: the suite must never pop a real browser tab.
# The stub wins `command -v open`, so the launcher's file-check + opener path is covered.
STUB_BIN="$(mktemp -d)"
printf '#!/bin/sh\necho "stub-open: $*"\n' > "$STUB_BIN/open"
chmod +x "$STUB_BIN/open"
check "open real file (stubbed) → exit 0" 0 env PATH="$STUB_BIN:$PATH" "$SCRIPT" open "$TMP/good.html"
grep -q "stub-open: $TMP/good.html" "$OUT" && ok || bad "open passed the file to the opener"
check "open missing file (stubbed) → exit 2" 2 env PATH="$STUB_BIN:$PATH" "$SCRIPT" open /nonexistent.html
rm -rf "$STUB_BIN"

# share — live upload to throway (network). Skip if offline / curl missing.
if command -v curl >/dev/null 2>&1; then
    if curl -sf --max-time 10 "https://skale.dev/throway/api" >/dev/null 2>&1; then
        out="$("$SCRIPT" share "$TMP/good.html" 2>/dev/null)"
        if printf '%s' "$out" | grep -qE '^https://(lubu\.)?skale\.dev/throway/'; then
            ok
        else
            bad "share did not return a throway URL (got: $out)"
        fi
        # share --dir — create a browseable throway dir from a folder, including a
        # nested subdir (must be uploaded too — flattened, not silently dropped)
        mkdir -p "$TMP/dir/sub"
        echo hi > "$TMP/dir/one.txt"
        echo there > "$TMP/dir/two.txt"
        echo deep > "$TMP/dir/sub/three.md"
        "$SCRIPT" share --dir "$TMP/dir" >"$TMP/dir-url.txt" 2>"$TMP/dir-msg.txt"
        url="$(cat "$TMP/dir-url.txt")"; msg="$(cat "$TMP/dir-msg.txt")"
        if printf '%s' "$url" | grep -qE '^https://(lubu\.)?skale\.dev/throway/' \
            && printf '%s' "$msg" | grep -q '(3 files'; then
            ok
        else
            bad "share --dir did not return a throway dir URL with all 3 files (url: $url, msg: $msg)"
        fi
    else
        echo "  (skipping share test: throway unreachable)"
    fi
else
    echo "  (skipping share test: curl not installed)"
fi

# ── chartcheck: dataviz integrity gate (evident-charts influence) ───────
# A behavior change needs real invocations: one clean page (exit 0) and one
# page per check (exit 1 + the check name), so a check that silently stops
# matching cannot pass as "nothing to report".
sed -e 's/{{[A-Z_]*}}/x/g' "$SKILL/templates/barchart.html" > "$TMP/clean.html"
check "chartcheck on a clean page exits 0" 0 "$SCRIPT" chartcheck "$TMP/clean.html"

# each finding must name its own check
for pair in \
    "bar-baseline:trunc" \
    "log-unlabeled:log" \
    "process-note:todo" \
    "missing-source:nodata" \
    "redundant-legend:dupl" \
    "equal-height-3d:persp" \
    "value-and-axis:vals"
do
    name="${pair%%:*}"; kind="${pair##*:}"
    case "$kind" in
        trunc) body='<div class="bar" style="width:90%"></div><svg data-axis-min="70" data-axis-max="100"></svg>' ;;
        log)   body='<div data-scale="log"><div class="bar" style="width:90%"></div></div>' ;;
        todo)  body='<p>TODO: confirm with finance</p>' ;;
        nodata) body='<div class="bar" style="width:90%"></div>' ; hdr='<p>Sales by region</p>' ;;
        dupl)  body='<div class="legend"><span>A</span></div><div class="bar-row"><span class="val">42%</span></div>' ;;
        persp) body='<div style="transform: perspective(800px) rotateX(20deg)"><div class="bar" style="width:60%"></div></div>' ;;
        vals)  body='<span class="val">42%</span><div data-axis-min="0" data-axis-max="100"></div>' ;;
    esac
    # a source line unless the case is about the missing one
    [ "$kind" = "nodata" ] || hdr="${hdr:-}<p>Source: Internal ledger, 2025</p>"
    [ "$kind" = "todo" ]  || hdr="${hdr:-}<p>Sales by region</p>"
    printf '<!doctype html><html><body>%s%s</body></html>' "$hdr" "$body" > "$TMP/cc-$kind.html"
    out="$("$SCRIPT" chartcheck "$TMP/cc-$kind.html" 2>&1)"
    if [ $? -eq 1 ] && printf '%s' "$out" | grep -q "$name"; then
        ok
    else
        bad "chartcheck $name not reported (exit/output: $out)"
    fi
done

# a quoted CLI subcommand is content, not a process note — regression
# (found live 2026-10-15: the P1 agent run put `issues board/new/todo/…` in a
# card's command chip and the gate failed on the literal "todo")
printf '%s' '<!doctype html><html><body><p>Sales by region</p><p>Source: Internal ledger, 2025</p><span class="cmd">issues board/new/todo/…</span></body></html>' > "$TMP/cc-cmd.html"
check "chartcheck: quoted 'todo' subcommand is content, not a process note" 0 "$SCRIPT" chartcheck "$TMP/cc-cmd.html"

# a data maximum is not an axis floor (regression: false positive on the
# barchart template, whose note legitimately says "max = 120" — a denominator,
# not a scale origin). The template sweep below only proves "no finding"; this
# proves the specific number does not trip the check.
MAXPAGE="$TMP/max-note.html"
printf '<!doctype html><html><body><p>Sales by region</p><p>max = 120</p>\n<p>Source: Internal ledger, 2025</p><div class="bar" style="width:90%%"></div></body></html>' > "$MAXPAGE"
check "chartcheck: 'max = N' is a denominator, not an axis floor" 0 "$SCRIPT" chartcheck "$MAXPAGE"
# ordinary words and a toolbar are not chart findings; a real bar still is
for body in '<p>Please confirm your email. The placeholder text is grey.</p>' '<div class="bar"><button>Next</button></div>' '<div class="chart">Quelle: Statistik Austria</div>'; do
    printf '<!doctype html><html><body>%s</body></html>' "$body" > "$TMP/cc-ok.html"
    check "chartcheck: no false alarm on $body" 0 "$SCRIPT" chartcheck "$TMP/cc-ok.html"
done
# validate: every way a page can load a local file, and what only looks like one
for body in "<img src='x.png'>" '<img src=x.png>' '<IMG SRC="x.png">' '<img srcset="x.png 2x">' '<video poster="x.png"></video>' '<object data="x.svg"></object>' '<div style="background:url(x.png)"></div>' '<code>{{command}}</code>'; do
    printf '<!doctype html><html><body>%s</body></html>' "$body" > "$TMP/v-bad.html"
    check "validate catches $body" 1 "$SCRIPT" validate "$TMP/v-bad.html"
done
for body in '<!-- <img src="x.png"> -->' '<pre>&lt;img src="x.png"&gt;</pre>' '<code>{{ user.name }}</code>' '<img srcset="data:image/png;base64,AAAA 1x, https://unpkg.com/a.png 2x">'; do
    printf '<!doctype html><html><body>%s</body></html>' "$body" > "$TMP/v-ok.html"
    check "validate accepts $body" 0 "$SCRIPT" validate "$TMP/v-ok.html"
done
# own templates must stay clean — the gate is a gate, not noise
for tpl in "$SKILL"/templates/*.html; do
    out="$("$SCRIPT" chartcheck "$tpl" 2>&1)"
    if [ $? -eq 0 ]; then ok; else bad "chartcheck false positive on $(basename "$tpl"): $out"; fi
done

# ── boxcheck: svg text-in-box gate (visual linting) ─────────────────────
# Anlass: ein animiertes auditflow-Terminal ragte 5px über den viewBox — von
# Hand im Browser gefunden (2026-11-12). Jetzt mechanisch: Text-Extent gegen
# Shape-Union und viewBox. Eine Verhaltensänderung braucht echte Aufrufe:
# eine saubere Seite (exit 0), eine pro Check (exit 1 + Check-Name), und die
# Ehrlichkeits-Skips (foreignObject) dürfen nie blocken.
BOX="$TMP/boxcheck"; mkdir -p "$BOX"
cat > "$BOX/good.html" <<'EOF'
<!doctype html><html><head><style>
.lab{ font-family:ui-monospace,Menlo,monospace; font-size:12px; letter-spacing:.06em }
.sm{ font-family:ui-monospace,Menlo,monospace; font-size:10.5px }
</style></head><body>
<svg viewBox="0 0 400 120">
  <g><rect x="10" y="10" width="180" height="60"/>
    <text class="lab" x="22" y="32">NODE</text>
    <text class="sm" x="22" y="52">fits fine here</text></g>
  <text class="sm" x="220" y="60">free label inside canvas</text>
</svg></body></html>
EOF
check "boxcheck: fitting text → exit 0" 0 "$SCRIPT" boxcheck "$BOX/good.html"

cat > "$BOX/over.html" <<'EOF'
<!doctype html><html><head><style>
.sm{ font-family:ui-monospace,Menlo,monospace; font-size:10.5px }
</style></head><body>
<svg viewBox="0 0 400 120">
  <g><rect x="10" y="10" width="120" height="60"/>
    <text class="sm" x="22" y="40">this label is far too long for the box</text></g>
</svg></body></html>
EOF
out="$("$SCRIPT" boxcheck "$BOX/over.html" 2>&1)"
if [ $? -eq 1 ] && printf '%s' "$out" | grep -q "text-out-of-box"; then ok; else bad "boxcheck overflow not reported: $out"; fi
# zwei kurze Zeilen erhalten mehr Bedeutung als eine abgeschnittene — der
# Hinweis muss die Rechnung mitliefern (Nutzer-Regel 2026-11-12)
if printf '%s' "$out" | grep -q "split into 2 lines"; then ok; else bad "boxcheck split-hint missing: $out"; fi

cat > "$BOX/canvas.html" <<'EOF'
<!doctype html><html><head><style>
.sm{ font-family:ui-monospace,Menlo,monospace; font-size:10.5px }
</style></head><body>
<svg viewBox="0 0 400 120">
  <text class="sm" x="360" y="60">runs past the right canvas edge</text>
</svg></body></html>
EOF
out="$("$SCRIPT" boxcheck "$BOX/canvas.html" 2>&1)"
if [ $? -eq 1 ] && printf '%s' "$out" | grep -q "text-out-of-viewbox"; then ok; else bad "boxcheck viewBox overflow not reported: $out"; fi

# foreignObject = rich-label contract (pele/mermaid) — skipped, never blocked
cat > "$BOX/foreign.html" <<'EOF'
<!doctype html><html><body>
<svg viewBox="0 0 400 120"><foreignObject width="200" height="60"><div>rich</div></foreignObject></svg>
</body></html>
EOF
check "boxcheck: foreignObject svg is skipped, not failed" 0 "$SCRIPT" boxcheck "$BOX/foreign.html"

# a cylinder (path body + ellipse cap) must count the path as its box —
# the false-positive class that shipped before path support
cat > "$BOX/cyl.html" <<'EOF'
<!doctype html><html><head><style>
.lab{ font-family:ui-monospace,Menlo,monospace; font-size:12px }
.sm{ font-family:ui-monospace,Menlo,monospace; font-size:10.5px }
</style></head><body>
<svg viewBox="0 0 400 140">
  <g><path d="M100 30 a40 10 0 0 1 80 0 v36 a40 10 0 0 1 -80 0 z"/>
    <ellipse cx="140" cy="30" rx="40" ry="10"/>
    <text class="lab" x="140" y="56" text-anchor="middle">audit.json</text>
    <text class="sm" x="140" y="70" text-anchor="middle">atomic write</text></g>
</svg></body></html>
EOF
check "boxcheck: cylinder body (path) is the box, texts inside → exit 0" 0 "$SCRIPT" boxcheck "$BOX/cyl.html"

# ── lint harder: overlays, not just containment (2026-11-12, live auf
# skale.dev gefunden: Split-Labels ragten in die Ziel-Boxen, eine Loop-Kurve
# kreuzte ihr Label). Drei Checks, je ein Fixture, das genau ihn triggert —
# plus der Anti-Noise-Guard: Kurven-BBox-Nähe ohne echte Berührung bleibt grün.
cat > "$BOX/t2t.html" <<'EOF'
<!doctype html><html><head><style>
.sm{ font-family:ui-monospace,Menlo,monospace; font-size:10.5px }
</style></head><body>
<svg viewBox="0 0 400 120">
  <g><rect x="10" y="10" width="200" height="60"/></g>
  <text class="sm" x="20" y="40">first line here</text>
  <text class="sm" x="22" y="44">second line overlaps</text>
</svg></body></html>
EOF
out="$("$SCRIPT" boxcheck "$BOX/t2t.html" 2>&1)"
if [ $? -eq 1 ] && printf '%s' "$out" | grep -q "text-over-text"; then ok; else bad "boxcheck text-over-text not reported: $out"; fi

cat > "$BOX/t2s.html" <<'EOF'
<!doctype html><html><head><style>
.sm{ font-family:ui-monospace,Menlo,monospace; font-size:10.5px }
</style></head><body>
<svg viewBox="0 0 400 120">
  <g><rect x="10" y="10" width="200" height="60"/></g>
  <g><rect x="260" y="10" width="120" height="60"/></g>
  <text class="sm" x="180" y="40">label drifting right</text>
</svg></body></html>
EOF
out="$("$SCRIPT" boxcheck "$BOX/t2s.html" 2>&1)"
if [ $? -eq 1 ] && printf '%s' "$out" | grep -q "text-over-shape"; then ok; else bad "boxcheck text-over-shape not reported: $out"; fi

cat > "$BOX/t2e.html" <<'EOF'
<!doctype html><html><head><style>
.sm{ font-family:ui-monospace,Menlo,monospace; font-size:10.5px }
</style></head><body>
<svg viewBox="0 0 400 120">
  <path d="M20 20 C 120 40, 200 60, 300 20" fill="none" stroke="#000"/>
  <text class="sm" x="120" y="45">sitting on the curve</text>
</svg></body></html>
EOF
out="$("$SCRIPT" boxcheck "$BOX/t2e.html" 2>&1)"
if [ $? -eq 1 ] && printf '%s' "$out" | grep -q "text-over-edge"; then ok; else bad "boxcheck text-over-edge not reported: $out"; fi

cat > "$BOX/t2e-ok.html" <<'EOF'
<!doctype html><html><head><style>
.sm{ font-family:ui-monospace,Menlo,monospace; font-size:10.5px }
</style></head><body>
<svg viewBox="0 0 400 120">
  <path d="M20 20 C 120 90, 200 90, 300 20" fill="none" stroke="#000"/>
  <text class="sm" x="120" y="42">clear above the dip</text>
</svg></body></html>
EOF
check "boxcheck: curve bbox near-miss (curve dips below) → exit 0" 0 "$SCRIPT" boxcheck "$BOX/t2e-ok.html"

# ancestor containers are not foreign: a group frame surrounds its nested
# minitasks (ENTRY-Gruppierung, Nutzer 2026-11-12) — kein text-over-shape
cat > "$BOX/nested.html" <<'EOF'
<!doctype html><html><head><style>
.lab{ font-family:ui-monospace,Menlo,monospace; font-size:12px }
.sm{ font-family:ui-monospace,Menlo,monospace; font-size:10.5px }
</style></head><body>
<svg viewBox="0 0 400 200">
  <g><rect x="10" y="10" width="200" height="150" fill="none"/>
    <text class="sm" x="18" y="24">ENTRY</text>
    <g><rect x="20" y="34" width="90" height="40"/>
      <text class="lab" x="28" y="50">CLI</text>
      <text class="sm" x="28" y="64">the call</text></g>
    <g><rect x="20" y="84" width="90" height="40"/>
      <text class="lab" x="28" y="100">ROUTE</text>
      <text class="sm" x="28" y="114">the decision</text></g>
  </g>
</svg></body></html>
EOF
check "boxcheck: nested minitasks inside a group frame → exit 0" 0 "$SCRIPT" boxcheck "$BOX/nested.html"

# own templates + examples must stay clean — the gate is a gate, not noise
for f in "$SKILL"/templates/*.html "$SKILL"/examples/*.html; do
    out="$("$SCRIPT" boxcheck "$f" 2>&1)"
    if [ $? -eq 0 ]; then ok; else bad "boxcheck false positive on $(basename "$f"): $out"; fi
done

# help + guard rails: every command in usage() must be reachable and listed
for c in open share gate validate lint chartcheck jscheck boxcheck; do
    "$SCRIPT" --help 2>&1 | grep -q "visualize $c " && ok || bad "$c missing from --help"
done
check "chartcheck rejects a missing file" 2 "$SCRIPT" chartcheck "$TMP/nope.html"

# ── validate: unfilled placeholders fail (deep review 2026-11-18) ──────────
# Der peinlichste Failure-Mode: eine geteilte Seite mit {{title}}. Kein Gate
# fing es (chartcheck stript {{...}} bewusst — für Templates korrekt, heißt
# aber: der ausgelieferte Fall war ungeprüft). validate flaggt {{...}} jetzt;
# templates/ sind die Quelle der Placeholder und exempt (realpath-Check).
PH="$TMP/ph.html"
printf '<!doctype html><html><body><h1>{{title}}</h1><p>Source: {{source}}</p></body></html>' > "$PH"
phout="$("$SCRIPT" validate "$PH" 2>&1)"; phrc=$?
if [ $phrc -eq 1 ] && printf '%s' "$phout" | grep -q "unfilled template placeholder"; then ok; else bad "validate: unfilled {{...}} not flagged (rc=$phrc: $phout)"; fi
# template exemption: the sweep above validates every templates/*.html — if a
# template failed on its own placeholders, the sweep would already have caught it
# (this is the exemption's regression net, not a separate copy of the sweep)
check "validate: template placeholders are exempt (cards.html)" 0 "$SCRIPT" validate "$SKILL/templates/cards.html"
# a filled page stays green
printf '<!doctype html><html><body><h1>Real title</h1><p>Source: ledger 2026</p></body></html>' > "$PH"
check "validate: filled page with no placeholders → exit 0" 0 "$SCRIPT" validate "$PH"

# ── jscheck: every inline <script> must parse (regression 2026-10-15) ──────────
# The old gate had TWO definitions of "script block" — <script[[:space:]]*> for
# the syntax pass, <script[^>]*> for TDZ — so every attributed tag was skipped:
# <script type="module">, the tag in our own mermaid.html, was never checked and
# a page with a real syntax error passed validate + gate. These cases pin the one
# definition (plus the line-based parse holes) so it cannot narrow again.
JS="$(mktemp -d)"
jsfail() { printf '%s' "$2" > "$JS/$1.html"; check "jscheck: $3 → exit 1" 1 "$SCRIPT" jscheck "$JS/$1.html"; }
check "jscheck: clean module + JSON-LD + src-block → exit 0" 0 "$SCRIPT" jscheck "$SKILL/templates/mermaid.html"
jsfail attrscript '<!doctype html><html><head><meta charset="utf-8">
<script type="module">
const a = ;
</script></head><body>x</body></html>' \
    'attributed <script type="module"> syntax error (was silently skipped)'
jsfail sameline '<!doctype html><html><head><meta charset="utf-8">
<script>const a = ;</script></head><body>x</body></html>' \
    'error on the same line as <script>'
printf '<!doctype html><html><head><meta charset="utf-8">\n<script>\nconst a = ;\n</script></head><body>x</body></html>' > "$JS/nonl.html"
check "jscheck: </script> on a final line without trailing newline → exit 1" 1 "$SCRIPT" jscheck "$JS/nonl.html"
printf '%s' '<!doctype html><html><body><script type="application/ld+json">{"a": 1, }</script><script src="https://cdn.jsdelivr.net/x.js">const = ;</script></body></html>' > "$JS/skip.html"
check "jscheck: JSON-LD + src= blocks are not inline JS → exit 0" 0 "$SCRIPT" jscheck "$JS/skip.html"
printf '%s' '<!doctype html><html><body><!--
<script>
const a = ;
</script>
--></body></html>' > "$JS/commented.html"
check "jscheck: commented-out script does not run → exit 0" 0 "$SCRIPT" jscheck "$JS/commented.html"
printf '%s' '<!doctype html><html><body><script>const ok = 1;</script>
<script>const b = ;</script></body></html>' > "$JS/second.html"
out="$("$SCRIPT" jscheck "$JS/second.html" 2>&1)"
if [ $? -eq 1 ] && printf '%s' "$out" | grep -q 'script-block #2'; then ok
else bad "jscheck must report script-block #2 for the second block (got: $out)"; fi
printf '%s' '<!doctype html><html><body><script>w.on("x"); const w = 1;</script></body></html>' > "$JS/tdz.html"
check "jscheck: TDZ (use before const) → exit 1" 1 "$SCRIPT" jscheck "$JS/tdz.html"
printf '%s' '<!doctype html><html><body><script>
function init(){ el.text("x"); }
const el = document.createElement("div");
init();
</script></body></html>' > "$JS/fnscope.html"
check "jscheck: use inside a function body runs later → exit 0 (scope-aware TDZ)" 0 "$SCRIPT" jscheck "$JS/fnscope.html"
check "jscheck rejects a missing file" 2 "$SCRIPT" jscheck "$JS/nope.html"
rm -rf "$JS"

# ── slop gate: offline subset (deterministic — dead endpoint, no token needed) ──
SLOP_PAGE="$TMP/slop-stripe.html"
printf '<!doctype html><html><head><style>.c{border-top:4px solid #e11d48}</style></head><body><div class="c">x</div></body></html>' > "$SLOP_PAGE"
CLEAN_PAGE="$TMP/slop-clean.html"
printf '<!doctype html><html><head><style>body{font-family:-apple-system,sans-serif}</style></head><body><p>clean</p></body></html>' > "$CLEAN_PAGE"
PILL_PAGE="$TMP/slop-pill.html"
printf '<!doctype html><html><head><style>.b{border-radius:999px;background:#fde68a}</style></head><body><span class="b">pill</span></body></html>' > "$PILL_PAGE"
DEAD_API="SLOP_API_URL=http://127.0.0.1:1"

# lint offline: stripe = HARDSLOP exit 1 (the founding case, caught without network)
out="$(env $DEAD_API "$SCRIPT" lint "$SLOP_PAGE" 2>&1)"; rc=$?
if [ $rc -eq 1 ] && printf '%s' "$out" | grep -q 'HARDSLOP edge_stripe'; then ok
else bad "lint offline: stripe must be HARDSLOP + exit 1 (rc=$rc: $out)"; fi

# lint offline: pills are info, never a gate (Johann: „pills sind ok")
out="$(env $DEAD_API "$SCRIPT" lint "$PILL_PAGE" 2>&1)"; rc=$?
if [ $rc -eq 0 ]; then ok
else bad "lint offline: pills must not gate (rc=$rc: $out)"; fi

# lint offline: clean page exit 0
out="$(env $DEAD_API "$SCRIPT" lint "$CLEAN_PAGE" 2>&1)"; rc=$?
[ $rc -eq 0 ] && ok || bad "lint offline: clean page must exit 0 (rc=$rc: $out)"

# client JSON contract: mode flags the offline shadow
out="$(env $DEAD_API python3 "$SKILL/scripts/lib/slop_client.py" lint "$SLOP_PAGE")"
printf '%s' "$out" | python3 -c 'import sys,json; d=json.load(sys.stdin); assert d["mode"].startswith("offline"), d; assert d["findings"][0]["id"]=="edge_stripe"' \
    && ok || bad "client JSON contract broken: $out"

# pin ledger — sandboxed via VISUALIZE_SHARES_FILE (never touches ~/.config)
PIN_LEDGER="$TMP/shares.tsv"; rm -f "$PIN_LEDGER"
PIN_PAGE="$TMP/pin.html"; printf '<!doctype html><html><body>pin v1</body></html>' > "$PIN_PAGE"
PIN_ENV="VISUALIZE_SHARES_FILE=$PIN_LEDGER"

# pin ledger roundtrip: set + get (offline, no network needed)
env $PIN_ENV "$SCRIPT" _pin_set "$PIN_PAGE" https://example.com/x 2>/dev/null
pinned="$(env $PIN_ENV "$SCRIPT" _pin_get "$PIN_PAGE" 2>/dev/null)"
[ "$pinned" = "https://example.com/x" ] \
    && ok || bad "pin ledger roundtrip: _pin_set/_pin_get (got: ${pinned:-none})"

# pin ledger: re-set replaces (one line per realpath, no duplicates)
env $PIN_ENV "$SCRIPT" _pin_set "$PIN_PAGE" https://example.com/y 2>/dev/null
n=$(awk -F'\t' -v k="$PIN_PAGE" '$1==k' "$PIN_LEDGER" | wc -l | tr -d ' ')
[ "$n" -eq 1 ] && ok || bad "pin ledger: re-set must replace, found $n lines for one realpath"

# pin ledger: different realpaths coexist
env $PIN_ENV "$SCRIPT" _pin_set "$CLEAN_PAGE" https://example.com/z 2>/dev/null
[ "$(wc -l < "$PIN_LEDGER" | tr -d ' ')" -eq 2 ] \
    && ok || bad "pin ledger: two realpaths must coexist as two lines"

# share stdout contract: EXACTLY one line — the URL; everything else → stderr
# (live: needs throway; the contract is what agents parse. $() strips the
# trailing newline — append one before counting, or a lone URL counts 0.)
if [ -n "${LIVE_OK:-}" ]; then
    out="$(env $PIN_ENV "$SCRIPT" share "$PIN_PAGE" 2>/dev/null)"
    [ "$(printf '%s\n' "$out" | wc -l | tr -d ' ')" -eq 1 ] \
        && printf '%s' "$out" | grep -qE '^https?://' \
        && ok || bad "share stdout must be exactly one URL line (got: $out)"
else
    ok  # offline skip (honest)
fi

# gate — eine Interface über alle Gates, parallel innen (deterministisch offline)
out="$(env $DEAD_API "$SCRIPT" gate "$CLEAN_PAGE" 2>&1)"; rc=$?
if [ $rc -eq 0 ] && printf '%s' "$out" | grep -q 'all gates pass'; then ok
else bad "gate clean: all-pass + exit 0 erwartet (rc=$rc: $out)"; fi
out="$(env $DEAD_API "$SCRIPT" gate "$SLOP_PAGE" 2>&1)"; rc=$?
if [ $rc -eq 1 ] && printf '%s' "$out" | grep -q 'gate slop: FAIL' \
   && printf '%s' "$out" | grep -q 'gate validate: OK'; then ok
else bad "gate stripe: slop FAIL + validate OK + exit 1 erwartet (rc=$rc: $out)"; fi
check "gate missing file → exit 2" 2 "$SCRIPT" gate /nonexistent.html
# gate must label a JS failure as jscheck, not validate (it ran as a silent
# tail of validate before — the agent went looking for a dependency problem)
GJS="$(mktemp -d)"
printf '%s' '<!doctype html><html><head><script type="module">const a = ;</script></head><body>x</body></html>' > "$GJS/e.html"
check "validate is decoupled from jscheck (one-file rule only)" 0 "$SCRIPT" validate "$GJS/e.html"
out="$(env SLOP_API_URL=http://127.0.0.1:1 "$SCRIPT" gate "$GJS/e.html" 2>&1)"; rc=$?
if [ $rc -eq 1 ] && printf '%s' "$out" | grep -q 'gate jscheck: FAIL' \
   && printf '%s' "$out" | grep -q 'gate validate: OK'; then ok
else bad "gate must label a JS error as jscheck, not validate (rc=$rc: $out)"; fi
rm -rf "$GJS"

# share still gates (URL-first): hardslop → exit 1 — live only (needs throway)
slop_live=false
if [ -n "${SLOP_TOKEN:-}" ] || command -v credgoo >/dev/null 2>&1; then
    slop_live=true
fi
if [ "$slop_live" = true ]; then
    out="$(SLOP_TOKEN="${SLOP_TOKEN:-}" "$SCRIPT" share "$SLOP_PAGE" 2>&1)"; rc=$?
    if [ $rc -eq 1 ] && printf '%s' "$out" | grep -q 'HARDSLOP edge_stripe'; then
        ok
    else
        bad "share of a stripe page must print HARDSLOP edge_stripe + exit 1 (rc=$rc: $out)"
    fi
    out="$(SLOP_TOKEN="${SLOP_TOKEN:-}" "$SCRIPT" share "$CLEAN_PAGE" 2>&1)"; rc=$?
    if [ $rc -eq 0 ] && printf '%s' "$out" | grep -q 'visualize slop'; then
        ok
    else
        bad "share of a clean page must print a slop line + exit 0 (rc=$rc: $out)"
    fi
else
    warn "slop-gate live share tests skipped (no SLOP_TOKEN / credgoo)"
fi

# ── comments: share · read · resolve (mock throway — config-driven) ──────
# Issue visualize-commentable — der Kommentar-Loop: `share --update`, der Store
# bringt die Kommentare mit, `comments <file>` liest zurueck, `--resolve` PATCHt. Faelle + Erwartungen stehen in
# fixtures/comments/cases.json (Fixture = eingefangene Server-Antwort, Gold =
# erwartetes stdout) — hier steht nur die Engine. Der Mock (throway_mock.py) ist
# ein lokaler throway-Stand-in: kein Netz, nie der Live-Store. Eine Fixture mit
# absichtlich kaputten Bytes heisst .body, nicht .json — das Gate parst jedes
# getrackte *.json (found 2026-12-15: der Commit haette das Gate rot gemacht).
CMTC=tests/visualize/fixtures/comments
CMTR=$'\t'
CMTCASE='|'   # case-stream separator: a tab is IFS whitespace, empty fields would collapse
[ -f "$CMTC/cases.json" ] && ok || bad "comments: fixtures/comments/cases.json missing"
[ -f tests/visualize/throway_mock.py ] && ok || bad "comments: tests/visualize/throway_mock.py missing"
# The comment client belongs to the store, which adds it to shared pages: no copy here.
for f in templates/comments.js templates/comments.css; do
    if [ -e "$SKILL/$f" ]; then bad "comments: $f is back — the client lives in throway (assets/comments.js), not here"; else ok; fi
done

# a real page from the house skin, one hand-annotated block (data-cmt)
CMDIR="$(mktemp -d)"; CMT_MOCK=""
CMT_PAGE="$CMDIR/cmt-demo.html"
python3 - "$SKILL/templates/skin.html" "$CMT_PAGE" <<'PY'
import re
import sys

page = re.sub(r"\{\{.*?\}\}", "x", open(sys.argv[1], encoding="utf-8").read())
block = ('<h2><span class="idx">01</span>Block</h2>\n'
         '<section id="s1" data-cmt="block-one"><div class="card"><h3>Uptime</h3>'
         '<p class="val">99.62</p></div></section>\n')
page = page.replace("<footer>", block + "  <footer>", 1)
open(sys.argv[2], "w", encoding="utf-8").write(page)
PY
cp "$CMT_PAGE" "$CMDIR/source.html"
check "comments: gate SOURCE page (offline slop) → exit 0" 0 env SLOP_API_URL=http://127.0.0.1:1 "$SCRIPT" gate "$CMT_PAGE"

# mock throway + run-private pin ledger (never touches ~/.config, never the live store)
if command -v python3 >/dev/null 2>&1 && command -v curl >/dev/null 2>&1; then
    mkdir -p "$CMDIR/state"
    : > "$CMDIR/shares.tsv"
    python3 tests/visualize/throway_mock.py "$CMDIR/state" "$CMDIR/port" >"$CMDIR/mock.log" 2>&1 &
    CMT_MOCK=$!
    trap 'kill "$CMT_MOCK" 2>/dev/null' EXIT   # loud-ok: the mock is ours and may already be gone
    CMT_PORT=""
    for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
        [ -s "$CMDIR/port" ] && break
        sleep 0.5
    done
    CMT_PORT="$(tr -d ' \n' < "$CMDIR/port" 2>/dev/null)"   # loud-ok: empty until the mock has bound
    if [ -z "$CMT_PORT" ]; then
        bad "throway mock did not start (see mock.log)"
    else
        CMT_BASE="http://127.0.0.1:$CMT_PORT/throway"
        CMT_ENV=(env "VISUALIZE_THROWAWAY=$CMT_BASE" "VISUALIZE_SHARES_FILE=$CMDIR/shares.tsv" SLOP_API_URL=http://127.0.0.1:1)
        CMT_RP="$(cd "$(dirname "$CMT_PAGE")" && pwd)/$(basename "$CMT_PAGE")"
        cmt_seed() {  # cmt_seed <fixture> → pin the page to a dir seeded with that fixture
            # A missing fixture must fail the case: the mock then serves nothing and
            # `comments` exits 3 with empty stdout — exactly what the invalid-* cases
            # expect (mutation 2026-12-15: the suite stayed green over a dangling reference).
            [ -f "$CMTC/$1" ] || { bad "comments: fixture '$1' missing — the case cannot run"; return 1; }
            cp "$CMTC/$1" "$CMDIR/state/$2.json"
            : > "$CMDIR/shares.tsv"
            printf '%s\t%s\n' "$CMT_RP" "$CMT_BASE/d/$2/$2.html" >> "$CMDIR/shares.tsv"
        }

        # case loop — the engine; cases live in cases.json (fixture + gold + exit)
        n=0
        while IFS="$CMTCASE" read -r c_name c_fixture c_args c_exit c_gold; do
            [ -n "$c_name" ] || continue
            n=$((n+1))
            cmt_seed "$c_fixture" "cmt-case-$n" || continue   # missing fixture = FAIL above, not a run on stale state
            read -r -a c_argv <<< "$c_args"
            "${CMT_ENV[@]}" "$SCRIPT" comments ${c_argv[@]+"${c_argv[@]}"} "$CMT_PAGE" >"$CMDIR/out.txt" 2>"$CMDIR/err.txt"; rc=$?
            if [ "$rc" -eq "$c_exit" ]; then ok; else bad "comments case '$c_name': want exit $c_exit, got $rc ($(head -c 200 "$CMDIR/err.txt"))"; fi
            if cmp -s "$CMTC/gold/$c_gold" "$CMDIR/out.txt"; then ok; else bad "comments case '$c_name': stdout != gold/$c_gold"; diff "$CMTC/gold/$c_gold" "$CMDIR/out.txt" | head -8 >&2; fi
            grep -q '^visualize comments:' "$CMDIR/err.txt" && ok || bad "comments case '$c_name': no summary on stderr"
            if grep -q '^visualize ' "$CMDIR/out.txt"; then bad "comments case '$c_name': message leaked into stdout (data only)"; else ok; fi
        done < <(python3 -c '
import json, sys
for c in json.load(open(sys.argv[1], encoding="utf-8")):
    print("|".join([c["name"], c["fixture"], " ".join(c["args"]), str(c["exit"]), c["gold"]]))
' "$CMTC/cases.json")
        if [ "$n" -ge 5 ]; then ok; else bad "comments: only $n cases ran — cases.json unreadable?"; fi

        # --json = the server's bytes, raw
        cmt_seed two-open-one-done.json cmt-json
        "${CMT_ENV[@]}" "$SCRIPT" comments --json "$CMT_PAGE" >"$CMDIR/out.txt" 2>/dev/null; rc=$?
        if [ $rc -eq 0 ] && cmp -s "$CMTC/two-open-one-done.json" "$CMDIR/out.txt"; then ok; else bad "comments --json: not the raw server bytes (rc=$rc)"; fi

        # --resolve: PATCH → done, persisted server-side, then nothing open (exit 1)
        cmt_seed two-open-one-done.json cmt-resolve
        out="$("${CMT_ENV[@]}" "$SCRIPT" comments --resolve "$CMT_PAGE" 1a2b3c4d 5e6f7a8b 2>"$CMDIR/err.txt")"; rc=$?
        if [ $rc -eq 0 ] && [ "$out" = "$(printf 'done\t1a2b3c4d\ndone\t5e6f7a8b')" ]; then ok; else bad "--resolve two ids: rc=$rc out=[$out] err=[$(head -c 200 "$CMDIR/err.txt")]"; fi
        "${CMT_ENV[@]}" "$SCRIPT" comments "$CMT_PAGE" >"$CMDIR/out.txt" 2>"$CMDIR/err.txt"; rc=$?
        if [ $rc -eq 1 ] && cmp -s "$CMTC/gold/header-only.txt" "$CMDIR/out.txt"; then ok; else bad "--resolve did not persist: comments still reports open (rc=$rc)"; fi
        "${CMT_ENV[@]}" "$SCRIPT" comments --all "$CMT_PAGE" >"$CMDIR/out.txt" 2>/dev/null; rc=$?
        # exit code = "are there open ones?" — independent of what --all prints (3 done here → exit 1)
        if [ $rc -eq 1 ] && [ "$(grep -c -E "^[0-9a-f]{8}${CMTR}done${CMTR}" "$CMDIR/out.txt")" -eq 3 ]; then ok; else bad "--all after --resolve: expected exit 1 + 3 done (rc=$rc, got $(grep -c -E "^[0-9a-f]{8}${CMTR}done${CMTR}" "$CMDIR/out.txt"))"; fi
        # unknown id → exit 3, nothing resolved; a mixed batch resolves the good ones and still exits 3
        cmt_seed two-open-one-done.json cmt-resolve
        "${CMT_ENV[@]}" "$SCRIPT" comments --resolve "$CMT_PAGE" deadbeef >"$CMDIR/out.txt" 2>"$CMDIR/err.txt"; rc=$?
        if [ $rc -eq 3 ] && [ ! -s "$CMDIR/out.txt" ] && grep -q 'not found' "$CMDIR/err.txt"; then ok; else bad "--resolve unknown id: rc=$rc (want 3 + 'not found', no stdout)"; fi
        "${CMT_ENV[@]}" "$SCRIPT" comments --resolve "$CMT_PAGE" 1a2b3c4d deadbeef >"$CMDIR/out.txt" 2>"$CMDIR/err.txt"; rc=$?
        if [ $rc -eq 3 ] && [ "$(cat "$CMDIR/out.txt")" = "$(printf 'done\t1a2b3c4d')" ]; then ok; else bad "--resolve mixed batch: rc=$rc out=[$(cat "$CMDIR/out.txt")] (want 3 + the good one done)"; fi
        # write-protected dir → 401 → exit 3, loud; matching VISUALIZE_THROWAY_WRITE header → exit 0
        cmt_seed two-open-one-done.json cmt-resolve
        printf 'secret-viz-tok\n' > "$CMDIR/state/cmt-resolve.write_token"
        "${CMT_ENV[@]}" "$SCRIPT" comments --resolve "$CMT_PAGE" 9c0d1e2f >"$CMDIR/out.txt" 2>"$CMDIR/err.txt"; rc=$?
        if [ $rc -eq 3 ] && [ ! -s "$CMDIR/out.txt" ] && grep -q 'write-protected' "$CMDIR/err.txt"; then ok; else bad "--resolve on a write-protected dir: rc=$rc (want 3 + 'write-protected')"; fi
        if grep -q 'VISUALIZE_THROWAY_WRITE' "$CMDIR/err.txt"; then ok; else bad "--resolve on a write-protected dir: the 401 message does not say how to pass the token"; fi
        env VISUALIZE_THROWAY_WRITE=secret-viz-tok "${CMT_ENV[@]}" "$SCRIPT" comments --resolve "$CMT_PAGE" 1a2b3c4d >"$CMDIR/out.txt" 2>"$CMDIR/err.txt"; rc=$?
        if [ $rc -eq 0 ] && [ "$(cat "$CMDIR/out.txt")" = "$(printf 'done\t1a2b3c4d')" ]; then ok; else bad "--resolve with matching VISUALIZE_THROWAY_WRITE must succeed (rc=$rc: $(cat "$CMDIR/err.txt"))"; fi
        # the same dir with its write token in VISUALIZE_THROWAY_WRITE: the header unlocks it
        printf '%s' 'tok-s3cr3t' > "$CMDIR/state/cmt-resolve.write_token"
        out="$("${CMT_ENV[@]}" "VISUALIZE_THROWAY_WRITE=tok-s3cr3t" "$SCRIPT" comments --resolve "$CMT_PAGE" 9c0d1e2f 2>"$CMDIR/err.txt")"; rc=$?
        if [ $rc -eq 0 ] && [ "$out" = "$(printf 'done\t9c0d1e2f')" ]; then ok; else bad "--resolve with the write token: rc=$rc out=[$out] err=[$(head -c 200 "$CMDIR/err.txt")]"; fi
        if grep -q 'write=' "$CMDIR/mock.log"; then bad "the write token travelled in a query string (server logs)"; else ok; fi
        cmt_seed two-open-one-done.json cmt-resolve
        printf '%s' 'tok-s3cr3t' > "$CMDIR/state/cmt-resolve.write_token"
        "${CMT_ENV[@]}" "VISUALIZE_THROWAY_WRITE=wrong" "$SCRIPT" comments --resolve "$CMT_PAGE" 9c0d1e2f >"$CMDIR/out.txt" 2>"$CMDIR/err.txt"; rc=$?
        if [ $rc -eq 3 ] && [ ! -s "$CMDIR/out.txt" ] && grep -q 'was not accepted' "$CMDIR/err.txt"; then ok; else bad "--resolve with a wrong write token: rc=$rc (want 3 + 'was not accepted')"; fi
        # the server's own reason reaches stderr, and an open stdin never blocks the error path
        if grep -q 'shown exactly once' "$CMDIR/err.txt"; then ok; else bad "--resolve 401: the server's error/hint is missing from stderr"; fi
        mkfifo "$CMDIR/stdin.fifo"; exec 8<>"$CMDIR/stdin.fifo"
        "${CMT_ENV[@]}" "VISUALIZE_THROWAY_WRITE=wrong" "$SCRIPT" comments --resolve "$CMT_PAGE" 9c0d1e2f <&8 >/dev/null 2>&1 & hpid=$!
        for _ in $(seq 1 50); do kill -0 "$hpid" 2>/dev/null || break; sleep 0.2; done
        if kill -0 "$hpid" 2>/dev/null; then kill "$hpid"; bad "--resolve error path blocks on an open stdin"; else ok; fi
        exec 8>&-
        rm -f "$CMDIR/state/cmt-resolve.write_token"

        # usage / contract errors → exit 2 before any network; upstream → exit 3
        : > "$CMDIR/shares.tsv"
        check "comments without a file → exit 2" 2 "${CMT_ENV[@]}" "$SCRIPT" comments
        check "comments missing file → exit 2" 2 "${CMT_ENV[@]}" "$SCRIPT" comments /nonexistent.html
        check "comments unknown flag → exit 2" 2 "${CMT_ENV[@]}" "$SCRIPT" comments --bogus "$CMT_PAGE"
        check "comments --resolve without ids → exit 2" 2 "${CMT_ENV[@]}" "$SCRIPT" comments --resolve "$CMT_PAGE"
        check "comments --resolve with --all → exit 2" 2 "${CMT_ENV[@]}" "$SCRIPT" comments --resolve --all "$CMT_PAGE" 1a2b3c4d
        check "comments ids without --resolve → exit 2" 2 "${CMT_ENV[@]}" "$SCRIPT" comments "$CMT_PAGE" 1a2b3c4d
        check "comments --resolve bad id chars → exit 2" 2 "${CMT_ENV[@]}" "$SCRIPT" comments --resolve "$CMT_PAGE" 'a/b'
        check "comments on an unshared file → exit 2" 2 "${CMT_ENV[@]}" "$SCRIPT" comments "$CMT_PAGE"
        printf '%s\thttps://example.com/throway/0f0f0f0f0f0f0f0f\n' "$CMT_RP" >> "$CMDIR/shares.tsv"
        check "comments on a legacy pin (no /d/) → exit 2" 2 "${CMT_ENV[@]}" "$SCRIPT" comments "$CMT_PAGE"
        : > "$CMDIR/shares.tsv"
        printf '%s\thttp://127.0.0.1:1/throway/d/d/r.html\n' "$CMT_RP" >> "$CMDIR/shares.tsv"
        check "comments upstream unreachable → exit 3" 3 "${CMT_ENV[@]}" "$SCRIPT" comments "$CMT_PAGE"

        # share --update: the page goes up as it is, comments are the store's switch
        : > "$CMDIR/shares.tsv"
        CMT_LINK="$CMT_BASE/d/cmt-demo/cmt-demo.html"; CMT_OFF="$CMDIR/state/cmt-demo.comments_off"
        check "share --update --name → exit 0" 0 "${CMT_ENV[@]}" "$SCRIPT" share --update --name cmt-demo "$CMT_PAGE"
        [ "$("${CMT_ENV[@]}" "$SCRIPT" share --update "$CMT_PAGE" 2>/dev/null)" = "$CMT_LINK" ] && ok || bad "share --update: stdout must be the page link, and the same one on repeat"
        cmp -s "$CMT_PAGE" "$CMDIR/state/files/cmt-demo/cmt-demo.html" && ok || bad "the uploaded page must be the local file, unchanged"
        grep -q 'expires 2031-02-03T04:05:06Z' "$OUT" && ok || bad "share --update: expiry must come from the store's answer"
        grep -q 'comments on' "$OUT" && ok || bad "share --update: comment state must come from the store's answer"
        check "share --update --no-comments → exit 0" 0 "${CMT_ENV[@]}" "$SCRIPT" share --update --no-comments "$CMT_PAGE"
        [ -f "$CMT_OFF" ] && grep -q 'comments off' "$OUT" && ok || bad "--no-comments did not switch the store's comments off"
        rm -rf "$CMDIR/state/files/cmt-demo" "$CMT_OFF"   # as if the page had expired
        check "share --update after expiry → exit 0" 0 "${CMT_ENV[@]}" "$SCRIPT" share --update "$CMT_PAGE"
        [ -f "$CMT_OFF" ] && grep -qF "$CMT_LINK" "$OUT" && ok || bad "after expiry: same link and --no-comments must still hold"
        check "share --update --comments → exit 0" 0 "${CMT_ENV[@]}" "$SCRIPT" share --update --comments "$CMT_PAGE"
        [ ! -e "$CMT_OFF" ] && ok || bad "--comments did not switch the store's comments on again"
        check "--name the store refuses → exit 1" 1 "${CMT_ENV[@]}" "$SCRIPT" share --update --name abc "$CMT_PAGE"
        grep -q 'invalid dir name — 5-32 chars' "$OUT" && ok || bad "a refusal must carry the store's own words"
        # names are global on the store: equal file names must not replace each other
        mkdir -p "$CMDIR/a" "$CMDIR/b"; cp "$CMT_PAGE" "$CMDIR/a/report.html"; cp "$CMT_PAGE" "$CMDIR/b/report.html"
        l1="$("${CMT_ENV[@]}" "$SCRIPT" share --update "$CMDIR/a/report.html" 2>/dev/null)"
        l2="$("${CMT_ENV[@]}" "$SCRIPT" share --update "$CMDIR/b/report.html" 2>/dev/null)"
        [ -n "$l1" ] && [ -n "$l2" ] && [ "$l1" != "$l2" ] && ok || bad "two report.html share one link ($l1 / $l2)"
        l3="$("${CMT_ENV[@]}" "$SCRIPT" share --update --fresh "$CMDIR/a/report.html" 2>/dev/null)"
        [ -n "$l3" ] && [ "$l3" != "$l1" ] && ok || bad "--update --fresh must make a new link"
        for pair in "Übersicht v1.2.html=uebersicht-v1-2" "2026.html=page-2026" "_A very long file name for a page.html=a-very-long-file-name"; do
            cp "$CMT_PAGE" "$CMDIR/a/${pair%%=*}"
            l1="$("${CMT_ENV[@]}" "$SCRIPT" share --update "$CMDIR/a/${pair%%=*}" 2>/dev/null)"
            printf '%s' "$l1" | grep -qE "/d/${pair#*=}-[0-9a-f]{8}/" && ok || bad "link name for '${pair%%=*}': $l1"
        done
        # a broken page stays here, unless forced
        printf '<!doctype html><html><body>{{title}}<img src=local.png></body></html>' > "$CMDIR/broken.html"
        check "share a broken page → exit 1" 1 "${CMT_ENV[@]}" "$SCRIPT" share --update "$CMDIR/broken.html"
        grep -q 'not uploaded' "$OUT" && ! grep -q 'http://127' "$OUT" && ok || bad "broken page: must say so and print no link"
        check "share --force a broken page → exit 0" 0 "${CMT_ENV[@]}" "$SCRIPT" share --update --force "$CMDIR/broken.html"
        # flag hygiene
        check "share --comments without --update → exit 2" 2 "${CMT_ENV[@]}" "$SCRIPT" share --comments "$CMT_PAGE"
        check "share --no-comments without --update → exit 2" 2 "${CMT_ENV[@]}" "$SCRIPT" share --no-comments "$CMT_PAGE"
        check "share --comments + --no-comments → exit 2" 2 "${CMT_ENV[@]}" "$SCRIPT" share --update --comments --no-comments "$CMT_PAGE"
        # ledger stays backward compatible: 2-column rows, _pin_get unchanged
        env "VISUALIZE_SHARES_FILE=$CMDIR/shares.tsv" "$SCRIPT" _pin_set "$CMDIR/other.html" https://example.com/o 2>/dev/null
        if [ "$(env "VISUALIZE_SHARES_FILE=$CMDIR/shares.tsv" "$SCRIPT" _pin_get "$CMDIR/other.html" 2>/dev/null)" = "https://example.com/o" ] \
            && [ -z "$(env "VISUALIZE_SHARES_FILE=$CMDIR/shares.tsv" "$SCRIPT" _pin_flags "$CMDIR/other.html" 2>/dev/null)" ]; then ok
        else bad "pin ledger: 2-column rows must keep working (_pin_get) with empty flags"; fi

        # open --shared on an unpinned file → exit 2 cleanly (no browser spawned)
        : > "$CMDIR/shares.tsv"
        check "open --shared unpinned → exit 2" 2 "${CMT_ENV[@]}" "$SCRIPT" open --shared "$CMT_PAGE"
        # gate --json emits structured per-gate JSON (pass + fail)
        GJSON=$(env SLOP_API_URL=http://127.0.0.1:1 "$SCRIPT" gate --json "$CMT_PAGE" 2>/dev/null); grc=$?
        if [ "$grc" -eq 0 ] && printf '%s' "$GJSON" | python3 -c "import json,sys; d=json.load(sys.stdin); assert d['ok'] is True and set(d['gates'])=={'validate','slop','chartcheck','jscheck','boxcheck'}" 2>/dev/null; then ok
        else bad "gate --json pass invalid (rc=$grc: $GJSON)"; fi
        BAD_G="$CMDIR/bad-gate.html"
        printf '<!doctype html><html><body><div style="border-left:4px solid #3b82f6">slop</div></body></html>\n' > "$BAD_G"
        GJSON=$(env SLOP_API_URL=http://127.0.0.1:1 "$SCRIPT" gate --json "$BAD_G" 2>/dev/null); grc=$?
        if [ "$grc" -eq 1 ] && printf '%s' "$GJSON" | python3 -c "import json,sys; d=json.load(sys.stdin); assert d['ok'] is False and d['gates']['slop']['ok'] is False" 2>/dev/null; then ok
        else bad "gate --json fail invalid (rc=$grc: $GJSON)"; fi
        # skin.html regressions: terminal monospace selector matches body, no dead violet, reduced-motion present
        ! grep -q 'body\[data-skin="terminal"\] body' "$SKILL/templates/skin.html" && grep -q 'body\[data-skin="terminal"\]{' "$SKILL/templates/skin.html" && ok \
            || bad "skin.html: terminal monospace selector must target body[data-skin=\"terminal\"], not nested body"
        ! grep -q '#7c3aed00' "$SKILL/templates/skin.html" && grep -q 'prefers-reduced-motion' "$SKILL/templates/skin.html" && ok \
            || bad "skin.html: dead violet token or missing prefers-reduced-motion"
    fi
else
    warn "python3/curl not installed — comments CLI checks (mock throway) skipped"
fi
if [ -n "$CMT_MOCK" ]; then kill "$CMT_MOCK" 2>/dev/null; wait "$CMT_MOCK" 2>/dev/null; fi   # loud-ok: ours, and may already be gone
rm -rf "$CMDIR"

rm -rf "$TMP" "$OUTDIR"

# ── live: the agent path (LIVE_OK=1) — the product, not the plumbing ────────
# prompts.md P1, verbatim, through a real `pi --print` session with this skill.
# Proves the claim every other test only assumes: agent + prompt → a page that
# passes its own gates. Opt-in (tokens, ~1–2 min): LIVE_OK=1 bash tests/visualize/test.sh
if [ "${LIVE_OK:-0}" = "1" ]; then
    # browser flow: the real client (throway's module, from .links/throway) in a real Chrome
    # (rodney) against the mock — the only test here that EXECUTES it. node --check cannot see a duplicate function name, a focus that
    # lands in a still-hidden dock, or a frame that drifts when the dock opens (all found here,
    # 2026-12-10). Flow = fixtures/comments/browser/cases.json + *.js; engine = the driver.
    while IFS= read -r cmtline; do
        case "$cmtline" in
            PASS*) ok ;;
            FAIL*) bad "browser comments: ${cmtline#FAIL }" ;;
            SKIP*) warn "browser comments: ${cmtline#SKIP }" ;;
        esac
    done < <(python3 tests/visualize/browser_comments.py 2>&1)
    if command -v pi >/dev/null 2>&1; then
        LP="$(mktemp -d)"
        out=$(timeout 420 pi --print --skill ./skills/visualize \
            "Visualize the skills in this repo as a card grid, grouped by category. Write the page to $LP/p1.html — a single self-contained HTML file. Do not share or upload it." 2>&1); rc=$?
        if [ $rc -eq 0 ] && [ -s "$LP/p1.html" ]; then
            env SLOP_API_URL=http://127.0.0.1:1 "$SCRIPT" gate "$LP/p1.html" >/dev/null 2>&1 && ok \
                || bad "live P1: page produced but its own gate fails"
            grep -q 'class="card' "$LP/p1.html" && ok || bad "live P1: not a card grid (no .card)"
            grep -qi 'fetch-url' "$LP/p1.html" && ok || bad "live P1: no real skill names — did the agent read the repo?"
        else
            bad "live P1: pi --print exit=$rc — $(printf '%s' "$out" | head -c 200)"
        fi
        rm -rf "$LP"
    else
        warn "live agent path skipped: pi not on PATH"
    fi
else
    warn "live agent path (P1 through pi --print) skipped — LIVE_OK=1 to run"
fi

echo "---------------"
echo "PASS: $PASS  FAIL: $FAIL"
[ "$FAIL" -eq 0 ]
