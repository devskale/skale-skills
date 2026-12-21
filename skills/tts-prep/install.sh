#!/bin/bash
set -e
SKILL_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SKILL_DIR"

# Dependency environment kept OUTSIDE the repo (pi runs `git clean -fdx` on
# package update, which wipes anything untracked inside the package).
export UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-$HOME/.cache/skale-skills/tts-prep}"

echo "Installing tts-prep skill..."

# Check for uv
if ! command -v uv &> /dev/null; then
    echo "uv not found. Installing..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
fi

# Create symlink to launcher
BIN_DIR="$HOME/.local/bin"
SYMLINK="$BIN_DIR/tts-prep"
mkdir -p "$BIN_DIR"

if [ -L "$SYMLINK" ] || [ -f "$SYMLINK" ]; then
    if [ "$(readlink "$SYMLINK" 2>/dev/null)" != "$SKILL_DIR/tts-prep" ]; then
        echo "  Removing old wrapper at $SYMLINK"
        rm -f "$SYMLINK"
    fi
fi

if [ ! -L "$SYMLINK" ]; then
    ln -sf "$SKILL_DIR/tts-prep" "$SYMLINK"
    echo "  Created symlink: $SYMLINK → $SKILL_DIR/tts-prep"
fi

# Write update timestamp
date +%s > "$SKILL_DIR/.last-update"

echo ""
echo "✓ Installation complete!"
echo ""
echo "Usage:"
echo "  fetch-url \"https://news.ycombinator.com/\" | tts-prep --lang de --speak"
echo "  tts-prep --topic \"Relativitätstheorie\" --length lang --speak"
echo ""
echo "Update:"
echo "  tts-prep --update"
echo "  tts-prep --selfcheck"
