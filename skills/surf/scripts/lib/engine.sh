# surf/lib/engine.sh — app pick, error/util helpers, JS execution. Sourced by surf.sh.

# ── browser selection ─────────────────────────────────────────────
# An explicit SURF_APP override always wins. Otherwise drive the browser
# you're actually in: prefer a RUNNING Google Chrome; if only Google Chrome
# Beta is running, use Beta; if neither is running, fall back to stable
# Chrome (the first `tell application` launches it). Keeps surf from driving
# a browser you didn't open, while still defaulting to Chrome.
_surf_pick_app() {
  [ -n "${SURF_APP:-}" ] && { printf '%s' "$SURF_APP"; return; }
  local chrome beta
  chrome=$(osascript -e 'application "Google Chrome" is running' 2>/dev/null || true)
  beta=$(osascript -e 'application "Google Chrome Beta" is running' 2>/dev/null || true)
  if [ "$chrome" = "true" ]; then
    printf '%s' "Google Chrome"
  elif [ "$beta" = "true" ]; then
    printf '%s' "Google Chrome Beta"
  else
    printf '%s' "Google Chrome"
  fi
}

die() { echo "surf: $*" >&2; exit 1; }

# ── multi-instance discovery ─────────────────────────────────────────
# Chromium-family apps surf can drive (they share Chrome's AppleScript
# dictionary). open/find-tab reuse search every RUNNING instance, so a page
# attaches wherever it's already open — independent of which Chrome it
# lives in. Echoes one app name per line, $APP first. An explicit SURF_APP
# restricts to that single app; SURF_APPS overrides the candidate list
# (colon- or comma-separated, e.g. "Brave Browser:Vivaldi").
_surf_running_apps() {
  if [ -n "${SURF_APP:-}" ]; then printf '%s\n' "$SURF_APP"; return; fi
  if [ -n "${_SURF_RUNNING_APPS_CACHE:+x}" ]; then printf '%s\n' "${_SURF_RUNNING_APPS_CACHE[@]}"; return; fi
  local picked="${1:-$APP}" a apps=() cands=()
  apps+=("$picked")
  if [ -n "${SURF_APPS:-}" ]; then
    local IFS=':,'
    read -r -a cands <<<"$SURF_APPS"
  else
    cands=("Google Chrome" "Google Chrome Beta" "Chromium" "Brave Browser" "Microsoft Edge" "Arc" "Opera" "Vivaldi")
  fi
  for a in "${cands[@]}"; do
    [ -n "$a" ] || continue
    [ "$a" = "$picked" ] && continue
    [ "$(osascript -e "application $(as_str "$a") is running" 2>/dev/null || true)" = "true" ] && apps+=("$a")
  done
  _SURF_RUNNING_APPS_CACHE=("${apps[@]}")
  printf '%s\n' "${apps[@]}"
}

# JS string literal
js_str() {
  local s="${1-}"
  s="${s//\\/\\\\}"; s="${s//\"/\\\"}"
  printf '"%s"' "$s"
}

# AppleScript string literal — same discipline as js_str, for osascript -e
# contexts that interpolate user-provided strings (URLs, keystrokes).
as_str() {
  local s="${1-}"
  s="${s//\\/\\\\}"; s="${s//\"/\\\"}"
  printf '"%s"' "$s"
}

# Resolve @eN refs (from `surf snapshot`) → CSS attribute selector [data-surf-ref="eN"].
_surf_sel() {
  local s="${1-}"
  case "$s" in
    @e[0-9]*)
      local num="${s#@e}"
      case "$num" in
        ""|*[!0-9]*) printf '%s' "$s" ;;
        *)           printf '[data-surf-ref="e%s"]' "$num" ;;
      esac
      ;;
    *) printf '%s' "$s" ;;
  esac
}

_want_json() { for a in "$@"; do [ "$a" = "--json" ] && return 0; done; return 1; }

# execute JS in the target tab; JS written to a temp file to avoid quoting hell. Raw (no error classification).
_run_js_raw() {
  local js="$1" tmp tgt W T
  tmp="$(mktemp "${TMPDIR:-/tmp}/surf-js.XXXXXX")"
  printf '%s' "$js" > "$tmp"
  tgt="$(get_target)" || { rm -f "$tmp"; return 3; }   # 3 = pinned tab not available
  if [ "$tgt" = "front" ]; then
    osascript -l AppleScript <<APPLESCRIPT 2>&1
tell application "$APP"
  return execute active tab of front window javascript (read POSIX file "$tmp" as «class utf8»)
end tell
APPLESCRIPT
  else
    W=$(echo "$tgt" | cut -d' ' -f1); T=$(echo "$tgt" | cut -d' ' -f2)
    osascript -l AppleScript <<APPLESCRIPT 2>&1
tell application "$APP"
  return execute (tab $T of window $W) javascript (read POSIX file "$tmp" as «class utf8»)
end tell
APPLESCRIPT
  fi
  local rc=$?
  rm -f "$tmp"
  return $rc
}

# Print an actionable reason for a "turned off"-style JS failure to stderr.
# Distinguishes: global toggle off vs incognito window vs restricted tab (x.com / app-PWA).
# O(1): incognito check + a single throwaway about:blank sentinel (never site-restricted),
#       so its result IS the global toggle state. Replaces the old O(N) up-to-10-tab scan.
_explain_js_failure() {
  local tgt W mode probe
  tgt="$(get_target)" || return 0
  W=1; [ "$tgt" != "front" ] && W="$(echo "$tgt" | cut -d' ' -f1)"
  # 1. Incognito window? (blocks JS regardless of the global toggle)
  mode="$(osascript -e "tell application \"$APP\" to get mode of window $W" 2>/dev/null || true)"
  if [ "$mode" = "incognito" ]; then
    echo "surf: window $W is incognito — JS-from-AppleScript is blocked there. Use a normal window." >&2
    return 0
  fi
  # 2. ONE deterministic global-toggle probe: a throwaway about:blank tab is never
  #    site-restricted, so its result IS the global toggle state. Window $W is already
  #    known non-incognito, so about:blank there is a valid toggle test. (O(1).)
  probe="$(osascript <<OSA 2>&1
tell application "$APP"
  set res to "ERR:unknown"
  try
    set t to make new tab at end of tabs of window $W with properties {URL:"about:blank"}
    delay 0.25
    set res to execute t javascript "1"
  on error e
    set res to "ERR:" & e
  end try
  try
    close t
  end try
  return res
end tell
OSA
)"
  case "$probe" in
    1) echo "surf: this tab/window blocks JS (common: x.com, a Chrome app/PWA window, or a restricted site) — the global toggle is ON. 'surf select' a normal-site tab and retry." >&2 ;;
    *"Allow JavaScript"*|*"turned off"*) echo "surf: JavaScript-from-AppleScript is OFF. Fix: Chrome menu → View → Developer ▸ → Allow JavaScript from Apple Events (✓), then retry." >&2 ;;
    *) echo "surf: JS-from-AppleScript check inconclusive ($probe). Run 'surf doctor' for a full diagnostic." >&2 ;;
  esac
}

# Public JS runner: one brief transient retry before classifying "turned off" failures
# into an actionable message (cuts false negatives right after focus/tab switches).
run_js() {
  local out rc=0
  out="$(_run_js_raw "$1")" || rc=$?   # stderr stays visible: it only carries notes on the target
  [ "$rc" -ne 3 ] || return 1
  case "$out" in
    *"Allow JavaScript from Apple Events"*|*"turned off"*)
      sleep 0.15
      rc=0; out="$(_run_js_raw "$1")" || rc=$?
      [ "$rc" -ne 3 ] || return 1
      case "$out" in
        *"Allow JavaScript from Apple Events"*|*"turned off"*) _explain_js_failure; return 1 ;;
      esac
      ;;
  esac
  printf '%s\n' "$out"
}
