#!/usr/bin/env bash
set -e

# Surf Skill Test Suite
# Live tests require macOS + Google Chrome with "Allow JavaScript from Apple Events" ON.

cd "$(dirname "${BASH_SOURCE[0]}")/../../skills/surf"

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

echo "=== Testing surf ==="
echo ""

# ── 1. File structure ─────────────────────────────────────────────────
echo "[1] File structure..."
assert "SKILL.md"              "[ -f SKILL.md ]"
assert "surf launcher"         "[ -f surf ]"
assert "scripts/surf.sh"       "[ -f scripts/surf.sh ]"
assert "install.sh"            "[ -f install.sh ]"
assert "install.bat"           "[ -f install.bat ]"
assert ".gitignore"            "[ -f .gitignore ]"
assert "references/commands.md" "[ -f references/commands.md ]"
echo ""

# ── 2. SKILL.md frontmatter ───────────────────────────────────────────
echo "[2] SKILL.md frontmatter..."
assert "name: surf"        "grep -q '^name: surf' SKILL.md"
assert "description"       "grep -q '^description:' SKILL.md"
assert "mentions AppleScript" "grep -qi 'applescript' SKILL.md"
assert "CLI-only note"   "grep -q 'not an MCP tool' SKILL.md"
assert "macOS-only noted"  "grep -qi 'macOS-only' SKILL.md"
echo ""

# ── 3. SKILL.md references linked ─────────────────────────────────────
echo "[3] SKILL.md references..."
assert "commands.md linked" "grep -q 'references/commands.md' SKILL.md"
echo ""

# ── 4. Command available ──────────────────────────────────────────────
echo "[4] Command available..."
assert "surf in PATH"  "command -v surf &>/dev/null"
echo ""

# ── 5. Version ────────────────────────────────────────────────────────
echo "[5] Version..."
VER=$(surf --version 2>&1 || true)
assert "has version" "[ -n '$VER' ]"
echo "  version: $VER"
echo ""

# ── 6. SKILL.md content quality ───────────────────────────────────────
echo "[6] SKILL.md content..."
assert "has Quick Start section"  "grep -q '## Quick Start' SKILL.md"
assert "has Command map section" "grep -q '## Command map' SKILL.md"
assert "has Gotchas section"  "grep -q '## Gotchas' SKILL.md"
assert "mentions setup"       "grep -q 'surf setup' SKILL.md"
assert "lists click/fill/text" "grep -q 'surf click' SKILL.md"
echo ""

# ── 7. .gitignore ─────────────────────────────────────────────────────
echo "[7] .gitignore..."
assert ".last-update" "grep -q '\.last-update' .gitignore"
assert ".env"         "grep -q '\.env' .gitignore"
echo ""

# ── 8. Launcher flags ─────────────────────────────────────────────────
echo "[8] Launcher flags..."
assert "--selfcheck works" "surf --selfcheck >/dev/null 2>&1"
assert "help works"        "surf help >/dev/null 2>&1"
assert "help <cmd> works"  "surf help text >/dev/null 2>&1"
assert "<cmd> --help works" "surf click --help >/dev/null 2>&1"
echo ""

# ── 9. Live test (macOS + Chrome + JS toggle) ─────────────────────────
echo "[9] Live browser test..."
if [ "$(uname)" != "Darwin" ]; then
    echo "  SKIP: not macOS"
elif ! command -v osascript &>/dev/null; then
    echo "  SKIP: no osascript"
else
    # cleanup helper: close the test's own tabs, matched by URL in the browser itself. Never by
    # wN.tN from an earlier listing: when tabs shift in between, that closes a user's tab.
    TAPP=$(bash -c 'source scripts/lib/engine.sh; _surf_pick_app')
    close_tabs_by_prefix() {
        osascript -e "tell application \"$TAPP\"
            repeat with w in windows
                close (every tab of w whose URL starts with \"$1\")
            end repeat
        end tell" >/dev/null 2>&1 || true
    }
    # deterministic local page — no network, no content drift (example.com
    # changed its markup in the wild and broke these asserts once)
    FIXTURE="$TMPDIR/surf-test-fixture.html"
    cat > "$FIXTURE" <<'HTML'
<!doctype html><html><head><title>Surf Fixture</title></head>
<body><h1>Fixture Head</h1><p>one</p><p>two</p></body></html>
HTML
    FIXTURE_URL="file://$FIXTURE"
    surf new "$FIXTURE_URL" >/dev/null 2>&1 && sleep 1 || true
    assert "here returns URL"        "surf here 2>/dev/null | grep -q 'surf-test-fixture'"
    assert "text h1 reads"           "[ \"\$(surf text 'h1' 2>/dev/null)\" = 'Fixture Head' ]"
    assert "count p is 2"            "[ \"\$(surf count 'p' 2>/dev/null)\" = '2' ]"
    assert "eval returns JSON-ish"   "surf eval '1+1' 2>/dev/null | grep -q '2'"
    assert "title works"             "surf title 2>/dev/null | grep -qi 'Surf Fixture'"
    # reuse: opening the same URL reuses the open tab (trailing slash normalized)
    REUSE_OUT=$(surf open "$FIXTURE_URL/" 2>&1 || true)
    assert "open reuses existing tab"   "printf '%s' "$REUSE_OUT" | grep -q '^reuse:'"
    # --new forces a fresh navigation (no reuse)
    NAV_OUT=$(surf open --new "$FIXTURE_URL" 2>&1 || true)
    assert "open --new navigates (no reuse)" "printf '%s' "$NAV_OUT" | grep -q '^ok:'"
    # prefix tier: open a deeper path, then open its prefix → reuse the deeper tab
    FIXTURE2="$TMPDIR/surf-test-fixture2.html"
    printf '<!doctype html><title>D2</title>' > "$FIXTURE2"
    surf new "file://$FIXTURE2" >/dev/null 2>&1 && sleep 1 || true
    PREFIX_OUT=$(surf open "file://$TMPDIR" 2>&1 || true)
    assert "open prefix reuses deeper tab" "printf '%s' "$PREFIX_OUT" | grep -q '^reuse:'"
    # cleanup: close all tabs this test opened — leave the user's browser as found
    close_tabs_by_prefix "file://$FIXTURE"
    close_tabs_by_prefix "file://$FIXTURE2"
    LEFT=$(surf tabs --json 2>/dev/null | python3 -c "
import sys, json
try: data = json.load(sys.stdin)
except Exception: data = []
print(sum(1 for t in data if (t.get('url') or '').startswith('file://') and 'surf-test-fixture' in t['url']))")
    assert "test tabs cleaned up"   "[ "$LEFT" = "0" ]"
fi
echo ""

# ── 10. open reuse (--new) ─────────────────────────────────────────────
echo "[10] open reuse behavior..."
assert "SKILL.md documents --new"   "grep -q -- '--new' SKILL.md"
assert "nav.sh has reuse logic"     "grep -q 'reuse:' scripts/lib/nav.sh"
assert "help open mentions reuse"   "surf help open 2>&1 | grep -qi 'reuse'"
assert "help open mentions --new"   "surf help open 2>&1 | grep -q -- '--new'"
assert "nav.sh has prefix tier"     "grep -q '_surf_find_tab_by_prefix' scripts/lib/nav.sh"
echo ""

# ── 11. AppleScript string escaping (as_str) ─────────────────────────
echo "[11] as_str escaping..."
assert "engine.sh defines as_str"   "grep -q '^as_str()' scripts/lib/engine.sh"
assert "nav open uses as_str"       "grep -q 'to \$(as_str \"\$url\")' scripts/lib/nav.sh"
assert "nav new-tab uses as_str"    "grep -q 'URL:\$(as_str \"\$u\")' scripts/lib/nav.sh"
assert "interact uses as_str"       "grep -q 'keystroke \$(as_str \"\$ks\")' scripts/lib/interact.sh"
AS_IN='say "hi"\ done'
AS_EXPECTED='"say \"hi\"\\ done"'
AS_OUT=$(bash -c 'source scripts/lib/engine.sh; as_str "$1"' _ "$AS_IN" 2>&1)
if [ "$AS_OUT" = "$AS_EXPECTED" ]; then PASS=$((PASS+1)); else
    FAIL=$((FAIL+1)); echo "  FAIL: as_str escapes quotes+backslash (got: $AS_OUT)"
fi
echo ""

# ── 11b. snapshot / @eN ref resolution + transient retry ──────────────
echo "[11b] snapshot & @eN ref resolution..."
assert "engine.sh defines _surf_sel" "grep -q '^_surf_sel()' scripts/lib/engine.sh"
assert "run_js has transient retry"  "grep -q 'sleep 0.15' scripts/lib/engine.sh"
assert "read.sh defines cmd_snapshot" "grep -q '^cmd_snapshot()' scripts/lib/read.sh"
assert "help snapshot works"         "bash scripts/surf.sh help snapshot 2>&1 | grep -q '@eN'"
SEL_REF=$(bash -c 'source scripts/lib/engine.sh; _surf_sel "@e12"')
SEL_CSS=$(bash -c 'source scripts/lib/engine.sh; _surf_sel "button.primary"')
assert "_surf_sel maps @e12 → [data-surf-ref=\"e12\"]" "[ \"\$SEL_REF\" = '[data-surf-ref=\"e12\"]' ]"
BATCH_JS=$(bash -c 'source scripts/lib/engine.sh; source scripts/lib/meta.sh; run_js(){ printf "%s" "$1"; }; cmd_batch "$1"' _ '[{"op":"click","sel":"@e5"}]' </dev/null 2>&1)
assert "batch takes steps as argument, resolves @e5" "grep -qF 'data-surf-ref' <<<\"\$BATCH_JS\" && grep -qF 'e5' <<<\"\$BATCH_JS\""
assert "_surf_sel preserves CSS selectors"             "[ \"$SEL_CSS\" = 'button.primary' ]"
# Behavior: run the generated JS in an isolated headless Chrome (throwaway profile,
# never the user's browser). Secrets must not reach the output.
CHROME_BIN="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
if [ -x "$CHROME_BIN" ]; then
    SNAP_D="$(mktemp -d)"
    for mode in "" "--json"; do
        SNAP_JS=$(bash -c 'die(){ echo "$*" >&2; exit 1; }; source scripts/lib/read.sh; run_js(){ printf "%s" "$1"; }; cmd_snapshot -i $1' _ "$mode")
        # Secrets are set via JS properties so only the snapshot output could expose them.
        cat > "$SNAP_D/t.html" <<HTML
<!doctype html><body><button>Sign in</button><input name="user" value="bob">
<input type="password" name="pw"><input name="otp" autocomplete="one-time-code"><pre id="o"></pre>
<script>document.querySelector('[name=pw]').value='SEKRET'+'PW';document.querySelector('[name=otp]').value='SEKRET'+'OTP';
document.getElementById('o').textContent=$SNAP_JS</script></body>
HTML
        SNAP_OUT=$("$CHROME_BIN" --headless=new --disable-gpu --no-first-run --user-data-dir="$SNAP_D/profile" --virtual-time-budget=2000 --dump-dom "file://$SNAP_D/t.html" 2>"$SNAP_D/err" | sed -n '/<pre/,/<\/pre>/p')
        assert "snapshot $mode lists elements with refs" "grep -q '@e1' <<<\"\$SNAP_OUT\" && grep -q 'Sign in' <<<\"\$SNAP_OUT\" && grep -q 'bob' <<<\"\$SNAP_OUT\""
        assert "snapshot $mode masks password + OTP values" "grep -q 'hidden' <<<\"\$SNAP_OUT\" && ! grep -qE 'SEKRET(PW|OTP)' <<<\"\$SNAP_OUT\""
    done
    rm -rf "$SNAP_D"
else
    echo "  SKIP: no Google Chrome for snapshot behavior test"
fi
echo ""

# ── 12. --session <name>: parallel session state ──────────────────────
echo "[12] --session parallel state..."
if [ "$(uname)" != "Darwin" ]; then
    echo "  SKIP: not macOS"
else
    S=scripts/surf.sh
    assert "--session without name errors" "! bash $S --session 2>/dev/null"
    # real behavior: two sessions pin different tabs in the user's real Chrome,
    # each pin lands in its own file, and neither touches the global target.
    # Use tabs that exist (first two from surf tabs) so the pins are real.
    PINS=$(surf tabs --json 2>/dev/null | python3 -c "
import sys, json
try: data = json.load(sys.stdin)
except Exception: data = []
for t in data[:2]:
    print('w%d.t%d' % (t['window'], t['tab']))")
    if [ "$(printf '%s\n' "$PINS" | grep -c .)" -ge 2 ]; then
        PIN1=$(printf '%s\n' "$PINS" | sed -n 1p)
        PIN2=$(printf '%s\n' "$PINS" | sed -n 2p)
        TMPHOME=$(mktemp -d)
        # baseline: no global target file
        [ -f "$HOME/.config/surf/target" ] && cp "$HOME/.config/surf/target" "$TMPHOME/global-backup"
        bash $S --session par1 select "$PIN1" >/dev/null 2>&1
        bash $S --session par2 select "$PIN2" >/dev/null 2>&1
        assert "session1 pin file exists"    "[ -s $HOME/.config/surf/target-par1 ]"
        assert "session2 pin file exists"    "[ -s $HOME/.config/surf/target-par2 ]"
        assert "pins differ (real isolation)" "! cmp -s $HOME/.config/surf/target-par1 $HOME/.config/surf/target-par2"
        assert "pin files are v2 (App|W T url)" "grep -q '^[A-Za-z][A-Za-z ]*|[0-9]' $HOME/.config/surf/target-par1"
        assert "global target untouched"      "
            if [ -f $TMPHOME/global-backup ]; then
                cmp -s $HOME/.config/surf/target $TMPHOME/global-backup
            else
                [ ! -e $HOME/.config/surf/target ]
            fi"
        # each session reads back ITS OWN pin (not the other's) — compare W T
        # after stripping the v2 app prefix ("Google Chrome|1 1 url" → "1 1")
        W1=$(sed 's/^[^|]*|//' $HOME/.config/surf/target-par1 | awk '{print $1, $2}')
        W2=$(sed 's/^[^|]*|//' $HOME/.config/surf/target-par2 | awk '{print $1, $2}')
        assert "session1 reads its own pin"   "bash $S --session par1 select show 2>/dev/null | grep -q \"^target: .*$W1\""
        assert "session2 reads its own pin"   "bash $S --session par2 select show 2>/dev/null | grep -q \"^target: .*$W2\""
        rm -f "$HOME/.config/surf/target-par1" "$HOME/.config/surf/target-par2"
        rm -rf "$TMPHOME"
    else
        echo "  SKIP: need ≥2 open tabs for pin isolation test"
    fi
fi
echo ""

# ── 13. multi-instance: attach across Chromium-family apps ──────────
echo "[13] multi-instance attach (open/find-tab across running apps)..."
assert "engine.sh defines _surf_running_apps"  "grep -q '_surf_running_apps()' scripts/lib/engine.sh"
assert "nav.sh attaches cross-app hits"        "grep -q '_surf_attach_app()' scripts/lib/nav.sh"
assert "open search loops running apps"        "grep -q '_surf_running_apps' scripts/lib/nav.sh"
assert "target.sh writes v2 app-prefixed pins"  "grep -q '%s|%s %s %s' scripts/lib/target.sh"
assert "surf.sh promotes pinned app"           "grep -q '_SURF_PICKED_APP' scripts/surf.sh"
assert "help open mentions instances"          "bash $S help open 2>&1 | grep -qi 'instance'"
if [ "$(uname)" != "Darwin" ]; then
    echo "  SKIP: not macOS"
else
    S=scripts/surf.sh
    # unit: _surf_running_apps — picked app first, SURF_APP restricts to one
    UNIT_APPS=$(bash -c 'source scripts/lib/engine.sh; APP="Google Chrome"; _surf_running_apps' 2>/dev/null | head -1)
    assert "running apps list starts with picked app" "[ \"$UNIT_APPS\" = 'Google Chrome' ]"
    UNIT_RESTRICT=$(bash -c 'source scripts/lib/engine.sh; APP="Google Chrome"; SURF_APP="Chromium" _surf_running_apps' 2>/dev/null)
    assert "SURF_APP restricts to that single app"    "[ \"$(printf '%s' "$UNIT_RESTRICT" | grep -c .)\" = 1 ] && [ \"$UNIT_RESTRICT\" = 'Chromium' ]"
    # live: pin a real tab, then read it back through the v2 format
    LIVEPIN=$(bash $S tabs --json 2>/dev/null | python3 -c "
import sys, json
try: data = json.load(sys.stdin)
except Exception: data = []
print('w%d.t%d' % (data[0]['window'], data[0]['tab']) if data else '')")
    if [ -n "$LIVEPIN" ]; then
        bash $S select "$LIVEPIN" >/dev/null 2>&1
        assert "live pin file carries app prefix" "grep -q '^[A-Za-z][A-Za-z ]*|[0-9]' $HOME/.config/surf/target"
        assert "ops resolve through v2 pin"      "bash $S here 2>/dev/null | grep -q 'http\|file'"
        bash $S select reset >/dev/null 2>&1
    else
        echo "  SKIP: no open tab for live pin test"
    fi
    # live cross-instance: only when a SECOND chromium app is already running
    # (never launches one). Then open reuses a tab living in that other app.
    OTHER=$(bash -c 'source scripts/lib/engine.sh; APP="Google Chrome"; _surf_running_apps' 2>/dev/null | grep -v '^Google Chrome$' | head -1)
    if [ -n "$OTHER" ]; then
        FIX="$TMPDIR/surf-xinst-test.html"
        printf '<!doctype html><title>XInstTest</title>' > "$FIX"
        FURL="file://$FIX"
        # Own NEW tab only: this is the user's browser. Never navigate or close a tab
        # the test did not open (this block used to load the fixture into the active
        # tab and then close it — the user's page was gone).
        OTHER_ACTIVE=$(osascript -e "tell application \"$OTHER\" to get active tab index of front window" 2>/dev/null || true)
        OTHER_NEWWIN=false   # running without a window: open one of our own
        if [ -z "$OTHER_ACTIVE" ]; then
            OTHER_NEWWIN=true
            osascript -e "tell application \"$OTHER\" to make new window" >/dev/null 2>&1 || true
        fi
        osascript -e "tell application \"$OTHER\" to tell front window to make new tab with properties {URL:\"$FURL\"}" >/dev/null 2>&1 && sleep 1
        XOUT=$(bash $S open "$FURL" 2>&1 || true)
        assert "open attaches to other instance"  "printf '%s' "$XOUT" | grep -q '^reuse:' && printf '%s' "$XOUT" | grep -q 'attached to $OTHER'"
        assert "pin names the other instance"     "grep -q '^$OTHER|' $HOME/.config/surf/target"
        assert "here reads the other instance"    "bash $S here 2>/dev/null | grep -q 'XInstTest'"
        # cleanup: close exactly the fixture tab (matched by URL), restore the active tab, reset pin
        osascript -e "tell application \"$OTHER\" to close (every tab of front window whose URL ends with \"/surf-xinst-test.html\")" >/dev/null 2>&1 || true
        if $OTHER_NEWWIN; then osascript -e "tell application \"$OTHER\" to close front window" >/dev/null 2>&1 || true; fi
        [ -n "$OTHER_ACTIVE" ] && osascript -e "tell application \"$OTHER\" to set active tab index of front window to $OTHER_ACTIVE" >/dev/null 2>&1 || true
        bash $S select reset >/dev/null 2>&1
        rm -f "$FIX"
    else
        echo "  WARN: cross-instance live test skipped — no second Chromium app running (start Chrome Beta to cover)"
    fi
fi
echo ""

# ── 14. a pin follows its tab and never falls back to another one ────
echo "[14] pin by tab id (own window, own pin file)..."
if [ "$(uname)" != "Darwin" ]; then
    echo "  SKIP: not macOS"
else
    S=scripts/surf.sh
    PAPP=""
    for a in "Google Chrome Beta" "Google Chrome"; do
        [ "$(osascript -e "application \"$a\" is running" 2>/dev/null)" = "true" ] && { PAPP="$a"; break; }
    done
    if [ -z "$PAPP" ]; then
        echo "  WARN: pin live test skipped — Chrome is not running"
    else
        PD=$(mktemp -d); PD=$(cd "$PD" && pwd -P)
        for n in a b c d; do printf '<!doctype html><title>Pin-%s</title>' "$n" > "$PD/$n.html"; done
        ps_() { SURF_APP="$PAPP" SURF_TARGET_FILE="$PD/pin" bash $S "$@" 2>&1; }
        # one own window with tabs a b c; everything below addresses it by window id
        PWIN=$(osascript -e "tell application \"$PAPP\"
            set w to make new window
            set URL of tab 1 of w to \"file://$PD/a.html\"
            tell w to make new tab with properties {URL:\"file://$PD/b.html\"}
            tell w to make new tab with properties {URL:\"file://$PD/c.html\"}
            return id of w as text
        end tell" 2>/dev/null)
        own() { osascript -e "tell application \"$PAPP\" to tell window id $PWIN to $1" 2>/dev/null || true; }
        sleep 1
        PW=$(osascript -e "tell application \"$PAPP\" to get index of window id $PWIN")
        ps_ select "w$PW.t2" >/dev/null
        assert "pin stores the tab id"               "grep -qE '^id [0-9]+ [0-9]+$' $PD/pin"
        own "set URL of tab 2 to \"file://$PD/d.html\""; sleep 1
        assert "pin follows its tab through navigation" "ps_ here | grep -q 'Pin-d'"
        own "close tab 1"
        assert "pin follows its tab when indices shift" "ps_ here | grep -q 'Pin-d'"
        # closed tab: another tab now sits at its index
        cp "$PD/pin" "$PD/pin.keep"
        own "close tab 1"
        rc=0; OUT=$(ps_ here) || rc=$?
        assert "closed tab: fails, does not read the neighbour" "[ $rc -ne 0 ] && ! printf '%s' \"\$OUT\" | grep -q 'Pin-c' && printf '%s' \"\$OUT\" | grep -q 'was closed'"
        assert "closed tab: the pin stays, so the next command fails too" "[ -s $PD/pin ] && ! ps_ title >/dev/null"
        for c in "open file://$PD/zzz.html" "reload" "close" "eval document.title='HIT'" "click body" "wait body --timeout 1" "assert absent .nope" "press a"; do
            rc=0; ps_ $c >/dev/null || rc=$?
            assert "closed tab: '${c%% *}' refuses" "[ $rc -ne 0 ]"
        done
        LEFT=$(own 'get (count of tabs as text) & URL of tab 1')
        assert "closed tab: the neighbour is untouched (is: $LEFT)" "[ \"\$LEFT\" = \"1file://$PD/c.html\" ]"
        # browser restart: ids and pid are new, the URL finds the page
        sed "1s|d.html|c.html|; 2s|.*|id 1 1|" "$PD/pin.keep" > "$PD/pin"
        assert "after a browser restart the page is found by URL" "ps_ here | grep -q 'Pin-c' && ! grep -q '^id 1 1' $PD/pin"
        sed "2s|.*|id 1 1|" "$PD/pin.keep" > "$PD/pin"
        assert "after a restart without the page: fails" "! ps_ here >/dev/null"
        assert "select of a missing tab fails"       "! ps_ select w$PW.t99 >/dev/null"
        sed "1s|^[^\|]*|Vivaldi|" "$PD/pin.keep" > "$PD/pin"
        assert "pin into another app is not used here" "! ps_ here >/dev/null"
        ps_ select reset >/dev/null
        assert "select reset clears the pin"         "[ ! -e $PD/pin ]"
        osascript -e "tell application \"$PAPP\" to close window id $PWIN" >/dev/null 2>&1 || true
        rm -rf "$PD"
    fi
fi
echo ""

echo "==============================="
echo "  PASS: $PASS   FAIL: $FAIL"
echo "==============================="
[ "$FAIL" -eq 0 ] && exit 0 || exit 1
