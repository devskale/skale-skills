#!/usr/bin/env bash
set -e

# D2 Skill Test Suite
# Validates the knowledge skill: structure, frontmatter, content, and a live
# end-to-end (sample .d2 validates + renders to SVG and ASCII). Live parts need
# the `d2` binary on PATH (`brew install d2`); they skip gracefully if absent.

cd "$(dirname "${BASH_SOURCE[0]}")/../../skills/d2"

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

echo "=== Testing d2 ==="
echo ""

# ── 1. File structure ─────────────────────────────────────────────────
echo "[1] File structure..."
assert "SKILL.md"             "[ -f SKILL.md ]"
assert "SKILL.md under 100 lines" "[ \"$(wc -l < SKILL.md | tr -d ' ')\" -le 99 ]"
assert "references/syntax.md" "[ -f references/syntax.md ]"
assert "WORKLOG.md"           "[ -f WORKLOG.md ]"
echo ""

# ── 2. SKILL.md frontmatter ───────────────────────────────────────────
echo "[2] SKILL.md frontmatter..."
assert "name: d2"        "grep -q '^name: d2' SKILL.md"
assert "description"     "grep -q '^description:' SKILL.md"
assert "license"         "grep -q '^license:' SKILL.md"
assert "version"         "grep -q 'version:' SKILL.md"
echo ""

# ── 3. SKILL.md references linked ─────────────────────────────────────
echo "[3] SKILL.md references..."
assert "syntax.md linked"  "grep -q 'references/syntax.md' SKILL.md"
echo ""

# ── 4. SKILL.md content quality ───────────────────────────────────────
echo "[4] SKILL.md content..."
assert "mentions the d2 binary"   "grep -qi 'd2 ' SKILL.md"
assert "mandates elk layout"      "grep -qi 'layout-engine: elk' SKILL.md"
assert "covers validate"          "grep -qi 'd2 validate' SKILL.md"
assert "covers ASCII self-verify" "grep -qi 'ASCII\|\.txt' SKILL.md"
assert "has a Gotchas section"    "grep -q '## Gotchas' SKILL.md"
echo ""

# ── 5. d2 binary available? ───────────────────────────────────────────
echo "[5] d2 binary..."
if command -v d2 &>/dev/null; then
    assert "d2 on PATH" "command -v d2"
    VER=$(d2 --version 2>&1 || true)
    assert "has version" "[ -n '$VER' ]"
    echo "  version: $VER"
else
    echo "  SKIP: d2 not on PATH (brew install d2) — skipping live tests"
    echo ""
    echo "==============================="
    echo "  PASS: $PASS   FAIL: $FAIL   (live: skipped)"
    echo "==============================="
    [ "$FAIL" -eq 0 ] && exit 0 || exit 1
fi
echo ""

# ── 6. Live: sample .d2 validates + renders ───────────────────────────
echo "[6] Live end-to-end (sample diagram)..."
TMP="$(mktemp -d)"
cat > "$TMP/arch.d2" <<'D2EOF'
vars: {
  d2-config: {
    layout-engine: elk
  }
}
user: { shape: person }
api: API Server
db: { shape: cylinder; style.multiple: true }
queue: { shape: queue }
user -> api: request
api -> db: query
api -> queue: enqueue
D2EOF

# validate (syntax check) — exit 0
if d2 validate "$TMP/arch.d2" >/dev/null 2>&1; then
    assert "d2 validate exits 0" "true"
else
    assert "d2 validate exits 0" "false"
fi

# render SVG (default, self-contained) — file exists & non-empty
d2 "$TMP/arch.d2" "$TMP/arch.svg" >/dev/null 2>&1
assert "renders SVG"        "[ -s \"$TMP/arch.svg\" ]"
assert "SVG is well-formed" "head -1 \"$TMP/arch.svg\" | grep -q '<svg' || head -1 \"$TMP/arch.svg\" | grep -q '<?xml'"

# render ASCII (needs ELK — set in vars) — non-empty self-verifiable output
d2 "$TMP/arch.d2" "$TMP/arch.txt" >/dev/null 2>&1
assert "renders ASCII (.txt)" "[ -s \"$TMP/arch.txt\" ]"
if [ -s "$TMP/arch.txt" ]; then
    ASCII_LINES=$(wc -l < "$TMP/arch.txt" | tr -d ' ')
    assert "ASCII render is multi-line"   "[ \"$ASCII_LINES\" -gt 3 ]"
    assert "ASCII contains a node label"   "grep -qi 'api\|user\|db' \"$TMP/arch.txt\""
fi

# fmt: format in place, then --check must be idempotent (exit 0)
d2 fmt "$TMP/arch.d2" >/dev/null 2>&1 && assert "d2 fmt formats in place" "true" || assert "d2 fmt formats in place" "false"
d2 fmt --check "$TMP/arch.d2" >/dev/null 2>&1 && assert "d2 fmt --check idempotent" "true" || assert "d2 fmt --check idempotent" "false"

rm -rf "$TMP"
echo ""

# ── 7. Recipes cookbook ─────────────────────────────────────────────
echo "[7] Recipes cookbook..."
assert "references/recipes.md"  "[ -f references/recipes.md ]"
for r in layered request-flow microservices pubsub c4-container deployment; do
    assert "recipe $r validates" "d2 validate references/recipes/$r.d2 >/dev/null 2>&1"
done
echo ""

# ── 8. Diagram types (sequence / ER / class) ──────────────────────
echo "[8] Diagram types..."
for t in sequence er.diagram class; do
    assert "type $t validates" "d2 validate references/types/$t.d2 >/dev/null 2>&1"
done
echo ""

# ── 9. Delivery polish examples ───────────────────────────────────
echo "[9] Delivery polish..."
assert "interactive.d2 validates" "d2 validate references/delivery/interactive.d2 >/dev/null 2>&1"
assert "layers.d2 validates"     "d2 validate references/delivery/layers.d2 >/dev/null 2>&1"
assert "delivery.md covers licensing"   "grep -qi 'licensing\|publishable' references/delivery.md"
assert "delivery.md covers consistency" "grep -qi 'consistency vocabulary' references/delivery.md"
echo ""

# ── 10. d2v render+verify helper ───────────────────────────────
echo "[10] d2v render+verify helper..."
if [ -x scripts/d2v ] && command -v d2 >/dev/null 2>&1; then
    V="$(mktemp -d)"
    printf 'a -> b\n' > "$V/clean.d2"
    printf 'x: { shape: note }\n' > "$V/bad.d2"
    bash scripts/d2v "$V/clean.d2" "$V/clean.svg" >/dev/null 2>&1 && rc=0 || rc=$?
    assert "d2v renders clean (exit 0 + svg)" "[ $rc -eq 0 ] && [ -s \"$V/clean.svg\" ]"
    bash scripts/d2v "$V/bad.d2"  "$V/bad.svg"  >/dev/null 2>&1 && rb=0 || rb=$?
    assert "d2v rejects compile error (exit !=0)" "[ $rb -ne 0 ]"
    out=$(bash scripts/d2v "$V/clean.d2" "$V/clean.svg" 2>/dev/null)
    assert "d2v stdout is the svg path" "[ \"$out\" = \"$V/clean.svg\" ]"
    bash scripts/d2v "$V/clean.d2" "$V/sk.svg" -- --sketch >/dev/null 2>&1 && rk=0 || rk=$?
    assert "d2v forwards -- to d2 (sketch applied)" "[ $rk -eq 0 ] && grep -q 'sketch' \"$V/sk.svg\""
    printf 'direction: right\na -> b -> c -> d -> e -> f -> g\n' > "$V/wide.d2"
    bash scripts/d2v "$V/wide.d2" "$V/wide.svg" 2>"$V/wide.err" >/dev/null && rw=0 || rw=$?
    assert "d2v warns on width-bloat" "[ $rw -eq 0 ] && grep -q '⚠' \"$V/wide.err\""
    rm -rf "$V"
else
    assert "d2v present" "[ -x scripts/d2v ]"
fi
echo ""

# ── 11. d2png helper (rsvg-convert, no Playwright) ───────────────
echo "[11] d2png helper (rsvg-convert, no Playwright)..."
if [ -x scripts/d2png ] && command -v d2 >/dev/null 2>&1; then
    V="$(mktemp -d)"
    printf 'a -> b: hi\n' > "$V/clean.d2"
    bash scripts/d2png "$V/clean.d2" "$V/out.png" >/dev/null 2>&1 && rp=0 || rp=$?
    assert "d2png produces a PNG (exit 0)" "[ $rp -eq 0 ] && [ -s \"$V/out.png\" ]"
    if [ $rp -eq 0 ]; then
        MAGIC="$(od -An -tx1 -N4 "$V/out.png" | tr -d ' ')"
        assert "d2png is a real PNG (magic bytes)" "[ \"$MAGIC\" = '89504e47' ]"
        bash scripts/d2png "$V/clean.d2" "$V/sk.png" -- --sketch >/dev/null 2>&1 && rk=0 || rk=$?
        assert "d2png forwards -- to d2 (sketch applied)" "[ $rk -eq 0 ] && [ -s \"$V/sk.png\" ]"
        bash scripts/d2png "$V/clean.d2" "$V/s1.png" --scale 1 >/dev/null 2>&1 && rs=0 || rs=$?
        assert "d2png --scale 1 produces valid PNG" "[ $rs -eq 0 ] && [ -s \"$V/s1.png\" ]"
    fi
    rm -rf "$V"
else
    assert "d2png present" "[ -x scripts/d2png ]"
fi
echo ""

# ── 12. d2fresh helper (presets + -- flag passthrough) ───────────
echo "[12] d2fresh helper..."
if [ -x scripts/d2fresh ] && command -v d2 >/dev/null 2>&1; then
    V="$(mktemp -d)"
    printf 'a -> b\n' > "$V/clean.d2"
    out=$(bash scripts/d2fresh "$V/clean.d2" "$V/fresh.svg" --preset warm -- --sketch 2>/dev/null) && rf=0 || rf=$?
    assert "d2fresh preset + -- passthrough (sketch applied)" "[ $rf -eq 0 ] && [ \"$out\" = \"$V/fresh.svg\" ] && grep -q 'sketch' \"$V/fresh.svg\""
    bash scripts/d2fresh "$V/clean.d2" --preset bogus >/dev/null 2>&1 && rb=0 || rb=$?
    assert "d2fresh rejects unknown --preset (exit 2)" "[ $rb -eq 2 ]"
    rm -rf "$V"
else
    assert "d2fresh present" "[ -x scripts/d2fresh ]"
fi
echo ""

echo "==============================="
echo "  PASS: $PASS   FAIL: $FAIL"
echo "==============================="
[ "$FAIL" -eq 0 ] && exit 0 || exit 1
