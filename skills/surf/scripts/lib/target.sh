# surf/lib/target.sh — target tab resolution + select. Sourced by surf.sh.
#
# A pin follows ONE tab, by the id the browser gives it: the id survives navigation, reordering
# and moves between windows; indices and URLs do not. When that tab is gone every command fails
# and the pin stays, so nothing ever runs in whatever tab happens to be there (the user's own).
# "front" (no pin) is never verified — zero cost, the default path.
#
# Pin file: line 1 "<App>|<W> <T> <url>" — the app the tab lives in (surf.sh promotes it to $APP
# at startup when that instance is running), last known place and URL. Line 2 "id <tab id> <pid>";
# the pid tells a closed tab from a restarted browser, which hands out new ids. Pins written
# before 1.8.0 have no line 2, the oldest no "App|": found by URL once, then they get their id.
_write_pin() {  # $1=W $2=T $3=url $4=tab id
  mkdir -p "$(dirname "$TARGET_FILE")"
  printf '%s|%s %s %s\n' "$APP" "$1" "$2" "$3" > "$TARGET_FILE"
  printf 'id %s %s\n' "$4" "$(_surf_app_pid)" >> "$TARGET_FILE"
}

_surf_app_pid() { pgrep -ox "$APP" || true; }  # loud-ok: not running = no pid, handled by the caller

_target_raw() {  # "front" | "W T [url]" — line 1 of the pin minus the app prefix
  local raw=""
  if [ -s "$TARGET_FILE" ]; then IFS= read -r raw < "$TARGET_FILE" || true; else echo "front"; return; fi
  case "$raw" in
    *"|"*) echo "${raw#*|}" ;;   # v2: strip "App|" (surf.sh already routed $APP)
    *)     echo "$raw" ;;         # legacy line
  esac
}

# "<W> <T> <id> <url>" of a tab, by id wherever it is now, or (id empty) of the one at W,T.
# "none" when there is no such tab; non-zero when the browser could not be asked.
_surf_tab_info() {  # $1=W $2=T $3=id
  osascript <<APPLESCRIPT
tell application "$APP"
  try
    set t to tab $1 of window $2
    set i to (id of t) as text
    if "$3" is "" or i is "$3" then return "$2 $1 " & i & " " & (URL of t)
  end try
  if "$3" is not "" then
    repeat with wi from 1 to count of windows
      set ids to id of tabs of window wi
      repeat with ti from 1 to count of ids
        if ((item ti of ids) as text) is "$3" then return (wi as text) & " " & ti & " $3 " & (URL of tab ti of window wi)
      end repeat
    end repeat
  end if
  return "none"
end tell
APPLESCRIPT
}

_target_gone() {  # $1=why $2=url — the pin stays: a next command must not fall back to the user's tab
  echo "surf: $1${2:+ ($2)} — nothing was done. Next: surf new <url>, surf select wN.tN, or surf select reset for the active tab" >&2
  return 1
}

# Verify the pin → "front" | "W T"; fails loudly when the pinned tab cannot be found.
get_target() {
  local raw W T url id="" pid="" app="" line hits
  raw="$(_target_raw)"
  [ "$raw" = "front" ] && { echo "front"; return; }
  read -r W T url <<<"$raw"
  { IFS= read -r line; read -r _ id pid; } < "$TARGET_FILE" || true  # loud-ok: no line 2 = old pin
  case "$line" in *"|"*) app="${line%%|*}" ;; esac
  if ! [[ "$W" =~ ^[0-9]+$ && "$T" =~ ^[0-9]+$ ]]; then _target_gone "the pin file $TARGET_FILE is damaged" ""; return 1; fi
  if [ -n "$app" ] && [ "$app" != "$APP" ]; then
    _target_gone "the pinned tab lives in $app, not in $APP" "$url"; return 1
  fi
  line="$(_surf_tab_info "$T" "$W" "$id")" || { _target_gone "could not ask $APP for the pinned tab" "$url"; return 1; }
  if [ "$line" != none ]; then
    local nW nT nid nurl
    read -r nW nT nid nurl <<<"$line"
    if [ -n "$id" ] || [ -z "$url" ] || [ "$nurl" = "$url" ]; then
      [ "$nW $nT" = "$W $T" ] || echo "surf: target moved (w$W.t$T → w$nW.t$nT)" >&2
      [ "$nW $nT $nurl" = "$W $T $url" ] && [ -n "$id" ] || _write_pin "$nW" "$nT" "$nurl" "$nid"
      echo "$nW $nT"; return
    fi
  fi
  # The id is unknown. Same browser process → the tab was closed. Otherwise the browser restarted
  # (or the pin is an old one): accept the page if exactly one tab shows it.
  if [ -n "$id" ] && [ -n "$pid" ] && [ "$pid" = "$(_surf_app_pid)" ]; then
    _target_gone "the pinned tab was closed" "$url"; return 1
  fi
  hits="$(_surf_tabs_json_for "$APP" | SURF_URL="$url" python3 -c '
import json, os, sys
print(" ".join("%d %d" % (t["window"], t["tab"]) for t in json.load(sys.stdin) if t["url"] == os.environ["SURF_URL"]))')" \
    || { _target_gone "could not list the tabs of $APP" "$url"; return 1; }
  if [[ "$hits" =~ ^([0-9]+)\ ([0-9]+)$ ]]; then
    W=${BASH_REMATCH[1]}; T=${BASH_REMATCH[2]}
    _surf_pin_target "$W" "$T" || return 1
    echo "surf: target found again by URL → w$W.t$T" >&2
    echo "$W $T"; return
  fi
  if [ -n "$hits" ]; then _target_gone "the pinned page is open in several tabs" "$url"
  else _target_gone "the pinned tab is gone" "$url"; fi
}

# Pin tab W.T as the target. Fails when there is no such tab. The pin records $APP, so later
# invocations drive the instance the tab lives in.
_surf_pin_target() {
  local info W T id url
  info="$(_surf_tab_info "$2" "$1" "")" || { echo "surf: could not ask $APP for w$1.t$2" >&2; return 1; }
  [ "$info" != none ] || { echo "surf: no tab w$1.t$2 in $APP — list refs with: surf tabs" >&2; return 1; }
  read -r W T id url <<<"$info"
  _write_pin "$W" "$T" "$url" "$id"
}

cmd_select() {
  local arg="${1-}"
  if [ -z "$arg" ] || [ "$arg" = "show" ]; then
    if [ -f "$TARGET_FILE" ] && [ -s "$TARGET_FILE" ]; then echo "target: $(head -1 "$TARGET_FILE")"
    else echo "target: none (active tab of front window)"; fi
    return
  fi
  if [ "$arg" = "reset" ] || [ "$arg" = "active" ] || [ "$arg" = "-" ]; then
    rm -f "$TARGET_FILE"; echo "target reset → active tab of front window"; return
  fi
  if [[ "$arg" =~ ^w([0-9]+)\.t([0-9]+)$ ]]; then
    local W=${BASH_REMATCH[1]} T=${BASH_REMATCH[2]} U
    _surf_pin_target "$W" "$T" || exit 1
    U="$(_target_raw)"; U="${U#* }"
    echo "target → window $W, tab $T  (${U#* })"
  else
    die "select: expected wN.tN (e.g. w1.t3), reset, or blank. List refs with: surf tabs"
  fi
}
