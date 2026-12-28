---
disable-model-invocation: true
name: chrome-autoallow
description: "Bash skill — chrome-devtools-mcp entrypoint that auto-clicks Chrome's „Allow remote debugging?“ consent dialog (`chrome-autoallow run --autoConnect --channel=beta …` in mcp.json). Use when the chrome-devtools MCP cannot connect (Could not connect to Chrome, 404 on localhost:9222/json/version), after a Chrome restart, when that consent dialog blocks a session, or when writing the chrome-devtools mcp.json block for any MCP client (pi built-in, Cursor, Claude Code)."
license: MIT
compatibility: "macOS only (AppleScript + System Events Accessibility); Chrome 144+; node/npx or a cached chrome-devtools-mcp"
metadata:
  version: "1.1.1"
---

# chrome-autoallow — unblock the Chrome DevTools MCP

Chrome 144+ `--autoConnect` asks the user **once per Chrome run**: "Allow remote debugging?".
Nobody clicks it → every connect fails with `404` on `/json/version`. This wrapper is the
MCP entrypoint: it arms an Accessibility watcher when the server spawns and presses **Allow**
in exactly that dialog — nothing else. No daemon: the watcher dies with the server, on idle
(10 min), when Chrome is gone for 30 s, or after 6 h.

## What auto-clicking costs

While the watcher is armed it presses **Allow** whenever that dialog appears on this
machine — it cannot tell your MCP server from any other local process that raises it. CDP
on your real profile reaches cookies and sessions; that is why Chrome asks a human, and
this wrapper answers for you. Hence: armed only while the server runs (≤ 6 h, dies on
idle), never a permanent daemon, and `chrome-autoallow disarm` once a session is done on a
machine others can reach.

## Quick Start

```bash
bash skills/chrome-autoallow/install.sh   # macOS only; symlink → ~/.local/bin/chrome-autoallow
chrome-autoallow --selfcheck              # version, server binary, watcher state
chrome-autoallow status                   # armed? + last log lines
```

mcp.json — **byte-identical in every file that needs it**: pi's built-in MCP reads `~/.pi/agent/mcp.json`
(global) and `.pi/mcp.json` (project); Cursor / Claude Code read `~/.config/mcp/mcp.json` and
`.mcp.json`. pi reads neither of the latter — and no `pi-mcp-adapter` (it *replaces* the built-in):

```json
{"mcpServers":{"chrome-devtools":{"command":"chrome-autoallow","args":["run","--autoConnect","--channel=beta"]}}}
```

Everything after `run` goes to `chrome-devtools-mcp` verbatim (`--workspaceRoots=…`, `--slim`, …).
Never a plain `npx`/`--browserUrl` entry in a project file: it overrides the global wrapper
block and nobody clicks the dialog. Full setup guide: [chrome-dev.md](../../docs/browser-use/chrome-dev.md).

## Commands

```
chrome-autoallow run <server args…>      MCP entrypoint: arm → start server → disarm on exit
chrome-autoallow arm [--channel=beta]    start the watcher by hand (also before direct CDP sessions)
chrome-autoallow disarm                  stop it
chrome-autoallow status                  armed? recent clicks?  (log: $TMPDIR/chrome-autoallow.log)
chrome-autoallow --selfcheck | --version | --update | --help
```

Run it as a CLI via bash — it is not an MCP tool.

## When the MCP cannot connect — 30-second diagnosis

1. `lsof -nP -iTCP:9222 -sTCP:LISTEN` — nothing? Chrome isn't running, or remote debugging
   is off (`chrome://inspect/#remote-debugging`).
2. `curl -s -D - http://localhost:9222/json/version` — **`localhost`, not `127.0.0.1`** (Host check).
   - JSON with `"Browser"` → gate open, just reconnect.
   - `404` + `Content-Length: 0` → consent prompt pending or already missed.
3. `chrome-autoallow arm --channel=beta`, restart Chrome, connect again — the watcher clicks
   the dialog. **Before restarting Chrome:** `SURF_APP="Google Chrome Beta" surf tabs` —
   other sessions often drive that same Chrome; never close or navigate their tabs.

## Gotchas

- **Once per Chrome run.** A missed prompt stays missed until Chrome restarts — reconnecting alone never helps.
- **stdout belongs to the server** in `run` mode; the wrapper's own notices go to stderr.
- **RAM:** starts the cached `chrome-devtools-mcp` binary directly when there is one (no
  `npm exec` parent per session). `npx` is the fallback and refreshes a copy older than 7
  days (`CHROME_DEVTOOLS_MCP_REFRESH_DAYS`). Force a binary with `CHROME_DEVTOOLS_MCP_BIN`.
- **Watcher env:** `CHROME_AUTOALLOW_PROCESS|TITLE|BUTTON|MAXSECS|IDLE_SECS` (title and
  button default to Chrome's English UI).
- It presses **Allow** only inside a sheet titled „Allow remote debugging?“ — never another dialog.
- **Arming can fail, loudly.** No `osascript` (not macOS), or the watcher dies at start
  because the app that launched it has no Accessibility / may not control System Events:
  `arm` alone exits 1 and prints the watcher's reason. `run` still starts the server and
  says so on stderr — click the dialog by hand. `chrome-autoallow --selfcheck` shows both.

## References

- [chrome-dev.md](../../docs/browser-use/chrome-dev.md) — config locations, flags, and the full troubleshooting ladder (source of truth for the MCP setup).
