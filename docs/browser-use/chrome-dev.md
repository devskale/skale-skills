# Chrome DevTools MCP — Setup Guide

## What

Control a live Chrome browser from Pi via MCP. Screenshots, DOM snapshots, network inspection, performance traces, JavaScript console, and more — all through your real Chrome with cookies and logins intact.

**Best for:** Reusing your authenticated Chrome session without a separate browser profile.

## Why Chrome DevTools MCP?

| Advantage | Detail |
|-----------|--------|
| **Real session reuse** | Connects to your running Chrome — all cookies, logins, extensions work |
| **No `--remote-debugging-port` hack** | Uses `--autoConnect` (Chrome 144+) via the `chrome://inspect` toggle, sidestepping the Chrome 136+ port restriction |
| **29+ tools** | Navigate, click, screenshot, network logs, JS console, DOM snapshots, performance traces, Lighthouse |
| **Zero config in Chrome** | Toggle remote debugging once in `chrome://inspect/#remote-debugging`; the `chrome-autoallow` wrapper auto-clicks the **Allow** consent dialog |
| **Lazy-loaded** | MCP server only starts when you use it, auto-disconnects when idle |

## Prerequisites

| Requirement | Install |
|-------------|---------|
| Chrome 144+ (Beta *or* Stable) | https://www.google.com/chrome/ |
| `pi-mcp-adapter` | `pi install npm:pi-mcp-adapter` |

> `--autoConnect` needs Chrome **144+** (Beta or Stable). Check yours at `chrome://version`. `--channel` defaults to `stable`.

## Setup

### 1. Enable Remote Debugging in Chrome (once)

1. Open Chrome (Beta or Stable — must match the `--channel` you configure below)
2. Navigate to `chrome://inspect/#remote-debugging`
3. Toggle **"Enable remote debugging"** on
4. Restart Chrome
5. When the agent first connects, Chrome pops an **Allow remote debugging?** dialog — the `chrome-autoallow` wrapper (installed in step 2) auto-clicks it

The toggle is persistent — steps 1–4 are one-time. The **Allow** dialog is Chrome's consent gate for debugging connections: recent builds (e.g. 154) prompt once per Chrome run, older builds on every connection. The wrapper clicks it in either case.

### 2. Add the MCP server config

**First, install the `chrome-autoallow` wrapper** — it auto-clicks Chrome's "Allow remote debugging?" consent dialog and is lifecycle-bound to the MCP server (arms on spawn, disarms on exit; see [Notes](#notes)):

```bash
# from the skale-skills repo root (or just ./install.sh — it runs every skills/*/install.sh)
bash skills/chrome-autoallow/install.sh    # symlink → ~/.local/bin/chrome-autoallow, never a copy
chrome-autoallow --selfcheck
```

`pi-mcp-adapter` merges server definitions from four locations (highest → lowest precedence; the same server in two files → the higher tier wins):

| # | Purpose | Path |
|---|---------|------|
| 1 | user-global (shared w/ Cursor, Claude, …) | `~/.config/mcp/mcp.json` |
| 2 | pi-specific global | `~/.pi/agent/mcp-adapter.json` |
| 3 | project-local (shared) | `<repo>/.mcp.json` |
| 4 | pi-specific project | `<repo>/.pi/mcp-adapter.json` |

> **Want it everywhere?** Drop it in tier 1 — `~/.config/mcp/mcp.json` — once, and every pi session (plus other MCP-aware tools) picks it up. No per-project file needed.

The server block is identical in any of them:

```json
{
  "mcpServers": {
    "chrome-devtools": {
      "command": "chrome-autoallow",
      "args": ["run", "--autoConnect", "--channel=beta"]
    }
  }
}
```

> Prefer not to hand-edit JSON? Run `/mcp setup` in pi — it has a one-click **Chrome DevTools** preset that writes the file for you. Then replace the block above so it uses `chrome-autoallow` exactly as shown (the wrapper passes everything after `run` to `chrome-devtools-mcp`).

**Project setup (share with a repo):** commit the identical block as `.mcp.json` in the repo root — every MCP-aware client (pi, Cursor, Claude Code, …) picks it up. Pi-only alternative: `<repo>/.pi/mcp-adapter.json`. Two rules: keep the block byte-identical everywhere (a diverging tier-1 file silently wins over project files), and make sure `chrome-autoallow` is installed on each machine (`bash skills/chrome-autoallow/install.sh` from this repo — a symlink, so the installed launcher never drifts from the source) — without it the server fails to spawn.

Restart pi (or run `/mcp`). The server is **lazy** — it only spawns when you first call one of its tools.

**Alternative flags:**

| Flag | Effect |
|------|--------|
| `--channel` | Chrome channel: `stable` (default), `beta`, `dev`, `canary` — must match an installed Chrome |
| `--autoConnect` | Auto-connect to a running Chrome (144+) for session reuse — **required** to reuse your logins |
| `--browser-url` | Connect to a Chrome you launched manually with `--remote-debugging-port` (fallback — see Troubleshooting) |
| `--headless` | Use headless Chrome instead of a visible window |
| `--slim` | Fewer tools, faster startup |

### 3. Verify

```
mcp({ connect: "chrome-devtools" })
```

You should see ~29 tools available. If not, make sure Chrome is running and remote debugging is enabled.

## Usage

### Quick Examples

```
# Navigate
mcp({ tool: "chrome_navigate_page", args: '{"url": "https://github.com"}' })

# Take a screenshot
mcp({ tool: "chrome_take_screenshot", args: '{"name": "github-home"}' })

# List console messages
mcp({ tool: "chrome_list_console_messages", args: '{}' })

# Execute JavaScript
mcp({ tool: "chrome_evaluate_script", args: '{"function": "() => document.title"}' })

# Click an element
mcp({ tool: "chrome_click", args: '{"uid": "<uid from take_snapshot>"}' })

# List network requests (read) / get one request by reqid
mcp({ tool: "chrome_list_network_requests", args: '{}' })
mcp({ tool: "chrome_get_network_request", args: '{"reqid": "..."}' })
```

### Available Tool Categories

| Category | Tools (examples) |
|----------|-------------------|
| **Navigation & pages** | `chrome_navigate_page`, `chrome_new_page`, `chrome_list_pages`, `chrome_select_page`, `chrome_close_page` |
| **Interaction** | `chrome_click`, `chrome_fill`, `chrome_fill_form`, `chrome_hover`, `chrome_drag`, `chrome_press_key`, `chrome_type_text`, `chrome_upload_file` |
| **Inspection** | `chrome_take_screenshot`, `chrome_take_snapshot`, `chrome_list_console_messages`, `chrome_get_console_message`, `chrome_list_network_requests`, `chrome_get_network_request`, `chrome_get_css_styles` |
| **JavaScript** | `chrome_evaluate_script` |
| **Performance** | `chrome_performance_start_trace`, `chrome_performance_stop_trace`, `chrome_performance_analyze_insight`, `chrome_take_heapsnapshot`, `chrome_lighthouse_audit` |
| **Misc** | `chrome_resize_page`, `chrome_emulate`, `chrome_handle_dialog`, `chrome_wait_for` |

> Run `mcp({ server: "chrome-devtools" })` for the full list (30 tools, live-verified 2026-10-04).

## How It Compares

| | **Chrome DevTools MCP** | **OpenChrome** | **agent-browser** | **rodney** |
|---|---|---|---|---|
| Real Chrome session | ✅ `--autoConnect` | ✅ cookie sync | ✅ profile loading | ❌ fresh instance |
| Setup effort | Low (one toggle) | Medium | Medium | Low (`uv tool install`) |
| MCP-native | ✅ 29+ tools | ✅ | ❌ CLI only | ❌ CLI only |
| Headless support | ✅ `--headless` | ✅ | ✅ | ✅ |
| Network inspection | ✅ built-in | ❌ | ❌ | ❌ |
| JS console | ✅ built-in | ❌ | ❌ | ❌ |

Full comparison → [browser-tools-comparison.md](browser-tools-comparison.md)

## Troubleshooting

### "Could not find DevToolsActivePort" — diagnose FIRST, the error can lie

Probe before any restart (2026-09-14 — this ladder settles it):

```bash
lsof -nP -iTCP:9222 -sTCP:LISTEN             # Chrome listening? if NOT → failure modes below
curl -s http://localhost:9222/json/version   # MUST be localhost — 127.0.0.1 sends the wrong
                                             # Host header (DNS-rebinding protection) → always empty
#   empty body (Content-Length:0) = consent dialog PENDING (Chrome restarted, dialog un-answered)
#                                    → chrome-autoallow arm → reconnect. THE COMMON CASE.
#                                      No restart, no rm needed.
#   JSON with "Browser"            = gate open → just reconnect the MCP server.
```

Agent-inflicted failure modes (2026-09-12 incident — recorded so it never repeats; only for the "nothing listens" case):

1. **Stale `DevToolsActivePort`** — the file names a port/GUID of a *dead*
   browser. The server reads it, fails the handshake, reports "not found".
   Fix: `rm "$HOME/Library/Application Support/Google/Chrome Beta/DevToolsActivePort"`,
   quit Chrome, relaunch **normally** (no flags) — the file reappears within
   seconds because the `chrome://inspect` toggle persists.
2. **Chrome launched with `--remote-debugging-port`** — the LEGACY
   consent-dialog path, a *different* mechanism from `--autoConnect`. It does
   not produce the file and can wedge the session. Never launch Chrome with
   debug flags when the server config uses `--autoConnect`.

Note: `chrome-autoallow status` can print a **dead pid** as „armed“ (the
watcher self-stopped long ago) — don't trust it, just `arm` again (idempotent,
self-stops after 10 min idle / 6 h deadline). Arm **before** every attach
attempt, also for MCP-server connects after a Chrome restart.

Also: `open -a … --args` applies args **only on a cold start** (a running
instance ignores them; a second same-bundle-id instance — e.g. a `/tmp`
debug Chrome — steals the `open` events; kill leftovers first).

### "Connection refused" — Direct CDP sessions bypass the autoallow watcher

Any tool that attaches via the WS endpoint **itself** (puppeteer
`browserWSEndpoint`, plain CDP clients, custom E2E harnesses) does NOT spawn
the MCP server — so the lifecycle-bound `chrome-autoallow` watcher never
arms. Chrome 154 prompts „Allow remote debugging?“ on every new connection;
an unwatched dialog then blocks the attach (symptom: "auto-allow stopped
working").

→ Run `chrome-autoallow arm` before direct sessions (idempotent, self-stops
on idle). Note `surf` never needs this — AppleScript route, no CDP, no dialog.

### "No Chrome instances found"

- Chrome is not running → start it
- Remote debugging not enabled → `chrome://inspect/#remote-debugging`, toggle on, restart
- Wrong channel → use `--channel=beta` if you have Chrome Beta, `--channel=stable` for Stable

### "Connection refused"

- Chrome restarted after enabling debugging → try again, the flag is persistent
- Another MCP server already connected → close other connections, Chrome allows one at a time

### `--autoConnect` finds nothing on macOS (Chrome 136+ default profile)

Known issue ([#1830](https://github.com/ChromeDevTools/chrome-devtools-mcp/issues/1830)): after Chrome 136+ hardening, `--autoConnect` can fail to attach to your **default** profile on macOS. Fallback — launch Chrome yourself with a dedicated profile + port, then point the server at it:

```bash
# 1. launch Chrome with remote debugging on a custom profile + port
"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" \
  --remote-debugging-port=9222 \
  --user-data-dir=/tmp/chrome-profile-stable
```

```json
// 2. switch the server to --browser-url (drop --autoConnect)
"command": "chrome-autoallow",
"args": ["run", "--browser-url=http://127.0.0.1:9222"]
```

Trade-off: a separate `--user-data-dir` is a **fresh** profile (no shared logins). To reuse your real session over a port, point `--user-data-dir` at a copy of your Default profile.

### MCP server shows as "not connected"

This is expected — MCP servers are **lazy-loaded**. The server only starts when you call a tool. Just call the tool you need directly instead of checking connection status first.

### Idle disconnects

Servers auto-disconnect after ~10 minutes of inactivity and reconnect on next use. This is normal.

## Notes

- `chrome-autoallow` ([skill](../../skills/chrome-autoallow/SKILL.md), symlinked to `~/.local/bin/`): arms an accessibility watcher when the MCP server spawns — re-armed on every chrome-dev call, disarmed when the server dies. It only presses **Allow** inside a sheet titled "Allow remote debugging?" and self-stops on idle (10 min, resets per click), Chrome-not-running (>30 s), or a 6 h deadline. Manual control: `chrome-autoallow status|arm|disarm`; click log at `$TMPDIR/chrome-autoallow.log`. In `run` mode stdout is the MCP channel (wrapper notices go to stderr); the cached `chrome-devtools-mcp` binary is started directly when present, `npx` is the fallback.
- **The prompt comes once per Chrome run.** Missed it (symptom: `404` + `Content-Length: 0` on `/json/version`, reconnecting does not help) → `chrome-autoallow arm --channel=beta`, restart Chrome, connect. Before restarting Chrome Beta: `SURF_APP="Google Chrome Beta" surf tabs` — other sessions often drive that same Chrome.
- Config **never** goes in `.pi/settings.json` — use one of the four `mcp.json`/`mcp-adapter.json` locations in [§2](#2-add-the-mcp-server-config). `~/.config/mcp/mcp.json` is the recommended global default.
- For headless-only usage, add `--headless` to the args. No Chrome window will appear.
- The `--slim` flag reduces the tool set for faster startup — useful if you only need navigation and screenshots.
- Official flag reference: <https://developer.chrome.com/docs/devtools/agents/get-started/configuration> · repo: <https://github.com/ChromeDevTools/chrome-devtools-mcp>
