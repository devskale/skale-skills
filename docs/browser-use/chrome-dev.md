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
| **Lean context** | pi's built-in MCP exposes the server as `codemode` by default — no per-tool declarations; scripts call `tools.mcp__chrome_devtools__<tool>(…)`. `exposure: direct` declares them like built-in tools |

## Prerequisites

| Requirement | Install |
|-------------|---------|
| Chrome 144+ (Beta *or* Stable) | https://www.google.com/chrome/ |
| pi ≥ 0.99.0 with its built-in MCP | nothing to install — `pi mcp list` must answer (verified on 1.12.0). **Never `pi-mcp-adapter`:** an installed extension that registers `/mcp` *replaces* the built-in and pi stops reading `mcp.json` (pi `docs/mcp.md`) |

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

pi's built-in MCP reads exactly two files — a project entry **replaces** a user-level entry with the same name (an entry without `command`/`url` only overrides `enabled`, `exposure`, `toolExposure`):

| # | Purpose | Path |
|---|---------|------|
| 1 | user-level — every session; servers with credentials live here | `~/.pi/agent/mcp.json` |
| 2 | project — read only in a trusted project | `<repo>/.pi/mcp.json` |

> **Not read by pi:** `~/.config/mcp/mcp.json` and `.mcp.json` — Cursor / Claude Code paths (and the retired `pi-mcp-adapter`'s). Keep a copy there for those clients; pi needs its own file.

> **Want it everywhere?** `~/.pi/agent/mcp.json` — once, and every pi session picks it up. No per-project file needed.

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

Prefer not to hand-edit JSON? `pi mcp add` writes the block for you (the wrapper passes everything after `run` to `chrome-devtools-mcp`):

```bash
pi mcp add chrome-devtools -- chrome-autoallow run --autoConnect --channel=beta    # → ~/.pi/agent/mcp.json
pi mcp add -l chrome-devtools -- chrome-autoallow run --autoConnect --channel=beta  # → <repo>/.pi/mcp.json
pi mcp list                                                                       # connects + verifies
```

**Project setup (share with a repo):** commit the block as `.pi/mcp.json` for pi, and as `.mcp.json` for Cursor / Claude Code — pi does not read `.mcp.json`. Two rules: keep the block byte-identical in both (a diverging user-level file replaces the project entry), and make sure `chrome-autoallow` is installed on each machine (`bash skills/chrome-autoallow/install.sh` from this repo — a symlink, so the installed launcher never drifts from the source) — without it the server fails to spawn.

Run `/reload` after adding a server outside the session (or restart pi). pi connects every enabled server in the background when the session starts — the stdio server spawns then, and `chrome-autoallow` arms its watcher with it. Until it is connected, `api("chrome-devtools")` in a script waits for it (a minute at most).

**Alternative flags:**

| Flag | Effect |
|------|--------|
| `--channel` | Chrome channel: `stable` (default), `beta`, `dev`, `canary` — must match an installed Chrome |
| `--autoConnect` | Auto-connect to a running Chrome (144+) for session reuse — **required** to reuse your logins |
| `--browser-url` | Connect to a Chrome you launched manually with `--remote-debugging-port` (fallback — see Troubleshooting) |
| `--headless` | Use headless Chrome instead of a visible window |
| `--slim` | Fewer tools, faster startup |

### 3. Verify

```bash
pi mcp list     # connects to every enabled server; exit 1 when one is not connected
```

```
chrome-devtools: connected, ~29 tools (codemode, global)
```

In a session, `/mcp` shows the same plus the connection error and the tail of the server's stderr. Not connected → Chrome running? Remote debugging enabled (step 1)? `chrome-autoallow` on `PATH`? See [Troubleshooting](#troubleshooting).

Tools declared to the model like built-in tools (no codemode detour)? Add `"exposure": "direct"` to the block — it costs context per tool, so pair it with `--slim`.

## Usage

### Quick Examples

Tools are `mcp__<server>__<tool>` — here `mcp__chrome_devtools__<tool>` (`-` becomes `_`). With the default `codemode` exposure the agent calls them from a codemode script; `await api("chrome-devtools")` lists the signatures first.

```js
// codemode script — several calls, one result reaches the context
await tools.mcp__chrome_devtools__chrome_navigate_page({ url: "https://github.com" });
await tools.mcp__chrome_devtools__chrome_take_screenshot({ name: "github-home" });
const title       = await tools.mcp__chrome_devtools__chrome_evaluate_script({ function: "() => document.title" });
const consoleMsgs = await tools.mcp__chrome_devtools__chrome_list_console_messages({});
const net         = await tools.mcp__chrome_devtools__chrome_list_network_requests({});
return { title, consoleMsgs, net };     // filter before returning — scripts see full results
```

| Task | Tool | Args |
|------|------|------|
| Click an element | `chrome_click` | `{ "uid": "<uid from take_snapshot>" }` |
| One network request | `chrome_get_network_request` | `{ "reqid": "..." }` |

### Available Tool Categories

| Category | Tools (examples) |
|----------|-------------------|
| **Navigation & pages** | `chrome_navigate_page`, `chrome_new_page`, `chrome_list_pages`, `chrome_select_page`, `chrome_close_page` |
| **Interaction** | `chrome_click`, `chrome_fill`, `chrome_fill_form`, `chrome_hover`, `chrome_drag`, `chrome_press_key`, `chrome_type_text`, `chrome_upload_file` |
| **Inspection** | `chrome_take_screenshot`, `chrome_take_snapshot`, `chrome_list_console_messages`, `chrome_get_console_message`, `chrome_list_network_requests`, `chrome_get_network_request`, `chrome_get_css_styles` |
| **JavaScript** | `chrome_evaluate_script` |
| **Performance** | `chrome_performance_start_trace`, `chrome_performance_stop_trace`, `chrome_performance_analyze_insight`, `chrome_take_heapsnapshot`, `chrome_lighthouse_audit` |
| **Misc** | `chrome_resize_page`, `chrome_emulate`, `chrome_handle_dialog`, `chrome_wait_for` |

> Full list: `await api("chrome-devtools")` in a codemode script, or `pi mcp list` (30 tools, live-verified 2026-10-04).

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

pi connects every enabled server when the session starts, in the background; a server that failed is listed in `/mcp` with its error and the tail of its stderr — `pi mcp list` prints the same from a shell (exit 1). Common causes here: `chrome-autoallow` not on `PATH` (see §2), a leftover `"enabled": false` in the block, or Chrome's consent dialog pending (404 ladder above). A dropped connection shows as disconnected and reconnects on the next call.

### Idle watcher

The server stays connected for the whole session (no idle disconnect), so the wrapper's watcher is armed **once**, at session start, and — by its own rules — self-stops after 10 minutes without a dialog (6 h at the latest). A consent dialog that turns up later (Chrome restarted, new connection) is not clicked unless you `chrome-autoallow arm` again — idempotent, and exactly what the 404 ladder above tells you to do.

## Notes

- `chrome-autoallow` ([skill](../../skills/chrome-autoallow/SKILL.md), symlinked to `~/.local/bin/`): arms an accessibility watcher when the MCP server spawns — at session start, since pi connects every enabled server then — disarmed when the server dies. It only presses **Allow** inside a sheet titled "Allow remote debugging?" and self-stops on idle (10 min, resets per click), Chrome-not-running (>30 s), or a 6 h deadline. Manual control: `chrome-autoallow status|arm|disarm`; click log at `$TMPDIR/chrome-autoallow.log`. In `run` mode stdout is the MCP channel (wrapper notices go to stderr); the cached `chrome-devtools-mcp` binary is started directly when present, `npx` is the fallback.
- **The prompt comes once per Chrome run.** Missed it (symptom: `404` + `Content-Length: 0` on `/json/version`, reconnecting does not help) → `chrome-autoallow arm --channel=beta`, restart Chrome, connect. Before restarting Chrome Beta: `SURF_APP="Google Chrome Beta" surf tabs` — other sessions often drive that same Chrome.
- Config goes in `~/.pi/agent/mcp.json` or `<repo>/.pi/mcp.json` ([§2](#2-add-the-mcp-server-config)) — never in `.pi/settings.json`; pi reads neither `.mcp.json` nor `~/.config/mcp/mcp.json` (keep a copy there only for Cursor / Claude Code).
- **Coming from `pi-mcp-adapter`?** `pi remove npm:pi-mcp-adapter` — an installed adapter *replaces* the built-in MCP, and pi ignores `mcp.json` while it is loaded. Move its entries (`~/.config/mcp/mcp.json`, `mcp-adapter.json`) into `~/.pi/agent/mcp.json`, then `pi mcp list`.
- For headless-only usage, add `--headless` to the args. No Chrome window will appear.
- The `--slim` flag reduces the tool set for faster startup — useful if you only need navigation and screenshots.
- Official flag reference: <https://developer.chrome.com/docs/devtools/agents/get-started/configuration> · repo: <https://github.com/ChromeDevTools/chrome-devtools-mcp>
