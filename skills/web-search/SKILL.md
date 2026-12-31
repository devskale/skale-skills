---
name: web-search
description: "Bash skill — run `web-search \"query\"` in your shell (not an MCP tool). Search the web; returns text, image, news, or video results. Use when the user wants to search or look something up."
license: MIT
compatibility: "Network + one of: Exa/Brave/Tavily/Duck key or a private SearXNG (via credgoo or env)"
metadata:
  version: "2.6.0"
---

# Web Search

```bash
web-search "your query"                       # auto-detects ideal backend
web-search "AI news" --categories news --time-range day
web-search "python async" --site github.com --max 15
web-search "cats" --categories images
```

Output is already concise markdown (10 results). No `head`, no `2>&1`, no `export PATH=`.
Need the full page? Pipe into `fetch-url "<url>"` — search finds, `fetch-url` reads.

## Auto-detected backends

Selection matches **query intent + available credentials** (env → `credgoo`), with loud
origin-labeled fallback on outage:

- **Web & news:** `Duck API` (own server: `WEB_SEARCH_BEARER` + `DUCK_API_URL`) → `Exa` (`credgoo exa`) → `Brave` (`credgoo brave`) → `Tavily` (`credgoo tavily`) → `SearXNG` (private `credgoo searx`, then public)
- **Images / videos:** `Brave` (if configured) → `SearXNG`
- **Operator queries (`--filetype`, `--inurl`):** `Duck API` → `Brave` → fallback

Force a specific backend when needed: `--exa`, `--brave`, `--tavily`, `--api` (Duck), `--searxng`.

## Options (only when needed)

| Option | Description |
|--------|-------------|
| `--max N` / `--page N` | Result count (default 10; Brave web and Tavily give at most 20) / page (default 1) |
| `--categories CAT` | `images` (with image URL), `news`, `videos`; SearXNG also `it`, `science`, `map`, `music`, … |
| `--time-range RANGE` | `day`, `week`, `month`, `year` (lowercase; works on all backends) |
| `--site DOMAIN` / `--exclude TERMS` / `--exact` | Domain filter, exclusions, exact phrase |
| `--filetype EXT` / `--inurl TEXT` | File type / URL fragment (Brave & Duck; others warn and ignore it) |
| `--language LANG` / `--region CODE` | Language (`en`, `de`) / region (`wt-wt`, `us-en`, `de-de`) |
| `--engines LIST` / `--backend LIST` | SearXNG engine list / Duck ddgs override (`yahoo,brave` or `auto`) |
| `--exa` / `--brave` / `--tavily` / `--api` / `--searxng` | Force backend |
| `--json` / `-v, --verbose` | Raw JSON to stdout / show chosen backend on stderr |
| `--update` / `--selfcheck` | Update skill / show version + credential health |

## Install & configure

```bash
pi install git:github.com/devskale/skale-skills   # pi package
./install.sh                                      # global ~/.local/bin/web-search (install.bat on Windows)
```

Needs **one configured backend**: public SearXNG instances block scripts almost everywhere, so without
credentials a search usually fails (and says so). Keys via `credgoo` (or env):
`EXA_API_KEY` (`credgoo exa`), `BRAVE_API_KEY` (`credgoo brave`), `TAVILY_API_KEY` (`credgoo tavily`),
`WEB_SEARCH_BEARER` + `DUCK_API_URL`, private SearXNG `searx` / `SEARXNG_URL` (`URL@USER@PASS`).

## Gotchas

- `-v` logs to **stderr** (safe to pipe stdout); errors always name their origin (`Exa API`, `Brave API`, `Duck API`, `SearXNG`).
- Duck `502` = upstream queue saturated — auto-falls back to SearXNG, or retry in a few seconds.
- Degraded SearXNG (`200` with empty results + suspended engines) automatically tries the next instance and warns loudly.
- Ad-click redirects (`bing.com/aclick`, `doubleclick.net`) are stripped client-side.
- The SearXNG login goes to the private instance only. Self-signed certificate there: `SEARXNG_INSECURE_TLS=1`.
- An option the chosen backend cannot apply is named on stderr, never dropped silently.
- Nothing found or an outage: auto-detect asks the next backend and says so on stderr.
- Exit codes: `0` = success, `1` = search error, `2` = wrong option or value.

## References

- [references/INDEX.md](references/INDEX.md) — worked recipes, full backend comparison (Exa/Brave/Tavily/Duck/SearXNG), region codes, auth setup, and troubleshooting. **Read when** tuning filters, regions, or debugging backend auth.
