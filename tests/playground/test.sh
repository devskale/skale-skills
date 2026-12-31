#!/usr/bin/env bash
# playground.sh tests — Roster-Integrität, play-Pfade, clean-Name-Guard, doctor
# (offline; Scratch-Farm über den PLAYGROUND_FARM-Seam)
set -u
cd "$(dirname "${BASH_SOURCE[0]}")/../.." || exit 1
PG="scripts/playground.sh"

# Scratch-Farm statt der echten .clones/: die Suite hing bisher an den Clones
# der jeweiligen Maschine (unslop/ponytail fehlen auf jedem frischen Checkout).
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT
export PLAYGROUND_FARM="$TMP/farm"
mk_clone() {  # mk_clone <clone> <skill> — kanonischer Skill + ein hidden-Duplikat
    mkdir -p "$PLAYGROUND_FARM/$1/skills/$2" "$PLAYGROUND_FARM/$1/.openclaw/skills/$2"
    printf -- '---\nname: %s\ndescription: "%s fixture."\n---\nBody.\n' "$2" "$2" > "$PLAYGROUND_FARM/$1/skills/$2/SKILL.md"
    printf -- '---\nname: %s\ndescription: "hidden duplicate."\n---\nBody.\n' "$2" > "$PLAYGROUND_FARM/$1/.openclaw/skills/$2/SKILL.md"
}
mk_clone unslop unslop; mk_clone ponytail ponytail; mk_clone emilkowalski-skills polarmap
# HOME auf ein leeres Verzeichnis: doctor liest sonst die echten Roster-Links der Maschine
export HOME="$TMP/home"

PASS=0; FAIL=0
assert() { if eval "$2"; then PASS=$((PASS+1)); else FAIL=$((FAIL+1)); echo "  FAIL: $1"; fi; }

echo "playground tests"
echo "----------------"

# ── Struktur ────────────────────────────────────────────────────────
assert "script exists + executable" "[ -x '$PG' ]"
bash -n "$PG" && assert "bash -n clean" true || assert "bash -n clean" false

# ── list: Farm-Einträge + Watchlist-Status ──────────────────────────
OUT="$($PG list)"
assert "list nennt das Roster" "printf '%s' \"\$OUT\" | grep -q 'Playground-Roster'"
for c in unslop ponytail emilkowalski-skills; do
    assert "list zeigt '$c'" "printf '%s' \"\$OUT\" | grep -q '▸ $c '"
done
assert "list zeigt watchlist-status" "printf '%s' \"\$OUT\" | grep -q 'watchlist: '"
assert "list zählt nur nicht-hidden SKILL.md" "printf '%s' \"\$OUT\" | grep -q '▸ ponytail — 1 SKILL.md'"

# ── play: kanonischer Skill-Pfad, keine hidden-Duplikate ────────────
P="$($PG play ponytail | grep -- '--skill')"
assert "play ponytail → skills/ponytail (nicht .openclaw)" "echo '$P' | grep -q '/ponytail/skills/ponytail/SKILL.md'"
assert "play ohne hidden-Pfad" "! echo '$P' | grep -q '/\\.openclaw/'"
"$PG" play gibt-es-nicht >/dev/null 2>&1; rc=$?
assert "play unbekannt → exit 1" "[ \$rc -eq 1 ]"
"$PG" play ../.. >/dev/null 2>&1; rc=$?
assert "play mit Pfad-Name → exit 2" "[ \$rc -eq 2 ]"

# ── clean: Name-Guard vor rm -rf (gefunden 2026-12-15) ──────────────
# '..' ist hier $TMP, '../victim' $TMP/victim — ohne Guard löscht der zweite
# Aufruf real (rm verweigert nur Pfade, die auf '..' ENDEN). '../..' plus Name
# wird hier nicht gebraucht: derselbe Fall über den Mittelpfad, aber das Ziel
# wäre das echte /tmp.
echo keep > "$TMP/keep.txt"
mkdir -p "$TMP/victim"; echo keep > "$TMP/victim/keep.txt"
OUT="$($PG clean ../victim 2>&1)"; rc=$?
assert "clean ../victim → exit 2" "[ \$rc -eq 2 ]"
assert "clean ../victim erklärt den Grund" "printf '%s' \"\$OUT\" | grep -q 'ungültiger Clone-Name'"
assert "clean ../victim lässt das Ziel unangetastet" "[ -f '$TMP/victim/keep.txt' ]"
OUT="$($PG clean .. 2>&1)"; rc=$?
assert "clean .. → exit 2" "[ \$rc -eq 2 ]"
assert "clean .. erklärt den Grund" "printf '%s' \"\$OUT\" | grep -q 'würde die Farm verlassen'"
assert "clean .. lässt das Ziel unangetastet" "[ -f '$TMP/keep.txt' ]"
assert "clean .. lässt die Farm intakt" "[ -d '$PLAYGROUND_FARM/ponytail' ]"
"$PG" clean . >/dev/null 2>&1; rc=$?
assert "clean . → exit 2" "[ \$rc -eq 2 ]"
assert "clean . lässt die Farm intakt" "[ -d '$PLAYGROUND_FARM/unslop' ]"
mk_clone throwaway demo
OUT="$($PG clean throwaway 2>&1)"; rc=$?
assert "clean <clone> → exit 0" "[ \$rc -eq 0 ]"
assert "clean entfernt genau den Clone" "[ ! -e '$PLAYGROUND_FARM/throwaway' ] && [ -d '$PLAYGROUND_FARM/ponytail' ]"
"$PG" clean throwaway >/dev/null 2>&1; rc=$?
assert "clean unbekannt → exit 1" "[ \$rc -eq 1 ]"

# ── doctor: Farm-Check gegen die Scratch-Farm ───────────────────────
D="$($PG doctor 2>&1)"; rc=$?
assert "doctor: sauber bei intakten Clones" "[ \$rc -eq 0 ] && printf '%s' \"\$D\" | grep -q 'sauber'"
mkdir -p "$PLAYGROUND_FARM/broken"
D="$($PG doctor 2>&1)"; rc=$?
assert "doctor meldet einen Clone ohne SKILL.md" "printf '%s' \"\$D\" | grep -q 'FARM: .*broken/ enthält keine SKILL.md'"
assert "doctor exitet nicht 0 bei Farm-Problemen" "[ \$rc -gt 0 ]"

echo ""
echo "=== Summary: $PASS passed, $FAIL failed ==="
[ "$FAIL" -eq 0 ]
