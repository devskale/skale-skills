#!/usr/bin/env bash
set -e
SKILL_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SKILL_DIR"

# Ensure ~/.local/bin exists
mkdir -p "$HOME/.local/bin"

# Check/Install uv
if ! command -v uv &> /dev/null; then
    echo "uv not found. Installing..."
    curl -LsSf https://astral.sh/uv/install.sh | sh
    if [ -f "$HOME/.cargo/env" ]; then
        source "$HOME/.cargo/env"
    else
        export PATH="$HOME/.cargo/bin:$PATH"
    fi
fi

# yt-dlp, Node package (npm) and the ~/.local/bin/vtd symlink: one code path
exec "$SKILL_DIR/vtd" --install
