---
disable-model-invocation: true
name: surf
description: Bash skill — drive the user's real, logged-in Chrome on macOS (AppleScript, no debug port). Use when the user wants to automate, scrape, fill, or screenshot the browser they are already logged into.
license: MIT
compatibility: "macOS only (AppleScript into the user's real Chrome); requires the surf.sh script"
metadata:
  version: "1.8.0"
---

# Surf — Drive Your Real Chrome (macOS AppleScript)

Drives the Chrome you're already logged into (cookies, logins, tabs intact) via macOS
AppleScript — no daemon, no debug port, no extension, no "Allow remote debugging?" dialog.
**CLI, not an MCP tool** — invoke each subcommand via bash. Targets the active tab of the
front window unless pinned with `surf select`.

## Quick Start

```bash
cd skills/surf && ./install.sh   # macOS + Google Chrome
surf setup && surf doctor        # enable JS-from-AppleScript + verify permissions
surf tabs && surf here           # smoke test
surf help [cmd]                  # self-discover flags and return shapes
```

Manual toggle if `surf setup` can't click it: Chrome → **View → Developer → Allow JavaScript
from Apple Events**. Always run `surf doctor` first when a command misbehaves.

## Command map

```
Navigation & tabs
  surf tabs [--json] · here [--json] · select [wN.tN | reset]
  surf find-tab "<q>" [--activate]          search tabs across ALL Chromium instances
  surf open <url> [--new]                   reuse matching tab (no focus steal); --new forces nav
  surf new [<url>] · reload · back · fwd · close

Read & interact (CSS selectors or @eN refs from `surf snapshot`)
  surf snapshot [-i] [--json] [--max N]     compact a11y/DOM map with @eN refs (alias: snap)
  surf title | url | text "<sel>" | html "<sel>" | attr "<sel>" <name>
  surf count "<sel>" | list "<sel>" | table [sel] | eval "<js>"
  surf cookie [name] | localstorage [key]   (non-HttpOnly cookies only)
  surf click "<sel>" · fill "<sel>" "<val>" · form 'sel=val' ... · hover "<sel>"
  surf select-option "<sel>" "<val>" · submit "<sel>" · download "<sel>"
  surf scroll down|up|top|bottom [N] · scroll-to "<sel>" · press "<key>"

Wait / Assert (exit 1 on fail/timeout) / Shots / Bookmarks / Meta
  surf wait "<sel>" · wait-url "<sub>" · wait-stable        (all take --timeout N)
  surf exists "<sel>" · visible "<sel>" · assert "<js>" [expected]
  surf shot [<path>] · shot-el "<sel>" [<path>] · shot-full [<path>]
  surf bookmarks [query] [--profile NAME] [--json]
  surf batch · surf doctor · surf setup · surf --version | --selfcheck | help
```

## Batch — many ops, one browser call

Feed a JSON steps array on stdin → JSON array of `{op,v}` (or `{err}` per step, never aborts):

```bash
surf batch <<'EOF'
[{"op":"title"},{"op":"count","sel":"a"},{"op":"text","sel":"h1"},{"op":"fill","sel":"#q","val":"x"}]
EOF
```

Batchable: `title`/`url`/`text`/`html`/`attr`/`count`/`list`/`exists`/`visible`/`click`/`fill`/`hover`/`eval`.
Standalone only: `press`, `shot*`, navigation, `wait*`.

## When to pick something else

Real **session** on macOS → **surf** · Headless/CI/Linux/isolated → **rodney** · Perf/console/network CDP → **chrome-devtools-mcp**.
`surf` is **macOS-only** and drives your visible Chrome (no headless mode, no Linux/Windows).

## Gotchas

- **Tabs that lie about JS:** `x.com`, Chrome PWAs, and incognito windows fail `execute javascript` even when the toggle is ON — `surf doctor` probes `about:blank` for the true global state.
- **`open` reuses tabs across ALL running Chromium instances** (exact URL, then same-origin path prefix) without stealing focus; `--new` forces navigation. Override via `SURF_APPS` / `SURF_APP`.
- **Parallel agents: `--session <name>`** isolates the target pin (`~/.config/surf/target-<name>`) so concurrent sessions don't overwrite each other.
- **A pin follows one tab** by its browser id, through navigation and reordering. Tab closed → commands fail and touch nothing; go on with `surf new <url>`, `surf select wN.tN` or `surf select reset`.
- **`wait-stable` needs foreground** (Chrome throttles background-tab timers). **`shot`** captures by CGWindowID (works behind overlapping windows; needs Screen Recording). **`press`** activates the window (needs Accessibility).
- **Exit codes:** `0` ok · `1` error / assertion failed / timeout. Read/interact misses return `{ok:false}` with rc 0; `eval` returns one stringified value (`JSON.stringify(...)` for objects).

## References

- [references/commands.md](references/commands.md) — full flags, return shapes, `press` chords, env vars (`SURF_APP`, `SURF_APPS`, `SURF_TARGET_FILE`, `SURF_WAIT_*`), recipes. **Read when** you need a flag or worked example beyond the map above.
- [surf-todo.md](surf-todo.md) — known limitations and roadmap.
