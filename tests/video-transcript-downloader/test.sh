#!/usr/bin/env bash
set -e

# Video Transcript Downloader Test Suite

cd "$(dirname "${BASH_SOURCE[0]}")/../../skills/video-transcript-downloader"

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

echo "=== Testing video-transcript-downloader ==="
echo ""

# ── 1. File structure ──────────────────────────────────────────────────
echo "[1] File structure..."
assert "SKILL.md"        "[ -f SKILL.md ]"
assert "scripts/vtd.js"  "[ -f scripts/vtd.js ]"
assert "install.sh"      "[ -f install.sh ]"
assert "vtd launcher"    "[ -f vtd ]"
assert "package.json"    "[ -f package.json ]"
assert ".gitignore"      "[ -f .gitignore ]"
echo ""

# ── 2. SKILL.md frontmatter ───────────────────────────────────────────
echo "[2] SKILL.md frontmatter..."
assert "name: video-transcript-downloader" "grep -q '^name: video-transcript-downloader' SKILL.md"
assert "description"        "grep -q '^description:' SKILL.md"
assert "version 1.x"       "grep -q 'version.*\"1\\.' SKILL.md"
assert "short commands"    "grep -q '^vtd ' SKILL.md"
echo ""

# ── 3. Launcher ───────────────────────────────────────────────────────
echo "[3] Launcher..."
assert "launcher executable" "[ -x vtd ]"
assert "launcher uses shared launcher.sh" "grep -q 'scripts/lib/launcher\.sh' vtd"
assert "launcher.sh resolves enclosing git root" "grep -q 'GIT_ROOT=' ../../scripts/lib/launcher.sh"
assert "has --selfcheck"    "grep -q '\-\-selfcheck' ../../scripts/lib/launcher.sh"
assert "has --update"       "grep -q '\-\-update' ../../scripts/lib/launcher.sh"
assert "has --install"      "grep -q '\-\-install' vtd"
assert "has BASH_SOURCE"   "grep -q 'BASH_SOURCE' vtd"
assert "no readlink -f"    "! grep -q 'readlink -f' vtd"
assert "runs node"         "grep -q 'node scripts/vtd.js' vtd"
assert "captures invoked PWD" "grep -q 'VTD_INVOKED_PWD' vtd"
echo ""

# ── 4. install.sh ─────────────────────────────────────────────────────
echo "[4] install.sh..."
assert "install executable" "[ -x install.sh ]"
assert "symlinks to .local/bin" "grep -q '.local/bin/vtd' install.sh"
assert "installs yt-dlp"   "grep -q 'install_ytdlp' vtd"
assert "installs node deps" "grep -q 'npm install --prefix' vtd"
assert "install failures are not swallowed" "! grep -Eq '(uv|npm) .*(2>|&>)/dev/null' vtd"
echo ""

# ── 5. Node code quality ─────────────────────────────────────────────
echo "[5] Node code quality..."
assert "ES module"       "grep -q '\"module\"' package.json || grep -q 'type.*module' package.json"
assert "has transcript"  "grep -q 'transcript' scripts/vtd.js"
assert "has search"      "grep -q 'cmdSearch' scripts/vtd.js"
assert "has download"    "grep -q 'cmdDownload' scripts/vtd.js"
assert "has audio"       "grep -q 'cmdAudio' scripts/vtd.js"
assert "has chapters"    "grep -q 'cmdChapters' scripts/vtd.js"
assert "has formatChapters" "grep -q 'function formatChapters' scripts/vtd.js"
assert "has --sections flag" "grep -q 'opts.sections' scripts/vtd.js"
assert "default body has no timestamps (sections gated)" "grep -q 'sections ? formatChapters' scripts/vtd.js"
assert "duration human-readable in yaml" "grep -q 'formatDurationHMS' scripts/vtd.js"
echo ""

# ── 6. .gitignore ────────────────────────────────────────────────────
echo "[6] .gitignore..."
assert "node_modules/"   "grep -q 'node_modules' .gitignore"
assert ".venv/"          "grep -q '\.venv/' .gitignore"
assert ".env"            "grep -q '\.env' .gitignore"
assert ".last-update"    "grep -q '\.last-update' .gitignore"
assert "test_output/"    "grep -q 'test_output' .gitignore"
assert "transcripts/"    "grep -q 'transcripts/' .gitignore"
echo ""

# ── 7. Command available ─────────────────────────────────────────────
echo "[7] Command available..."
assert "vtd in PATH" "command -v vtd &>/dev/null"
echo ""

# ── 8. Help output ───────────────────────────────────────────────────
echo "[8] Help output..."
vtd --help > /tmp/vtd_help.txt 2>&1
assert "mentions transcript" "grep -q 'transcript' /tmp/vtd_help.txt"
assert "mentions download"   "grep -q 'download' /tmp/vtd_help.txt"
assert "mentions audio"      "grep -q 'audio' /tmp/vtd_help.txt"
assert "mentions search"     "grep -q 'search' /tmp/vtd_help.txt"
assert "mentions chapters"   "grep -q 'chapters' /tmp/vtd_help.txt"
assert "mentions --sections" "grep -q '\-\-sections' /tmp/vtd_help.txt"
rm -f /tmp/vtd_help.txt
echo ""

# ── 9. selfcheck ─────────────────────────────────────────────────────
echo "[9] selfcheck..."
SELF=$(vtd --selfcheck 2>&1)
assert "shows version" "echo '$SELF' | grep -q 'vtd v'"
assert "shows node"    "echo '$SELF' | grep -q 'node:'"
assert "shows venv"    "echo '$SELF' | grep -q 'venv:'"
assert "venv outside repo" "echo '$SELF' | grep -q 'skale-skills/video-transcript-downloader'"
echo ""

# ── 10. Transcript (resilient) ──────────────────────────────────────
echo "[10] Live transcript..."
RESULT=$(cd /tmp && timeout 30 vtd transcript --url 'https://www.youtube.com/watch?v=dQw4w9WgXcQ' --no-file 2>&1) || true
if echo "$RESULT" | grep -q "Never gonna give you up"; then
    PASS=$((PASS + 1))
else
    echo "  WARN: no transcript (network?)"
    WARN=$((WARN + 1))
fi
echo ""

# ── 11. Dependencies ────────────────────────────────────────────────
echo "[11] Dependencies..."
VTD_CACHE_VENV="$HOME/.cache/skale-skills/video-transcript-downloader"
assert "yt-dlp installed"   "[ -x '$VTD_CACHE_VENV/bin/yt-dlp' ] || [ -x '$VTD_CACHE_VENV/Scripts/yt-dlp.exe' ] || [ -f .venv/bin/yt-dlp ] || command -v yt-dlp &>/dev/null"
assert "node package outside repo" "[ -d '$VTD_CACHE_VENV/node/node_modules/youtube-transcript-plus' ]"
# a missing package must not take the whole command down (it did: every call
# died with ERR_MODULE_NOT_FOUND after a package update wiped node_modules)
EMPTY_ENV="$(mktemp -d)"
OUT=$(VTD_ENV_DIR="$EMPTY_ENV" node scripts/vtd.js --help 2>&1); RC=$?
assert "--help works without the node package" "[ $RC -eq 0 ]"
OUT=$(VTD_ENV_DIR="$EMPTY_ENV" timeout 40 node scripts/vtd.js transcript --url 'https://www.youtube.com/watch?v=jNQXAC9IVRw' --no-file 2>&1) || true
if grep -q "ERR_MODULE_NOT_FOUND" <<<"$OUT"; then
    FAIL=$((FAIL + 1)); echo "  FAIL: missing node package crashes transcript"
elif grep -qi "elephants" <<<"$OUT"; then
    PASS=$((PASS + 1))
else
    WARN=$((WARN + 1)); echo "  WARN: yt-dlp fallback not verified (network?)"
fi
rm -rf "$EMPTY_ENV"
assert "launcher exports VTD_ENV_DIR" "grep -q 'export VTD_ENV_DIR' vtd"
echo ""

# ── 12. Cookies / age-restricted support ─────────────────────────────
echo "[12] Cookies / age-restricted support..."
# cookieArgs semantics via the REAL CLI: isolated HOME with a config (as if
# `vtd cookies set chrome "Profile 2"` had run), VTD_DEBUG=1, bogus URL (dies
# fast, but the cookie resolution debug line prints first). Default is OFF:
# without the flag no cookies are ever extracted — a stored profile must not
# silently attach the user's browser identity to every download.
COOKIE_HOME="$(mktemp -d)"
mkdir -p "$COOKIE_HOME/.config/vtd-skill"
printf '{"browser":"chrome","profile":"Profile 2"}' > "$COOKIE_HOME/.config/vtd-skill/config.json"
VTD="$(command -v vtd || echo vtd)"
VTD_NOOP_URL='https://example.com/none'
NOFLAG=$(HOME="$COOKIE_HOME" VTD_DEBUG=1 "$VTD" transcript --url "$VTD_NOOP_URL" --no-file 2>&1 | grep -c 'cookies (config)' || true)
assert "no flag -> NO cookie resolution (default off, even with config)" "[ "$NOFLAG" -eq 0 ]"
WITHFLAG=$(HOME="$COOKIE_HOME" VTD_DEBUG=1 "$VTD" transcript --url "$VTD_NOOP_URL" --no-file --cookies 2>&1 | grep -c 'cookies (config): chrome:Profile 2' || true)
assert "--cookies -> reads config (chrome:Profile 2)" "[ "$WITHFLAG" -ge 1 ]"
WITHFALSE=$(HOME="$COOKIE_HOME" VTD_DEBUG=1 "$VTD" transcript --url "$VTD_NOOP_URL" --no-file --cookies false 2>&1 | grep -c 'cookies (' || true)
assert "--cookies false -> no cookies" "[ "$WITHFALSE" -eq 0 ]"
WITHINLINE=$(HOME="$COOKIE_HOME" VTD_DEBUG=1 "$VTD" transcript --url "$VTD_NOOP_URL" --no-file --cookies firefox 2>&1 | grep -c 'cookies (inline): firefox' || true)
assert "--cookies firefox -> inline spec" "[ "$WITHINLINE" -ge 1 ]"
# Identity announcement: every resolved spec is announced on stderr WITHOUT
# debug mode — the attached account must be visible in every run (user rule:
# the agent asks which account BEFORE invoking; the tool says which one it got).
ANNOUNCE_CFG=$(HOME="$COOKIE_HOME" "$VTD" transcript --url "$VTD_NOOP_URL" --no-file --cookies 2>&1 | grep -c '🔒 cookies: chrome:Profile 2 — this download runs under that browser identity' || true)
assert "--cookies announces profile loudly (no VTD_DEBUG needed)" "[ "$ANNOUNCE_CFG" -ge 1 ]"
ANNOUNCE_INLINE=$(HOME="$COOKIE_HOME" "$VTD" transcript --url "$VTD_NOOP_URL" --no-file --cookies 'chrome:Profile 5' 2>&1 | grep -c '🔒 cookies: chrome:Profile 5 — this download runs under that browser identity' || true)
assert "inline spec announces too" "[ "$ANNOUNCE_INLINE" -ge 1 ]"
ANNOUNCE_OFF=$(HOME="$COOKIE_HOME" "$VTD" transcript --url "$VTD_NOOP_URL" --no-file --cookies false 2>&1 | grep -c '🔒 cookies:' || true)
assert "no cookies -> no announcement" "[ "$ANNOUNCE_OFF" -eq 0 ]"
rm -rf "$COOKIE_HOME"
assert "has cookies subcommand"    "grep -q 'cookies set' scripts/vtd.js"
assert "has cookieArgs function"   "grep -q 'function cookieArgs' scripts/vtd.js"
assert "has loadConfig"            "grep -q 'function loadConfig' scripts/vtd.js"
assert "has saveConfig"            "grep -q 'function saveConfig' scripts/vtd.js"
assert "getVideoMeta accepts cookies" "grep -q 'getVideoMeta(url, cookieArgs' scripts/vtd.js"
assert "ytDlpSubtitlesToTemp uses cookies" "grep -q 'cookieArgs' scripts/vtd.js"
echo ""

# ── Summary ──────────────────────────────────────────────────────────
echo ""
echo "=== Results ==="
echo "  Passed: $PASS"
echo "  Failed: $FAIL"
echo "  Warned/skipped (network): $WARN"
if [ $FAIL -gt 0 ]; then
    echo ""
    echo "❌ Some tests failed."
    exit 1
else
    echo ""
    echo "✅ All $PASS tests passed!"
fi
