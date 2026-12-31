#!/bin/bash
set -e
SKILL_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SKILL_DIR"

echo "Installing skillbert skill..."

# Check for uv
if ! command -v uv &> /dev/null; then
    echo "uv not found. Installing..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    export PATH="$HOME/.local/bin:$PATH"
fi

# skillbert.py carries its dependencies as inline script metadata — uv keeps the
# script environment in its own cache, never inside the repo (git clean -fdx safe).
echo "Preparing the script environment..."
uv run --no-project "$SKILL_DIR/scripts/skillbert.py" --help >/dev/null

# Create symlink to launcher (not hardcoded path)
BIN_DIR="$HOME/.local/bin"
SYMLINK="$BIN_DIR/skillbert"
mkdir -p "$BIN_DIR"

if [ -L "$SYMLINK" ] || [ -f "$SYMLINK" ]; then
    if [ "$(readlink "$SYMLINK" 2>/dev/null)" != "$SKILL_DIR/skillbert" ]; then
        echo "  Removing old wrapper at $SYMLINK"
        rm -f "$SYMLINK"
    fi
fi

if [ ! -L "$SYMLINK" ]; then
    ln -sf "$SKILL_DIR/skillbert" "$SYMLINK"
    echo "  Created symlink: $SYMLINK → $SKILL_DIR/skillbert"
fi

# Write update timestamp
date +%s > "$SKILL_DIR/.last-update"

echo ""
echo "✓ Installation complete!"
echo ""
echo "Usage:"
echo "  skillbert list                       # all skills with state"
echo "  skillbert audit                      # one-page summary"
echo "  skillbert enable|disable <name>"
echo ""
echo "Update:"
echo "  skillbert --update"
echo "  skillbert --selfcheck"
