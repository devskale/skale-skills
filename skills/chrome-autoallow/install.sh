#!/bin/bash
# chrome-autoallow skill installer — macOS only (AppleScript + System Events).
# Puts the launcher on PATH as a SYMLINK, never a copy: a copy drifts from the
# source (2026-12-09: the installed copy carried a patch the repo lacked).
set -e
SKILL_DIR="$(cd "$(dirname "$0")" && pwd)"

echo "Installing chrome-autoallow skill..."

if [ "$(uname)" != "Darwin" ]; then
    echo "chrome-autoallow is macOS-only (AppleScript + System Events). Aborting." >&2
    exit 1
fi
[ -x /usr/bin/osascript ] || echo "Warning: /usr/bin/osascript not found — the watcher cannot run." >&2

# Runtime prerequisites of the launcher — warn, don't fail (other skills install them).
command -v npx >/dev/null 2>&1 || echo "Warning: npx not on PATH — install node, or set CHROME_DEVTOOLS_MCP_BIN." >&2
if [ ! -d "/Applications/Google Chrome.app" ] && [ ! -d "/Applications/Google Chrome Beta.app" ]; then
    echo "Warning: neither Google Chrome.app nor Google Chrome Beta.app found in /Applications." >&2
fi

BIN_DIR="$HOME/.local/bin"
SYMLINK="$BIN_DIR/chrome-autoallow"
mkdir -p "$BIN_DIR"
chmod +x "$SKILL_DIR/chrome-autoallow"

# A stale COPY (the old copy-by-hand instruction) may carry local patches —
# keep it beside the link instead of deleting it, and say so.
if [ -f "$SYMLINK" ] && [ ! -L "$SYMLINK" ]; then
    backup="$BIN_DIR/chrome-autoallow.bak-$(date +%Y%m%d-%H%M%S)"
    mv "$SYMLINK" "$backup"
    echo "  Replaced the old copy with a symlink; previous copy kept at:"
    echo "  $backup"
    echo "  (diff it against $SKILL_DIR/chrome-autoallow if it carried a local patch)"
fi
if [ -L "$SYMLINK" ] && [ "$(readlink "$SYMLINK")" != "$SKILL_DIR/chrome-autoallow" ]; then
    echo "  Re-pointing link (was → $(readlink "$SYMLINK"))"
    rm -f "$SYMLINK"
fi
if [ ! -L "$SYMLINK" ]; then
    ln -sf "$SKILL_DIR/chrome-autoallow" "$SYMLINK"
    echo "  Created symlink: $SYMLINK → $SKILL_DIR/chrome-autoallow"
fi

case ":$PATH:" in
    *":$BIN_DIR:"*) ;;
    *) echo "Warning: $BIN_DIR is not on PATH — MCP configs spawn chrome-autoallow by name." >&2 ;;
esac

date +%s > "$SKILL_DIR/.last-update"

echo ""
echo "✓ Installation complete!"
echo "Next: chrome-autoallow --selfcheck   ·   mcp.json block: see SKILL.md"
