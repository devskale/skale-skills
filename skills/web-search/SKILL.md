---
name: web-search
description: "Bash skill — run `web-search \"query\"` in your shell (not an MCP tool). Search the web; returns text, image, news, or video results. Use when the user wants to search or look something up."
license: MIT
compatibility: "Network (Exa/Brave/Tavily/Duck API via credgoo, or zero-config SearXNG)"
metadata:
  version: "2.5.2"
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

## Auto-detected backends (zero config → SOTA APIs)

Selection matches **query intent + available credentials** (env → `credgoo`), with loud
origin-labeled fallback on outage:

- **Web & news:** `Exa` (`credgoo exa`) → `Brave` (`credgoo brave`) → `Tavily` (`credgoo tavily`) → `Duck API` (`WEB_SEARCH_BEARER` + `DUCK_API_URL`) → `SearXNG` (private `credgoo searx`, then public)
- **Images / videos:** `Brave` (if configured) → `SearXNG`
- **Operator queries (`--filetype`, `--inurl`):** `Brave` → `Duck API` → fallback

Force a specific backend when needed: `--exa`, `--brave`, `--tavily`, `--api` (Duck), `--searxng`.

## Options (only when needed)

| Option | Description |
|--------|-------------|
| `--max N` / `--page N` | Result count (default 10) / page (default 1) |
| `--categories CAT` | `images`, `news`, `videos` |
| `--time-range RANGE` | `day`, `week`, `month`, `year` (lowercase; works on all backends) |
| `--site DOMAIN` / `--exclude TERMS` / `--exact` | Domain filter, exclusions, exact phrase |
| `--filetype EXT` / `--inurl TEXT` | File type / URL fragment (Brave & Duck) |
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

Works with **zero credentials** (public SearXNG). Optional keys via `credgoo` (or env):
`EXA_API_KEY` (`credgoo exa`), `BRAVE_API_KEY` (`credgoo brave`), `TAVILY_API_KEY` (`credgoo tavily`),
`WEB_SEARCH_BEARER` + `DUCK_API_URL`, `searx`.

## Gotchas

- `-v` logs to **stderr** (safe to pipe stdout); errors always name their origin (`Exa API`, `Brave API`, `Duck API`, `SearXNG`).
- Duck `502` = upstream queue saturated — auto-falls back to SearXNG, or retry in a few seconds.
- Degraded SearXNG (`200` with empty results + suspended engines) automatically tries the next instance and warns loudly.
- Ad-click redirects (`bing.com/aclick`, `doubleclick.net`) are stripped client-side.
- Exit codes: `0` = success, `1` = search error.

## References

- [references/INDEX.md](references/INDEX.md) — worked recipes, full backend comparison (Exa/Brave/Tavily/Duck/SearXNG), region codes, auth setup, and troubleshooting. **Read when** tuning filters, regions, or debugging backend auth.
