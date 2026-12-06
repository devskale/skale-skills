---
disable-model-invocation: true
name: rodney
description: Drive a persistent headless Chrome from the CLI — one process keeps cookies and state across calls. Use when the user wants to scrape JS-rendered pages, screenshot, fill forms, export PDFs, or run browser tests in CI.
license: MIT
compatibility: "Requires Chrome/Chromium (system browser preferred since v0.12.0) and the rodney binary (installer downloads it)"
metadata:
  version: "1.1.0"
---

# Rodney — Chrome Automation

Rodney drives a persistent headless Chrome instance from the terminal. All commands share one long-running Chrome process — cookies, localStorage, and navigation state persist across invocations.

![Rodney architecture — short-lived CLI processes rendezvous via state.json through go-rod at one persistent headless Chrome](assets/rodney-architecture.png)

*How it fits together: every `rodney <cmd>` is a short-lived Go process that reconnects through `state.json` and the [go-rod](https://github.com/go-rod/rod) library to the same long-lived Chrome. Source of truth: [assets/rodney-architecture.html](assets/rodney-architecture.html) (PNG derived from it).*

## ⚠️ Usage: CLI Only — NOT an MCP Tool

Rodney is a **CLI tool**, not an MCP server. Use it via the **bash** tool only. Never call `mcp("rodney")`.

Every rodney session follows this pattern via bash:

```bash
rodney start                              # 1. Launch Chrome
rodney open <url>                         # 2. Navigate
rodney waitstable                         # 3. Wait for page to settle
# ... interact, scrape, screenshot ...     # 4. Do your work
rodney stop                               # 5. ALWAYS stop when done
```

**Important:**
- Call each command as a separate bash invocation (e.g. `rodney start`, then `rodney open <url>`, etc.)
- **Always `rodney stop`** when finished — otherwise Chrome runs until the next `start` sweeps it (minimized, 100–500 MB)
- Combine start → open → waitstable → work → stop in every workflow
- Other lifecycle commands: `rodney connect <host:port>` (attach to an already-running Chrome on a debug port), `rodney status` (browser info + active page)
- **Name your session** when other agents might run rodney too: `export RODNEY_SESSION=<task>` once (per script / agent pane) — every call is routed, or `rodney --session <task> …` per command (flag wins). Without it everything shares ONE global browser — another agent's `stop` kills your work. `rodney sessions` lists them, `rodney sessions prune` clears dead dirs.
- On macOS the window starts **hidden (minimized)** so rodney never disturbs the user's screen — `rodney watch` brings it up to look, `rodney unwatch` hides it again.
- **Reuse a login** instead of re-doing MFA/SSO: `rodney login save <name>` once, `rodney login load <name>` in any later session (CI, other Mac, `--incognito`). Files are 0600 and never printed.

> **`rodney --help` is the source of truth — use it to self-discover.** Rodney is an
> external dep whose feature set evolves. The command list below is only a **curated
> snapshot** and may be stale. **Always run `rodney --help` first** to see the actual
> installed commands, flags, and env vars, and drive your session from that output rather
> than trusting these docs. If a command errors or you suspect a newer flag exists,
> re-check `rodney --help`.

## Use the Latest Rodney

Rodney ships as release binaries built locally (not on PyPI). **Minimum version: see
[`MIN_VERSION`](MIN_VERSION)** (currently `0.13.6` — hidden sessions, `watch`/`unwatch`, `sessions`, `login`, `RODNEY_SESSION` env, start prunes dead dirs; video/pages/emulation split out; `go test -short` guardrail). Older
binaries panic on `rodney open about:blank` with a bare Go panic (exit 1). The gate is
enforced by scripts, not prose: `install.sh`/`install.bat` read `MIN_VERSION` and fail
the install if the downloaded asset is older, and `tests/rodney/test.sh` fails the suite.

```bash
rodney --version          # must satisfy MIN_VERSION
```

If older — refresh via the skill's installer (downloads the latest release binary,
no Go toolchain needed):

```bash
bash skills/rodney/install.sh
rodney --version          # confirm the refresh
```

Or manually, from the release page (darwin/linux × amd64/arm64 tarballs at
<https://github.com/devskale/rodney/releases/latest>):

```bash
curl -fsSL https://github.com/devskale/rodney/releases/latest/download/rodney-$(uname -s | tr '[:upper:]' '[:lower:]')-$(uname -m).tar.gz | tar -xz
mv rodney ~/.local/bin/
```

Then run `rodney --help` to discover the current command set.

## Install

Preferred — the skill installer (downloads the platform release binary):

```bash
bash skills/rodney/install.sh
```

Fallback — build the Go binary from source (from the `skale` branch; requires
Go 1.21+ and Chrome/Chromium, set `ROD_CHROME_BIN` if Chrome isn't at the
default location):

```bash
git clone -b skale https://github.com/devskale/rodney.git
cd rodney
go build -ldflags="-s -w" -o ~/.local/bin/rodney .   # put it on your PATH
```

Verify with `rodney --version` against [`MIN_VERSION`](MIN_VERSION) — the skill requires
that version or newer, and the installers refuse to leave an older binary in place.

## Project Setup

To add rodney to a project, put this in the project's AGENTS.md (adjust paths):

```markdown
## Browser Automation

Use rodney for headless Chrome automation (scraping, screenshots, forms, PDFs, a11y, smoke tests).
Install via `bash skills/rodney/install.sh` (release binary, no Go toolchain).
Always: `rodney start` → work → `rodney stop`. Self-discover commands with `rodney --help`.
```

## Quick Start

```bash
rodney start                          # Launch Chrome — hidden (minimized on macOS), no screen, no focus
rodney start --show                   # Launch visible from the start (rare — prefer start + `rodney watch`)
rodney open https://example.com       # Navigate
rodney text "h1"                      # Extract text
rodney screenshot page.png            # Screenshot
rodney stop                           # Shut down
```

## When to Use: `surf` vs `rodney` vs `chrome-devtools-mcp`

These three overlap; pick by whether you need the user's **real session** or a **clean
isolated browser**:

- **Real session on macOS, zero setup** → **`surf`** (AppleScript into the user's own Chrome — uses their logins, their tabs, visible).
- **Real session on any OS, or deep debug (console/network/perf)** → **`chrome-devtools-mcp`**.
- **Fresh isolated headless browser for scraping/forms/PDFs/a11y/CI** → **`rodney`** (this skill).

They compose — use `surf`/`chrome-devtools-mcp` on the user's real session, `rodney` for
isolated/headless jobs and CI. For the full agent-readable decision tree and feature
matrix, see **[docs/browser-use/which-browser-tool.md](../../docs/browser-use/which-browser-tool.md)**
(single source of truth).

## Commands

**The binary is the source of truth**: `rodney --help` (grouped overview), `rodney help <command>`
(canonical usage + flags), `rodney help --json` (full machine-readable registry — 83 commands).
Full curated reference with the *why/when*: [references/commands.md](references/commands.md).

The daily core:

```bash
# navigate & wait
rodney open <url> [--reuse]     # --reuse: switch to an existing page at that URL
rodney waitstable               # preferred over waitload for SPAs
# extract
rodney text <selector>          # one line per match
rodney js '<expr>'              # single quoted arg; results are stringified
# interact
rodney click <selector> · input <sel> <text> · type <text> · press <key>
rodney select <sel> <value> · file <sel> <path> · hover <sel>
# capture
rodney screenshot [--full] [f] · screenshot-el <sel> [f] · pdf [f]
# tabs
rodney pages [--json] · page <index|t:id> · newpage [url] · closepage
# cookies + portable logins
rodney cookie-set <n> <v> · cookie-get [n] [--json] · cookie-clear [--domain d]
rodney login save|load|list|drop <name>   # cookies + localStorage → named file, 0600
# sessions + window
rodney sessions [prune]   # list alive/dead; prune removes dead dirs (start does too)
rodney watch · unwatch      # show / hide (minimize) the session window — runtime, any time
# assertions (exit 1 on failure)
rodney exists <sel> · visible <sel> · count <sel> · assert <expr> [expected]
```

Beyond the core — the highlights (full details via `rodney help <cmd>`):

- **Emulation**: `ua`, `timezone`, `locale`, `geo --lat --lon`, `media --type print`
- **Network interception**: `mock <pattern> <response>` / `block <pattern>` — persistent foreground
  commands (own shell, Ctrl+C); full guide: [references/network-interception.md](references/network-interception.md)
- **Console & network**: `console` / `console-start|stop` (collector), `requests` / `requests-start|stop`
- **Video**: `start-video` / `stop-video [file]` (.gif default, .mp4 needs ffmpeg)
- **Dialogs**: `dialog [--dismiss]` — arm BEFORE triggering
- **Accessibility**: `ax-tree`, `ax-find --name N --role R`, `ax-node <sel>`
- **Downloads**: `download <selector> [file]`

## Sessions

| Type | State | Flag |
|------|-------|------|
| Global | `~/.rodney/` | default |
| Local | `./.rodney/` | `--local` |
| Named | `~/.rodney-sessions/<name>/` | `--session <name>` |

Use `--local` for per-project isolation. Auto-detects local if `./.rodney/state.json` exists.

**Parallel sessions:** `rodney --session <name> <cmd>` gives each session its own
state — its own `active_page` and its own Chrome (a session's `stop` kills only
its own browser). Combine with `open --reuse` and `page t:<id>` so parallel
sessions converge on pages instead of duplicating and drifting. Each named
session starts its own headless Chrome (full isolation, more RAM); it does
NOT share your visible Chrome or your logged-in profile.

**Agents on shared machines default to `--session <taskname>`** — interactive
use and agent runs then never fight over the global browser, and a `stop` from
one side cannot kill the other's Chrome (global `stop` shuts the shared one).

**A named session is shared by everyone who uses its name** (2026-12-06, a
reused `--session klark`): someone else opened a tab in it, and `active_page`
flipped between my commands — my `open` landed in my tab, the next `js` read
theirs. `page t:<id>` before each call does not close that race. If
`rodney --session <n> pages` lists a tab you did not open, **don't share the
session: start your own name** (`--session <task>-<n>`) and leave the other
one alone. Also: a `start` (incl. login helpers that call it) may print
`gc: killed N orphan rod-family browser process(es)` — check
`rodney-sessions` afterwards if another session mattered.

**Shell:** in zsh, `R="rodney --session x"; $R open …` fails (`command not
found: rodney --session x` — no word splitting). Use a function:
`r(){ rodney --session x "$@"; }`. Tab ids: `rodney pages | grep -o 't:[A-F0-9]*'`
also matches `t:3000` from `localhost:3000` — use `pages --json` or
`grep -oE 't:[A-F0-9]{16,}'`.

## Environment

| Variable | Default | Purpose |
|----------|---------|---------|
| `ROD_CHROME_BIN` | auto | Chrome binary path (go-rod standard) |
| `ROD_TIMEOUT` | `30` | Element query timeout (seconds, go-rod standard) |
| `RODNEY_HOME` | `~/.rodney` | Data directory |
| `RODNEY_ORPHAN_TTL_HOURS` | `24` | Orphan TTL: a session older than this is swept on the next `start` **even while its browser is still alive** (the hung-Chrome case — a live PID with a valid `state.json` used to be protected forever). `0` disables the age sweep. |
| `RODNEY_MAX_SESSIONS` | `6` | Cap on concurrent named sessions (`~/.rodney-sessions/*`). Beyond it, `start` refuses and names the sessions to stop. `0` disables the cap. |

## Gotchas

- **Always `rodney stop`** when done — otherwise a Chrome process lingers. The next `start` sweeps orphans (and anything older than `RODNEY_ORPHAN_TTL_HOURS`, default 24h), but "eventually collected" is not "cleaned up now": stop what you start.
- **`waitstable` is preferred** over `waitload` for SPAs and dynamic pages — `waitload` only fires on initial navigation, not on client-side renders.
- **`js` results are stringified** — arrays and objects come back as JSON strings. Pipe through `python3 -m json.tool` or use `--json` flags where available.
- **`js` takes a single string argument** — pass the whole expression as ONE quoted argument, including newlines: `rodney js '1 +\n2'` works. What fails is passing multiple separate args (`rodney js '1' '2'` → SyntaxError, only the first is wrapped). For complex logic, use an IIFE: `rodney js "(function(){ var els = document.querySelectorAll('.item'); return els[0].innerText; })()"`
- **`js` and async IIFEs — works on v0.13.0** (verified 2026-12-06): `rodney js '(async()=>{await new Promise(r=>setTimeout(r,2000));return "ok"})()'` returns `ok`, and a 3 s polling loop inside one call works (see [dev-workflow.md](references/dev-workflow.md) §SPA URL state). Older binaries failed with `-32000 Promise was collected` (staged clicks silently lost) — there: split into two synchronous calls (stage `window.__btn = …`, then act `window.__btn.click()`) or schedule inside the page (`setTimeout`).
- **Selectors are CSS only** — no XPath. Use `rodney js` for complex queries.
- **`start` while already running is NOT a no-op** — it launches a *second* Chrome process (new PID, new debug URL) and overwrites `state.json`, orphaning the old Chrome (which keeps running). Check first with `rodney status`, or `rodney stop` before re-`start`. In scripts, guard with `rodney status || rodney start`.
- **Clean up stale/orphan processes** with the bundled utilities (below).
- **`open` auto-adds `http://`** — for `https://` URLs, include the scheme explicitly. Special URLs (`about:`, `data:`, `blob:`, `javascript:`) are never prefixed (v0.12.1) — `rodney open about:blank` works.
- **Exit codes**: 0 = success, 1 = assertion failed, 2 = error (bad args, timeout, no browser).
- **Heavy React apps** (booking sites, SPAs with autocomplete dropdowns) may timeout on `click`/`input`. Workaround: use the site's public API directly (most airlines, travel sites have one), or use `rodney js` to set values programmatically.
- **⚠️ The rod-managed Chromium (`~/.cache/rod/browser/`) is a frozen 2024 Tip-of-Tree dev snapshot, not stable** — go-rod pins revision 1321438 (Chromium 128.0.6568.**0**) and has shipped no update since July 2024. On newer distros this snapshot can be **partially broken**: `text`/`Element.Text()` returns `""`, `type`/`InsertText` never lands, and the HistoryEmbeddings AI feature can SIGABRT the whole browser (see rodney#4, rodney#3 / diskfull 2026-10-07). **Since v0.12.0 rodney auto-prefers the system browser** (`launcher.LookPath()`: Chrome/Chromium/Edge) over the snapshot — `ROD_CHROME_BIN` is only needed as an explicit override or on boxes without a system browser. On older binaries: point `ROD_CHROME_BIN` at your system Chrome (`/opt/google/chrome/chrome` on Linux). If `text` hangs or returns empty on a fresh page, suspect the snapshot first (`rodney doctor` shows which browser is in use).
- **A system Chrome can itself be the problem — FIXED via app-mode (fork `854700c`)**: macOS „Automatic Termination" force-quits windowless Chrome ≤156 in `--headless` after ~30 s; `rodney start` therefore uses `--app=about:blank` on darwin. `RODNEY_TRUE_HEADLESS=1` restores real headless (expect the kill on affected builds). Full history + probe evidence: [references/TROUBLESHOOTING.md](references/TROUBLESHOOTING.md) §Common failure scenarios.

## Process visibility & cleanup

Rodney launches its own **headless Chromium** (downloaded via go-rod into
`~/.cache/rod/browser/...`), identified by its `--user-data-dir=*.rodney` — not by
"chrome" in the name. Two bundled utilities give you process visibility and zombie
prevention (they live in `skills/rodney/scripts/`, symlinked as `rodney-ps` /
`rodney-cleanup`):

```bash
rodney-ps --json           # managed vs orphan Chromium processes (machine-readable)
rodney-cleanup --clean     # remove stale state + kill orphans + purge old /tmp dirs
rodney-sessions            # list named sessions: pid, status, pages, age, size
rodney-sessions --stop-all # stop every RUNNING --session (graceful)
rodney-sessions --clean [--age 24h]  # remove dead session dirs (crash leftovers)
rodney-cleanup --json      # quick health check: is a browser running? how many orphans?
```

- **Check before `start`**: `rodney status || rodney start` avoids orphaning a live browser.
- **`--clean` is non-interactive** and only ever touches rodney-owned processes
  (`.rodney` user-data-dir) and `/tmp/chrome-*` dirs older than 24h — never your real Chrome.
- Handles both **global** (`~/.rodney/`) and **local** (`./.rodney/`) sessions.

## Retry patterns

Rodney exit codes: `0` = success, `1` = assertion/check failed (retry candidate),
`2` = error (bad args, timeout, no browser — **fix, don't retry**). For flaky
timing/network steps, retry in a shell loop instead of re-inspecting each time:

```bash
for i in 1 2 3; do
    rodney waitstable && rodney click "#submit" && break
    sleep 2
 done
```

Adapt strategy after 3+ same failures, escalate after 5+. Full decision matrix:
**[references/TROUBLESHOOTING.md](references/TROUBLESHOOTING.md)**.

## References

- **Tiered help — THE reference, fetched live from the CLI.** The binary carries its own registry; fetch it at runtime instead of trusting static docs:
  1. `rodney --help` — grouped overview of every command, flag, env var
  2. `rodney help <command>` — that command's usage, flags, and examples (canonical)
  3. `rodney help --json` — the full registry, machine-readable (83 commands)
  
  Run these first to discover the installed feature set — the binary updates independently of these docs (the installer pulls the latest release), so it may know commands this skill has never seen. When a command here doesn't behave as documented, or you need a capability the docs lack: trust the binary's help over these docs. New commands found via `--help` must surface into `references/commands.md` (the suite's drift check fails until documented).
- **[references/registry.md](references/registry.md)** — the binary's full command registry, **generated** (`scripts/gen-registry.sh --write`), never hand-edited: every command's usage, flags, examples, grouped. Byte-identical to `rodney help --json` by construction; regenerate after a binary update (the suite fails if stale).
- **[references/commands.md](references/commands.md)** — curated quick reference: one-liners per command plus gotchas, patterns, and cross-command notes the binary can't know about itself. Read this for the *why/when*, the registry for the *what/how*.
- **[references/examples.md](references/examples.md)** — Ready-to-use workflow scripts for scraping, form filling, smoke tests, and accessibility audits.
- **[references/debugging.md](references/debugging.md)** — Non-obvious debugging patterns: screenshot time-series, form validation checks, exit code chaining, and visible-mode debugging.
- **[references/network-interception.md](references/network-interception.md)** — Network mocking and blocking (`mock`/`block`): patterns, flags, and use cases for error-state/offline/deterministic testing.
- **[references/dev-workflow.md](references/dev-workflow.md)** — Dev loop: reload-assess-iterate, page inspection without screenshots, DOM structure, accessibility tree, layout queries.
- **[references/TROUBLESHOOTING.md](references/TROUBLESHOOTING.md)** — Exit codes, failure scenarios, stall detection, retry-vs-adapt decision matrix, cost-optimized retry.
- **[scripts/README.md](scripts/README.md)** — Process-management utilities (`rodney-ps` / `rodney-cleanup`): why the `.rodney` user-data-dir filter matters, install, modes.
