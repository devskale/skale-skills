#!/usr/bin/env bash
# scripts/lib/launcher.sh — shared launcher plumbing for skale-skills CLIs.
#
# Centralizes what every skill launcher previously copy-pasted (~55 lines each):
#   - GIT_ROOT resolution (walk up from SKILL_DIR; cwd-independent)
#   - UV_PROJECT_ENVIRONMENT / cache-dir setup (outside repo — survives pi `git clean -fdx`)
#   - --update / --self-update (loud git pull --ff-only + automatic git-dep uv lock upgrade)
#   - --selfcheck (portable last-update formatting + optional skill_selfcheck / skill_selfcheck_extra hooks)
#   - Background 7-day auto-update with 1h .last-update-fail backoff + SKALE_NO_AUTO_UPDATE=1 opt-out
#
# Usage (from skills/<name>/<launcher> after resolving SKILL_DIR via BASH_SOURCE[0]):
#   # shellcheck source=../../scripts/lib/launcher.sh
#   source "$SKILL_DIR/../../scripts/lib/launcher.sh"
#   skale_launcher_init "<name>" [--uv] [--cache-env VAR] [--version-source pyproject|skillmd|packagejson|surf|const:V] [--days 7]
#   skale_launcher_handle_meta "$@"      # handles --update|--self-update and --selfcheck
#   skale_launcher_autoupdate "$@"       # non-blocking 7d check with 1h failure backoff
#
# Optional hooks defined by the calling launcher before skale_launcher_handle_meta / autoupdate:
#   skill_selfcheck()        — full override of --selfcheck output
#   skill_selfcheck_extra()  — extra lines printed after standard version/dir/last header
#   skill_post_update()      — extra step after git pull (and uv sync) on --update & auto-update
#
# Hard rules (AGENTS.md + CODING_RULES.md):
#   - Failures are LOUD on stderr; never silence git pull / uv sync.
#   - .last-update is NEVER written on failure (gated by exit 1 / $ok).
#   - .last-update-fail enforces a 1h backoff (prevents offline/diverged retry storms & thundering herds).
#   - Any git dependency in pyproject.toml (`pkg = { git = ... }`) is automatically upgraded via
#     `uv lock --upgrade-package <pkg>` before `uv sync` (tests/stale-deps/test.sh).

SKALE_SKILL_NAME=""
SKALE_USE_UV=0
SKALE_VERSION_SOURCE="pyproject"
AUTO_UPDATE_DAYS=7
AUTO_UPDATE_BACKOFF_SECS="${SKALE_AUTO_UPDATE_BACKOFF:-3600}"

skale_launcher_init() {
    SKALE_SKILL_NAME="${1:?skale_launcher_init requires a skill name}"
    shift
    SKALE_USE_UV=0
    SKALE_VERSION_SOURCE="pyproject"
    AUTO_UPDATE_DAYS=7
    local cache_env="" cache_slug="$SKALE_SKILL_NAME"

    while [ $# -gt 0 ]; do
        case "$1" in
            --uv)             SKALE_USE_UV=1; shift ;;
            --cache-env)      cache_env="${2:-}"; shift 2 ;;
            --cache-slug)     cache_slug="${2:-}"; shift 2 ;;
            --version-source) SKALE_VERSION_SOURCE="${2:-pyproject}"; shift 2 ;;
            --days)           AUTO_UPDATE_DAYS="${2:-7}"; shift 2 ;;
            *)                echo "launcher.sh: unknown init option: $1" >&2; return 1 ;;
        esac
    done

    STAMP_FILE="$SKILL_DIR/.last-update"
    FAIL_STAMP="$SKILL_DIR/.last-update-fail"

    # Enclosing git repo root (pi-package layout: <repo>/skills/<skill>/, .git at ../..).
    # Walk up from SKILL_DIR — never operate in the caller's cwd.
    GIT_ROOT="$SKILL_DIR"
    while [ -n "$GIT_ROOT" ] && [ ! -d "$GIT_ROOT/.git" ]; do
        GIT_ROOT="$(dirname "$GIT_ROOT" 2>/dev/null)"
        [ "$GIT_ROOT" = "/" ] && GIT_ROOT=""
    done
    GIT_ROOT="${GIT_ROOT:-$SKILL_DIR}"

    if [ "$SKALE_USE_UV" -eq 1 ]; then
        ENV_DIR="${UV_PROJECT_ENVIRONMENT:-$HOME/.cache/skale-skills/$cache_slug}"
        export UV_PROJECT_ENVIRONMENT="$ENV_DIR"
    fi
    if [ -n "$cache_env" ]; then
        local cur_val="${!cache_env:-}"
        ENV_DIR="${cur_val:-$HOME/.cache/skale-skills/$cache_slug}"
        printf -v "$cache_env" '%s' "$ENV_DIR"
        # shellcheck disable=SC2163
        export "$cache_env"
    fi
}

# Print names of git dependencies declared in $SKILL_DIR/pyproject.toml (one per line).
skale_launcher_git_deps() {
    [ -f "$SKILL_DIR/pyproject.toml" ] || return 0
    grep -E '^[[:space:]]*[A-Za-z0-9_.-]+[[:space:]]*=[[:space:]]*\{?[[:space:]]*git[[:space:]]*=' "$SKILL_DIR/pyproject.toml" 2>/dev/null \
        | sed -E 's/^[[:space:]]*([A-Za-z0-9_.-]+).*/\1/'
}

# Run uv sync, upgrading any own git dependencies first (uv.lock is a gitignored cache, not a pin).
skale_launcher_uv_sync() {
    [ "$SKALE_USE_UV" -eq 1 ] || return 0
    local quiet=0
    [ "${1:-}" = "--quiet" ] && quiet=1
    local -a upgrade_args=()
    local dep
    while IFS= read -r dep; do
        [ -n "$dep" ] && upgrade_args+=(--upgrade-package "$dep")
    done < <(skale_launcher_git_deps)

    if [ "${#upgrade_args[@]}" -gt 0 ]; then
        if [ "$quiet" -eq 1 ]; then
            (cd "$SKILL_DIR" && uv lock "${upgrade_args[@]}" -q && uv sync --quiet)
        else
            (cd "$SKILL_DIR" && uv lock "${upgrade_args[@]}" && uv sync 2>&1)
        fi
    else
        if [ "$quiet" -eq 1 ]; then
            (cd "$SKILL_DIR" && uv sync --quiet)
        else
            (cd "$SKILL_DIR" && uv sync 2>&1)
        fi
    fi
}

# Format $STAMP_FILE portably on BSD (macOS) and GNU (Linux) date.
skale_launcher_last_update() {
    if [ ! -f "$STAMP_FILE" ]; then
        echo "never"
        return 0
    fi
    local ts formatted=""
    ts="$(cat "$STAMP_FILE" 2>/dev/null || true)"
    if [ -n "$ts" ]; then
        case "$(date -r 0 '+%Y' 2>/dev/null)" in
            1970) formatted="$(date -r "$ts" "+%Y-%m-%d %H:%M" 2>/dev/null || true)" ;;
            *)    formatted="$(date -d "@$ts" "+%Y-%m-%d %H:%M" 2>/dev/null || true)" ;;
        esac
    fi
    echo "${formatted:-${ts:-never}}"
}

skale_launcher_version() {
    case "$SKALE_VERSION_SOURCE" in
        pyproject)
            grep -o 'version.*"[^"]*"' "$SKILL_DIR/pyproject.toml" 2>/dev/null | head -1 | grep -o '[0-9][^"]*' || echo "?"
            ;;
        skillmd)
            grep -m1 'version:' "$SKILL_DIR/SKILL.md" 2>/dev/null | grep -o '[0-9][0-9.]*' || echo "?"
            ;;
        packagejson)
            grep '"version"' "$SKILL_DIR/package.json" 2>/dev/null | head -1 | grep -o '[0-9][0-9.]*' || echo "?"
            ;;
        surf)
            grep -oE 'VERSION="[^"]+"' "$SKILL_DIR/scripts/surf.sh" 2>/dev/null | head -1 | sed 's/VERSION="//; s/"//' || echo "?"
            ;;
        const:*)
            echo "${SKALE_VERSION_SOURCE#const:}"
            ;;
        *)
            echo "?"
            ;;
    esac
}

skale_launcher_update() {
    echo "Updating ${SKALE_SKILL_NAME}..."
    if [ ! -d "$GIT_ROOT/.git" ]; then
        echo "✗ not a git checkout — nothing to update (a copied skill tracks no repo)" >&2
        exit 1
    fi
    cd "$GIT_ROOT" || exit 1
    # -c pull.rebase=false: pure fast-forward regardless of global pull.rebase=true
    if ! git -c pull.rebase=false pull --ff-only; then
        echo "✗ git pull failed — staying on current code, stamp NOT updated" >&2
        exit 1
    fi
    if [ "$SKALE_USE_UV" -eq 1 ]; then
        if ! skale_launcher_uv_sync; then
            echo "✗ uv lock/sync failed — code updated but deps may be stale" >&2
            exit 1
        fi
    fi
    if declare -F skill_post_update >/dev/null 2>&1; then
        if ! skill_post_update; then
            echo "✗ post-update hook failed — stamp NOT updated" >&2
            exit 1
        fi
    fi
    date +%s > "$STAMP_FILE"
    rm -f "$FAIL_STAMP"
    echo "✓ Updated $(date)"
    exit 0
}

skale_launcher_selfcheck() {
    if declare -F skill_selfcheck >/dev/null 2>&1; then
        skill_selfcheck
        exit 0
    fi
    local version last
    version="$(skale_launcher_version)"
    last="$(skale_launcher_last_update)"
    echo "${SKALE_SKILL_NAME} v${version}"
    echo "  dir:  $SKILL_DIR"
    echo "  last: $last"
    if declare -F skill_selfcheck_extra >/dev/null 2>&1; then
        skill_selfcheck_extra
    fi
    exit 0
}

skale_launcher_handle_meta() {
    case "${1:-}" in
        --update|--self-update) skale_launcher_update ;;
        --selfcheck)            skale_launcher_selfcheck ;;
    esac
}

# Non-blocking 7-day auto-update with 1h failure backoff.
# Skips automatically when SKALE_NO_AUTO_UPDATE=1 or when --update/--self-update is passed.
skale_launcher_autoupdate() {
    if [ "${SKALE_NO_AUTO_UPDATE:-0}" = "1" ] || [ ! -d "$GIT_ROOT/.git" ]; then
        return 0
    fi
    local _a
    for _a in "$@"; do
        case "$_a" in --update|--self-update) return 0 ;; esac
    done

    local needs_update=false now_ts last_ts fail_ts
    now_ts=$(date +%s)
    if [ ! -f "$STAMP_FILE" ]; then
        needs_update=true
    else
        last_ts=$(cat "$STAMP_FILE" 2>/dev/null || echo 0)
        [ $(( (now_ts - last_ts) / 86400 )) -ge "$AUTO_UPDATE_DAYS" ] && needs_update=true
    fi
    if $needs_update && [ -f "$FAIL_STAMP" ]; then
        fail_ts=$(cat "$FAIL_STAMP" 2>/dev/null || echo 0)
        [ $(( now_ts - fail_ts )) -lt "$AUTO_UPDATE_BACKOFF_SECS" ] && needs_update=false
    fi

    if $needs_update; then
        # Stamp fail backoff immediately before spawning: prevents both sequential
        # retry storms and concurrent thundering-herd pulls. Cleared on success.
        echo "$now_ts" > "$FAIL_STAMP" 2>/dev/null || true
        (
            cd "$GIT_ROOT" || exit 1
            ok=true
            if ! git -c pull.rebase=false pull --ff-only --quiet; then
                echo "${SKALE_SKILL_NAME}: auto-update git pull failed — staying on current code, will retry in 1h" >&2
                ok=false
            fi
            if $ok && [ "$SKALE_USE_UV" -eq 1 ]; then
                if ! skale_launcher_uv_sync --quiet; then
                    echo "${SKALE_SKILL_NAME}: auto-update uv sync failed — staying on current code, will retry in 1h" >&2
                    ok=false
                fi
            fi
            if $ok && declare -F skill_post_update >/dev/null 2>&1; then
                if ! skill_post_update; then
                    echo "${SKALE_SKILL_NAME}: auto-update post-hook failed — will retry in 1h" >&2
                    ok=false
                fi
            fi
            $ok && date +%s > "$STAMP_FILE" && rm -f "$FAIL_STAMP"
        ) >/dev/null &
    fi
}
