# bladebro — stealth browser driver as a pi package (watch, unreviewed)

**Status:** 👀 watchlist — not installed, not played. First look 2026-12-12 from the npm package and the project docs only.
**Source:** [github.com/dondai44423/bladebro](https://github.com/dondai44423/bladebro) · npm `bladebro` 4.9.1 (2026-12-02) · Apache-2.0 · single maintainer, sponsor-funded.

## What it is

One Rust binary driving a Chromium-family browser over CDP with **five MCP tools**: `act`, `see`, `state`, `run`, `vision`. The same handlers sit behind a CLI (`bladebro nav …`) and an MCP server (`bladebro mcp`); the first command starts a local daemon that keeps tabs and page state until `bladebro stop`.

`pi install npm:bladebro` registers that binary as a stdio MCP server (`exposure: "direct"`, 180 s timeout). pi gets five native tools — `mcp__bladebro__act`, `mcp__bladebro__see`, `mcp__bladebro__state`, `mcp__bladebro__run`, `mcp__bladebro__vision` — with schemas straight from the binary. The npm package is only a launcher: about 10 kB, **no postinstall script**; the binary arrives through `optionalDependencies` per platform (`darwin-arm64` included), and SHA-256 checksums ship with the GitHub releases.

## Why it is on the list

- **Stealth.** The gap rodney has. Bladebro's own recorded run on browser-use's Stealth Bench V1: 68 / 80 (85 %) from one residential IP, no proxies, no CAPTCHA service (2026-08-25, Linux x86_64, stock Chromium; stock headful baseline about 49 %, headless about 3 %). **One self-measured run, not reproduced by us.**
- **Token-efficient loops.** A persistent "Live Page Model" with refs like `e5`; actions return a verdict plus the delta; `see content | outline | extract` for reads; `run` executes a plan with reads, actions, branches and bounded loops in one call. No independent token numbers exist.
- **MCP-native for pi.** No bash wrapper, no copied schemas. A direct alternative to agent-browser (Rust, daemon, `@ref` a11y tree, see [vcl-agent-browser.md](vcl-agent-browser.md)) and to Chrome DevTools MCP snapshots.
- **`vision`** returns a PNG, optionally marked with element refs.

## Browser modes and the Chrome 136+ rule

| Mode | Profile |
|---|---|
| **Agent browser** (default) | Bladebro launches and owns Chromium with a dedicated profile — a clean workspace. |
| `rb on` · `auto` | Attaches to a live debug endpoint if one is reachable, otherwise imports a clone. |
| `clone` | Imports your profile into a Bladebro-owned copy and refreshes it when your real browser writes newer cookies or storage. The source stays untouched and can stay open. |
| `profile` | Launches on your live profile; close the browser first. Their docs state our rule themselves: branded Chrome 136+ refuses remote debugging on its default data directory. |
| `attach` | An existing debug endpoint (`DevToolsActivePort`, Chrome 144+ `chrome://inspect#remote-debugging`, fixed-port Linux browsers). |

Real-browser mode disables the driver's page injection layer; perception, refs and actions remain. `rb pause` hands input back to you. Actions in a signed-in profile can affect the account — the same caveat surf has.

Cookie copying hits App-Bound Encryption off macOS ([browser-tools-comparison.md](browser-tools-comparison.md), 0.1.4): expect `clone` to work here, not on Windows or Linux.

## Network, data, limits

- **Update check is on by default**; `BLADE_NO_UPDATE_CHECK=1` skips it. No analytics are documented; the binary was not inspected.
- Data root `~/.local/state/blade` (legacy `~/.blade`): cookies, session snapshots, page artifacts — keep it private.
- Proxy: `BLADE_PROXY`; inline `user:pass@` credentials are refused.
- **Headed, not headless:** on a server it needs Xvfb plus a window manager. Not a match for rodney's CI lane.
- Not supported: cross-origin iframes, extensions, session video. Interactive challenges stop a task with `blocked:`.
- A prebuilt binary runs with your privileges and can act in signed-in profiles. The source is on GitHub; we have neither built nor audited it — a trust decision, as with any prebuilt driver.

## Fit for us

| | bladebro | rodney | agent-browser | chrome-devtools-mcp |
|---|---|---|---|---|
| Form factor | MCP tools + CLI | bash CLI | bash CLI | MCP tools |
| Stealth | ✅ (self-measured) | ❌ | ❌ | ❌ |
| Headless CI | ❌ (headed) | ✅ | ✅ | ❌ |
| Plan in one call | ✅ `run` | ❌ | batch mode | ❌ |
| Real session | `clone` / `attach` / `profile` | ❌ | `--profile` copy | `--autoConnect` |
| Network read (console / perf) | ❌ | ❌ | ✅ | ✅ |
| Assertions | verdicts + evidence | built-in | none | ❌ |
| Into pi | `pi install npm:bladebro` | skill | skill + binary | MCP via chrome-autoallow |

**Use it when:** a site blocks stock Chromium and rodney gets a bot-wall; or an agent loop on live pages burns tokens on snapshots.
**Not when:** CI, a11y audits, network traces, or the user's real session is the point (surf, chrome-devtools-mcp) — see [which-browser-tool.md](which-browser-tool.md).

## How we would play it (not done)

Per [the playgrounding regime](../development.md#the-playgrounding-regime) — never in the pi roster:

1. CLI only, no install into pi: `npx -y bladebro nav https://example.com`, `bladebro see model --json`, `bladebro stop`.
2. Tokens: `see model` against a chrome-devtools-mcp snapshot on the same page.
3. Stealth: two bot-protected pages that stop rodney; compare verdicts.
4. `rb clone` on this Mac: does the signed-in state arrive, is the source profile untouched?
5. Egress with `BLADE_NO_UPDATE_CHECK=1`: what does the binary still call?

Then move it to a numbered section of the comparison or to the graveyard, and set the watchlist verdict.

## References

- Project docs: [Setup](https://github.com/dondai44423/bladebro/blob/main/docs/setup.md) · [Tools](https://github.com/dondai44423/bladebro/blob/main/docs/tools.md) · [Browser modes](https://github.com/dondai44423/bladebro/blob/main/docs/browser-modes.md) · [Configuration](https://github.com/dondai44423/bladebro/blob/main/docs/configuration.md) · [Stealth Bench V1](https://github.com/dondai44423/bladebro/blob/main/STEALTH_BENCH.md)
- In-repo: [browser-tools-comparison.md](browser-tools-comparison.md) · [which-browser-tool.md](which-browser-tool.md) · [vcl-agent-browser.md](vcl-agent-browser.md) · [browser-session-reuse.md](browser-session-reuse.md)
