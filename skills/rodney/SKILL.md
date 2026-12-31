---
disable-model-invocation: true
name: rodney
description: Drive a persistent headless Chrome from the CLI — one process keeps cookies and state across calls. Use when the user wants to scrape JS-rendered pages, screenshot, fill forms, export PDFs, or run browser tests in CI.
license: MIT
compatibility: "Requires Chrome/Chromium (system browser preferred since v0.12.0) and the rodney binary (installer downloads it)"
metadata:
  version: "1.1.1"
---

# Rodney — Headless Chrome Automation (CLI Only)

Persistent headless Chrome driven via **bash** (not an MCP tool — never call `mcp("rodney")`).
Short-lived CLI calls share one browser via `state.json` (cookies, localStorage, tabs persist).
Binary is the source of truth: run `rodney --help`, `rodney help <cmd>`, or `rodney help --json`.

## Quick Start

```bash
export RODNEY_SESSION=<task>          # isolate from other agents (or pass --session <task>)
rodney start                          # hidden/minimized on macOS; --show for visible
rodney open https://example.com
rodney waitstable
rodney snapshot -i                    # a11y refs: @e1, @e2, ... (preferred over CSS selectors)
rodney input @e1 "query" && rodney click @e2
rodney screenshot page.png
rodney stop                           # ALWAYS stop when done
```

**Real session vs. isolated:** your real logged-in Chrome on macOS → `surf` · deep CDP debug →
`chrome-devtools-mcp` · fresh headless/CI → `rodney`. Matrix: [which-browser-tool.md](../../docs/browser-use/which-browser-tool.md).

## Commands

Every `<selector>` accepts **snapshot refs (`@e1`, `@e2`)**, CSS, XPath (`//…`), or shadow DOM (`host >>> inner`).

```bash
# snapshot & inspect (prefer snapshot -i over guessing CSS selectors)
rodney snapshot [-i] [-c] [--depth N] [--json]   # a11y tree with @eN refs (zero DOM mutation)
rodney text <sel> · attr <sel> <name> · html [sel] · js '<expr>'
# navigate & wait
rodney open <url> [--reuse] · waitstable · wait <sel> · waitidle · waitnav
# interact
rodney click <sel> · input <sel> <text> · type <text> · press <key>
rodney select <sel> <val> · file <sel> <path> · hover <sel> · download <sel> [file]
# capture, tabs, assertions (exit 1 on fail)
rodney screenshot [--full] [f] · screenshot-el <sel> [f] · pdf [f]
rodney pages [--json] · page <idx|t:id> · newpage [url] · closepage
rodney exists <sel> · visible <sel> · count <sel> · assert <expr> [expected]
# cookies, logins, sessions, window
rodney cookie-set <n> <v> · cookie-get [n] [--json] · cookie-clear [--domain d]
rodney login save|load|list|drop <name>           # portable cookies + localStorage (0600)
rodney sessions [prune] · watch · unwatch         # show/hide session window anytime
```

More (`rodney help <cmd>`): **Emulation** (`ua`, `timezone`, `locale`, `geo`, `media`, `device`, `viewport`) ·
**Network** (`mock`, `block`, `requests-start|stop`) · **Console** (`console-start|stop`) ·
**Video** (`start-video` / `stop-video`) · **Dialogs** (`dialog [--dismiss]`, arm first) ·
**A11y** (`ax-tree`, `ax-find`, `ax-node`) · **Cleanup** (`rodney-ps`, `rodney-cleanup`, `rodney-sessions`).

## Install

Requires binary `>=` [`MIN_VERSION`](MIN_VERSION) (`rodney --version`):

```bash
bash skills/rodney/install.sh                     # preferred: downloads release binary
# source fallback (Go 1.21+, branch skale):
git clone -b skale https://github.com/devskale/rodney.git && cd rodney && go build -ldflags="-s -w" -o ~/.local/bin/rodney .
```

## Gotchas

- **Always `rodney stop`** and **name your session** (`RODNEY_SESSION=<task>` or `--session <task>`).
  Never share a session name with another active run — `active_page` races between callers.
- **Re-run `rodney snapshot`** after navigation or major re-renders — `@eN` refs fail loudly if detached or on another tab.
- **`start` while already running is not a no-op** — check `rodney status || rodney start`.
- **Linux & macOS optimized:** Linux uses native `--headless` + `--disable-dev-shm-usage` (container/VM safe, `unwatch` is a safe no-op); macOS uses a TAL-safe minimized app window with background timer throttling disabled.
- **Exit codes:** `0` ok · `1` check/assertion failed (retry candidate) · `2` error (fix, don't retry).
- Full gotchas (env vars `ROD_CHROME_BIN`/`RODNEY_ORPHAN_TTL_HOURS`/`RODNEY_MAX_SESSIONS`, `js` quoting/async IIFE, zsh, frozen rod snapshot, macOS app-mode): [references/TROUBLESHOOTING.md](references/TROUBLESHOOTING.md).

## References

- [references/registry.md](references/registry.md) — **generated** (`scripts/gen-registry.sh --write`), byte-identical to `rodney help --json`.
- [references/commands.md](references/commands.md) — curated reference: flags, selectors (`@eN`/CSS/XPath/`>>>`), env vars, sessions.
- [references/examples.md](references/examples.md) — scraping, form filling, smoke test, and a11y audit scripts.
- [references/debugging.md](references/debugging.md) — screenshot time-series, validation checks, visible debugging.
- [references/network-interception.md](references/network-interception.md) — `mock` and `block` patterns.
- [references/dev-workflow.md](references/dev-workflow.md) — reload-assess-iterate loop, SPA URL state probes.
- [references/TROUBLESHOOTING.md](references/TROUBLESHOOTING.md) — exit codes, retry decision matrix, platform gotchas.
- [scripts/README.md](scripts/README.md) — `rodney-ps`, `rodney-cleanup`, `rodney-sessions`.
