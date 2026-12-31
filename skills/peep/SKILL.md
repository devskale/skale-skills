---
name: peep
description: "Bash skill — run `peep <command>` in your shell (not an MCP tool). Read X/Twitter via the `peep` CLI: tweets, threads, timelines, bookmarks, search. Use when the user wants to read or catch up on X/Twitter."
license: MIT
disable-model-invocation: true
compatibility: "Requires the peep binary (auto-installed) and X auth (cookies) for reading"
metadata:
  version: "0.9.5"
---

# peep 👀 — read X/Twitter from the CLI

**Knowledge skill** — the agent drives the `peep` CLI directly. Use peep to **READ**
(hits X's GraphQL with cookie auth; write commands `tweet`/`reply`/`follow` are disabled
by default unless `--allow-write` / `PEEP_ALLOW_WRITE=1`).

```bash
peep read https://x.com/user/status/123...   # tweet (URL or bare ID; shorthand: peep <id>)
peep thread 1234567890123456789              # author's self-reply chain (replies = all replies)
peep search "from:steipete" -n 5             # search (from:, since:, hashtags)
peep bookmarks -n 10                         # bookmarks (--folder-id, --all --max-pages 3)
peep home -n 20                              # feed (--following), mentions, user-tweets @h, likes, news --ai-only
peep whoami                                  # verify active X account
```

## Setup / Install

Standalone binary from [`devskale/peep`](https://github.com/devskale/peep/releases) (no Python/Node runtime):

```bash
# Option 1 — GitHub release binary (macOS; Linux x64: peep-linux-x64)
curl -sL https://github.com/devskale/peep/releases/download/latest/peep-darwin -o peep && chmod +x peep && mv peep ~/.local/bin/

# Option 2 — auto-detect install script (macOS + Linux x64)
curl -sL https://raw.githubusercontent.com/devskale/peep/main/scripts/install.sh | sh

# Option 3 — build from source (needs bun; required for Linux arm64)
git clone https://github.com/devskale/peep && cd peep && bun install && bun run build:binary
```

Launcher (`~/.local/bin/peep`, binary cached in `~/.cache/peep-skill/peep-bin`) checks GitHub every 7 days; dev builds are never auto-downgraded (`--update --force-realign` overrides):

```bash
peep --version && peep check && peep whoami   # verify binary + cookies + account
peep --selfcheck | peep --update              # launcher status / align binary to latest release
```

## Auth & Output

Reuses your logged-in X browser session: `--auth-token`/`--ct0` → `AUTH_TOKEN`/`CT0` → browser cookies (`--cookie-source`, `--chrome-profile-dir`; config at `~/.config/peep/config.json5`).

- **`--json`** (best for parsing) · **`--plain`** (deterministic text, no color/emoji) · **`--markdown`** · **`--render`** · **`--quote-depth N`**
- **Pagination:** `--max-pages N` **requires** `--all` or `--cursor` (exit 2 otherwise); paged `--json` returns `{ tweets, nextCursor }`.
- **Local cache (SQLite + FTS5 at `~/.peep/cache.db`):** `peep cache --stats`, `peep local-search "<q>"`, `peep starred --unread`, `peep inbox --score`.

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `403` / auth error | Cookies stale — re-log into x.com in browser, retry (`peep check`) |
| `404` on GraphQL op | Query ID rotated — `peep query-ids --fresh` or `peep --update` |
| `429` rate limit | Back off, lower `-n`, page less |
| Slow cookie prompt | `--cookie-timeout 30000` or pin `--chrome-profile-dir` |

Exit codes: `0` ok · `1` runtime (network/auth) · `2` invalid usage.

## References

- [references/commands.md](references/commands.md) — full command + flag reference (bookmarks expansion, news tabs, lists, social graph). **Read when** you need a flag not shown above.
- [references/data.md](references/data.md) — starred bookmarks, AI inbox, local FTS5 cache, archive import, blocks/mutes, bot-scan. **Read when** triaging bookmarks or working offline.
