#!/usr/bin/env bash
set -e

# tts-prep Skill Test Suite
cd "$(dirname "${BASH_SOURCE[0]}")/../../skills/tts-prep"
SKILL_DIR="$(pwd)"

PASS=0
FAIL=0
WARN=0

assert() {
    if eval "$2"; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1))
        echo "  FAIL: $1"
    fi
}

echo "=== Testing tts-prep ==="
echo ""

# ── 1. SKILL.md frontmatter ─────────────────────────────────────────────
echo "[1] SKILL.md frontmatter..."
assert "name is tts-prep" "grep -q '^name: tts-prep$' SKILL.md"
assert "version present (under metadata — repo convention, see tests/skill-metadata)" "awk '/^metadata:/{m=1;next} m && /^  version:/{ok=1} m && /^[^ ]/{m=0} END{exit !ok}' SKILL.md"
assert "description present" "grep -q '^description:' SKILL.md"
echo ""

# ── 2. SKILL.md size budget (< 100 lines) ─────────────────────────────
echo "[2] SKILL.md size budget (< 100 lines)..."
lines=$(wc -l < SKILL.md | tr -d ' ')
[ "$lines" -le 99 ] && PASS=$((PASS + 1)) || { FAIL=$((FAIL + 1)); echo "  FAIL: SKILL.md is $lines lines (> 99)"; }
echo ""

# ── 3. No regex/clustering hardcoding ─────────────────────────────────
echo "[3] No regex/clustering in SKILL.md..."
if grep -qiE 'regex|cluster|clustering|hardcoded.*sort' SKILL.md; then
    # allowed only in negative statements ("Kein Regex", "no regex")
    if grep -qiE 'kein regex|no regex|no clustering|kein clustering|kein hardcod' SKILL.md; then
        PASS=$((PASS + 1))
    else
        FAIL=$((FAIL + 1)); echo "  FAIL: SKILL.md mentions regex/clustering without negation"
    fi
else
    PASS=$((PASS + 1))
fi
echo ""

# ── 4. References exist ───────────────────────────────────────────────
echo "[4] References exist..."
for f in references/structure.md references/tts-models.md references/hn.md; do
    [ -f "$f" ] && PASS=$((PASS + 1)) || { FAIL=$((FAIL + 1)); echo "  FAIL: missing $f"; }
done
echo ""

# ── 5. Launcher flags ─────────────────────────────────────────────────
echo "[5] Launcher flags..."
assert "--selfcheck works" "bash tts-prep --selfcheck 2>&1 | grep -q 'tts-prep v'"
assert "--help works" "bash tts-prep --help 2>&1 | grep -q 'tts-prep'"
assert "--update works" "bash tts-prep --update 2>&1 | grep -q 'Updated'"
echo ""

# ── 6. Symlink target ─────────────────────────────────────────────────
echo "[6] Launcher resolves enclosing git root..."
assert "GIT_ROOT uses .git" "grep -q 'GIT_ROOT/.git' tts-prep"
echo ""

echo ""
echo "=== Results: $PASS passed, $FAIL failed, $WARN warned ==="
[ "$FAIL" -eq 0 ] || exit 1
