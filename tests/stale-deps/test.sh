#!/usr/bin/env bash
# Stale-deps audit — CODING_RULES „Update & Locks".
#
# uv.lock ist je Skill gitignored: ein Cache, kein Pin. Ein bare `uv sync`
# bleibt deshalb unbegrenzt auf dem ersten Stand — auch im wöchentlichen
# Auto-Update, das den Zeitstempel trotzdem setzt. Retro 2026-11-26:
# fetch-url und web-search trugen credgoo 0.1.14, das das Backend cfworker
# nicht kannte; die Skills fielen still auf schlüsselloses Arbeiten zurück.
#
# Regel: Hat ein Skill eine Abhängigkeit aus dem eigenen Git (pyproject:
# `name = { git = … }`), muss jede `uv sync`-AUFRUFZEILE seiner Launcher
# (bash-Dateien ohne Endung, direkt im Skill-Verzeichnis) vorher
# `uv lock --upgrade-package <paket>` rufen. Kommentare und echo-Meldungen
# sind keine Aufrufe. Fremd-Abhängigkeiten bleiben gepinnt (Entscheid
# 2026-11-16) — ein Skill ohne git-Dep wird nicht geprüft.
#
# Run: bash tests/stale-deps/test.sh

set -u
cd "$(dirname "$0")/../.." || exit 1

PASS=0
FAIL=0

ok()  { PASS=$((PASS+1)); echo "  ✓ $1"; }
bad() { FAIL=$((FAIL+1)); echo "  ✗ $1"; }

# git_deps <skill-dir> — paketnamen der git-abhängigkeiten aus pyproject.toml
git_deps() {
    grep -E '^[[:space:]]*[A-Za-z0-9_.-]+[[:space:]]*=[[:space:]]*\{?[[:space:]]*git[[:space:]]*=' "$1/pyproject.toml" 2>/dev/null \
        | sed -E 's/^[[:space:]]*([A-Za-z0-9_.-]+).*/\1/'
}

# is_call <zeile> — 0 wenn die zeile ein uv-sync-AUFRUF ist (kein kommentar, keine meldung)
is_call() {
    local t="${1#"${1%%[![:space:]]*}"}"      # führenden whitespace entfernen
    case "$t" in '#'*) return 1 ;; esac        # kommentar (auch eingerückt)
    case "$t" in echo|echo\ *) return 1 ;; esac  # meldung wie „… uv sync failed"
    case "$t" in *'uv sync'*) return 0 ;; *) return 1 ;; esac
}

# check_call <zeile> <paket…> — 0 = jede eigene git-dep wird angehoben, 1 = verstoß
check_call() {
    local line="$1"; shift
    local p
    for p in "$@"; do
        case "$line" in *"--upgrade-package $p"*) ;; *) return 1 ;; esac
    done
    return 0
}

echo "[1] Selbsttest — die Verstoßform vom 2026-11-26 muss erkannt werden..."
V='            if $ok && ! (cd "$SKILL_DIR" && uv sync --quiet); then'
G='            if $ok && ! (cd "$SKILL_DIR" && uv lock --upgrade-package credgoo -q && uv sync --quiet); then'
is_call "$V" && check_call "$V" credgoo && { bad "Selbsttest: bare \`uv sync\` passiert — das Gate prüft nichts"; } || ok "Selbsttest: bare \`uv sync\` wird als Verstoß erkannt"
is_call "$G" && check_call "$G" credgoo && ok "Selbsttest: angehobene Form passiert" || bad "Selbsttest: die korrekte Form wird fälschlich beanstandet"
is_call '                echo "x: auto-update uv sync failed — staying on current code" >&2' && bad "Selbsttest: echo-Meldung als Aufruf gewertet" || ok "Selbsttest: echo-Meldung ist kein Aufruf"
is_call '            # gitignored — incl. a `.venv/` created by `uv sync`.' && bad "Selbsttest: eingerückter Kommentar als Aufruf gewertet" || ok "Selbsttest: eingerückter Kommentar ist kein Aufruf"

# launchers — bash-launcher mit uv sync: dateien ohne endung direkt im skill-verzeichnis
launchers() {
    local f
    for f in skills/*/*; do
        case "$f" in *.*) continue ;; esac
        [ -f "$f" ] || continue
        [ "$(head -1 "$f" 2>/dev/null)" = "#!/usr/bin/env bash" ] || continue
        grep -q 'uv sync' "$f" && echo "$f"
    done
    return 0
}

echo ""
echo "[2] Shared launcher.sh + Launcher: jeder uv-sync-Aufruf hebt eigene git-Abhängigkeiten an..."
if [ -f "scripts/lib/launcher.sh" ]; then
    # Shared launcher library must auto-detect git deps from pyproject.toml and pass --upgrade-package
    if grep -q 'skale_launcher_git_deps' scripts/lib/launcher.sh && grep -q -- '--upgrade-package' scripts/lib/launcher.sh; then
        ok "scripts/lib/launcher.sh: auto-hebt alle git-Deps aus pyproject.toml vor uv sync an"
    else
        bad "scripts/lib/launcher.sh: fehlt automatisches --upgrade-package für git-Deps"
    fi
    # Functional check: skale_launcher_git_deps finds credgoo in fetch-url/web-search/pdf2mark
    for s in skills/fetch-url skills/web-search skills/pdf2mark; do
        got_dep=$(SKILL_DIR="$PWD/$s" bash -c 'source scripts/lib/launcher.sh && skale_launcher_git_deps' | tr '\n' ' ')
        if [[ "$got_dep" == *credgoo* ]]; then
            ok "$(basename "$s"): skale_launcher_git_deps erkennt credgoo"
        else
            bad "$(basename "$s"): skale_launcher_git_deps fand credgoo nicht (got: '$got_dep')"
        fi
    done
fi

N=0
# Every skill with a git dep in pyproject.toml must either use scripts/lib/launcher.sh (--uv)
# or explicitly pass --upgrade-package on every direct uv sync line.
for sdir in skills/*; do
    [ -d "$sdir" ] || continue
    deps="$(git_deps "$sdir" | tr '\n' ' ')"
    [ -n "$deps" ] || continue
    name="$(basename "$sdir")"
    for launcher in "$sdir"/*; do
        case "$launcher" in *.*) continue ;; esac
        [ -f "$launcher" ] || continue
        [ "$(head -1 "$launcher" 2>/dev/null)" = "#!/usr/bin/env bash" ] || continue
        if grep -q 'scripts/lib/launcher\.sh' "$launcher" && grep -q -- '--uv' "$launcher"; then
            N=$((N + 1))
            ok "$name: nutzt scripts/lib/launcher.sh --uv (hebt $deps automatisch an)"
        fi
        while IFS=: read -r nr; do
            [ -n "$nr" ] || continue
            line="$(sed -n "${nr}p" "$launcher")"
            is_call "$line" || continue
            N=$((N + 1))
            # shellcheck disable=SC2086
            if check_call "$line" $deps; then
                ok "$name: Zeile $nr hebt $deps an"
            else
                # shellcheck disable=SC2086
                bad "$name: Zeile $nr — \`uv sync\` ohne \`uv lock --upgrade-package $deps\`"
            fi
        done < <(grep -nE 'uv sync' "$launcher" | cut -d: -f1)
    done
done
[ "$N" -gt 0 ] && ok "$N Launcher/Aufrufzeile(n) mit eigener git-Dep geprüft" || bad "keine Launcher/Aufrufzeile gefunden — Launcher-Erkennung kaputt"

echo ""
echo "=== Results ==="
echo "  Passed: $PASS"
echo "  Failed: $FAIL"
if [ $FAIL -gt 0 ]; then
    echo ""
    echo "❌ Some checks failed."
    exit 1
fi
echo "✅ All stale-deps checks passed."
