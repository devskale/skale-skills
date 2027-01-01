#!/bin/bash
set -e
SKILL_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SKILL_DIR"

echo "Installing figure skill..."

BIN_DIR="$HOME/.local/bin"
SYMLINK="$BIN_DIR/figure"
mkdir -p "$BIN_DIR"

if [ -L "$SYMLINK" ] || [ -f "$SYMLINK" ]; then
    if [ "$(readlink "$SYMLINK" 2>/dev/null)" != "$SKILL_DIR/figure" ]; then
        echo "  Removing old wrapper at $SYMLINK"
        rm -f "$SYMLINK"
    fi
fi

if [ ! -L "$SYMLINK" ]; then
    ln -sf "$SKILL_DIR/figure" "$SYMLINK"
    date +%s > "$SKILL_DIR/.last-update"
    echo "  Created symlink: $SYMLINK → $SKILL_DIR/figure"
fi

echo ""
echo "✓ Installation complete!"
echo ""
echo "Usage:"
echo "  figure my-figure.fig.mjs     # build SVG + PNG"
echo ""
echo "Full command list: figure --help"
