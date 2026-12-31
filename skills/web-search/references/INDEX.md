# Web Search Reference

## Common Search Patterns

### Finding Documentation
```bash
web-search "react hooks" --site react.dev
web-search "python requests" --site docs.python-requests.org
web-search "rust web framework" --site github.com
```

### Finding Code Examples
```bash
web-search "python asyncio example" --exclude youtube,reddit
web-search "TypeError NoneType" --site stackoverflow.com
web-search "docker compose" --site gist.github.com
```

### Research & Papers
```bash
web-search "machine learning transformers" --filetype pdf
web-search "LLM benchmarks 2024" --filetype pdf --timelimit y
```

### News & Current Events
```bash
web-search "AI regulation" --categories news --time-range day --max 20
web-search "tech news" --categories news --time-range week   # dated results via /duck/news
web-search "older coverage" --timelimit d --max 20           # text search, news-adjacent
```

### Troubleshooting Error Messages
```bash
web-search "TypeError: 'NoneType' object is not iterable" --exact
web-search "npm install fails" --exclude quora,reddit
```

## Query Building Rules

Brave and SearXNG get the flags as search operators in the query (with SearXNG it depends on the
engines whether they honour them; for `--site` web-search drops foreign hits itself):

| Input | Query sent |
|-------|------------|
| `--site github.com rust` | `rust site:github.com` |
| `--filetype pdf report` | `report filetype:pdf` |
| `--exclude youtube python` | `python -youtube` |
| `--exact "to be or not to be"` | `"to be or not to be"` |

What each backend can apply. Anything it cannot is named on stderr:

| Option | Exa | Brave | Tavily | Duck | SearXNG |
|--------|-----|-------|--------|------|---------|
| `--site`, `--exclude`, `--exact` | yes | yes | yes | yes (not news) | as operator |
| `--filetype`, `--inurl` | no | yes | no | yes (not news) | as operator |
| `--time-range`, `--timelimit` | yes | yes | yes | yes | yes |
| `--region` | yes | yes | no | yes | yes |
| `--language` | no | yes | no | no | yes |
| `--page` | first 100 results | 10 pages | first 20 results | yes | yes |
| `--max` up to | 100 | 20 (news/videos 50, images 100) | 20 | server | one page |

Exa and Tavily have no paging either: page N costs N requests, and a hit
can still repeat now and then because their ranking varies between requests. They have no "-term" operator: excluded words are filtered out of the results here, so
fewer than `--max` can remain.

## Options Reference

### General

| Option | Default | Description |
|--------|---------|-------------|
| `--max N` | 10 | Number of results (1-100) |
| `--page N` | 1 | Results page |
| `--json` | off | Output as JSON |
| `-v, --verbose` | off | Show backend name (printed to stderr) |

### Filters

| Option | Default | Description |
|--------|---------|-------------|
| `--site DOMAIN` | - | Limit to domain (e.g., github.com) |
| `--filetype EXT` | - | File extension (pdf, doc, txt, etc.) |
| `--inurl TEXT` | - | URL must contain text |
| `--exclude TERMS` | - | Comma-separated terms to exclude |
| `--exact` | false | Exact phrase match (wrap in quotes) |
| `--timelimit {d,w,m,y}` | - | Time filter: d=day, w=week, m=month, y=year |
| `--backend LIST` | server: `yahoo` | Duck only: ddgs engine override: comma list (`yahoo,brave`) or `auto` |
| `--region CODE` | wt-wt | Language-region (us-en, de-de, etc.) |

### Category, time, language

| Option | Default | Description |
|--------|---------|-------------|
| `--categories CAT` | general | images, news, videos on all fitting backends; general, it, science, map, music, files, social media go to SearXNG |
| `--engines LIST` | all | SearXNG only: comma-separated engines (e.g., google,bing) |
| `--time-range {day,week,month,year}` | - | Time filter (all backends) |
| `--language LANG` | en | Search language (e.g., en, de, ja): Brave and SearXNG |

### Backend Selection

| Option | Description |
|--------|-------------|
| `--exa` | Force Exa API (`EXA_API_KEY` / `credgoo exa`) |
| `--brave` | Force Brave Search API (`BRAVE_API_KEY` / `credgoo brave`) |
| `--tavily` | Force Tavily API (`TAVILY_API_KEY` / `credgoo tavily`) |
| `--api` | Force Duck API backend (`WEB_SEARCH_BEARER` + `DUCK_API_URL`) |
| `--searxng` | Force SearXNG backend |

Default auto-detection matches **query intent + available credentials** (with loud fallback on backend errors):
- **Web / News:** `Duck → private SearXNG → Exa → Brave → Tavily → public SearXNG`
- **Images / Videos:** `private SearXNG → Brave → public SearXNG`
- **`--filetype` / `--inurl`:** `Duck → private SearXNG → Brave → Exa → Tavily → public SearXNG`
- **`--backend <list>`:** `Duck → ...` · **`--engines <list>`:** `SearXNG`

## Backends

| Backend | Credentials (env → credgoo) | Strengths | Best For |
|---------|-----------------------------|-----------|----------|
| **Exa** | `EXA_API_KEY` / `credgoo exa` | Neural+keyword hybrid, clean highlights, `--site`/`--exclude`/date | General research, technical docs, news |
| **Brave** | `BRAVE_API_KEY` / `credgoo brave` | Fast independent index, full web operators, web/news/images/videos | Operator queries, fresh web, media |
| **Tavily** | `TAVILY_API_KEY` / `credgoo tavily` | AI-curated excerpts, `general`/`news` topics | Agent summaries & current events |
| **Duck API** | `WEB_SEARCH_BEARER` + `DUCK_API_URL` | Full filters, `--backend` override, `/duck/news` | Team cached search & domain/filetype filters |
| **SearXNG** | `credgoo searx` / `SEARXNG_URL` | Free if self-hosted, `--categories`, `--engines` | Images/videos, own infrastructure |

## Region Codes

| Code | Region |
|------|--------|
| `wt-wt` | Worldwide (default) |
| `us-en` | US English |
| `uk-en` | UK English |
| `de-de` | Germany |
| `fr-fr` | France |
| `es-es` | Spain |
| `ja-jp` | Japan |
| `zh-cn` | China |

## Authentication

Set `WEB_SEARCH_BEARER` token via (in priority order):

1. **Environment variable:**
   ```bash
   export WEB_SEARCH_BEARER="your_token"
   ```

2. **Credgoo** (retrieve the shared team token):
   ```bash
   credgoo WEB_SEARCH_BEARER
   ```

For private SearXNG (retrieve the shared team instance from credgoo):
```bash
credgoo searx   # Returns: URL@username@password
export SEARXNG_URL="https://host@user@password"   # or via env; the password may contain "@"
```

The login is sent to this instance only, never to the public ones and never along a redirect.
Certificates are verified; for a self-signed one set `SEARXNG_INSECURE_TLS=1`.

**Public instances are a last resort.** Checked 2026-12-31: of the 75 instances searx.space listed as
up, none answered a script with JSON (429, 403 or an HTML page). Configure at least one backend.

## Tips & Tricks

### Reduce Noise
```bash
web-search "tutorial" --exclude pinterest,quora,facebook
```

### Pagination
```bash
web-search "rust gui" --max 10 --page 1
web-search "rust gui" --max 10 --page 2
```

### Backend Differences
```bash
# --site works on every backend
web-search "react hooks" --site react.dev

# SearXNG: supports --categories and --engines
web-search "cute cats" --categories images
web-search "test" --searxng --engines google,bing
```

## Troubleshooting

| Error | Solution |
|-------|----------|
| "Bearer token is required" | Set `WEB_SEARCH_BEARER` env var or use `--searxng` for public search |
| "SearXNG error: all N instances failed" | Public instances block scripts; use the shared private SearXNG via `credgoo searx` |
| "No results found" | Simplify query, try different backend |
| "Warning: --x ignored" | The backend cannot apply it, see the table above; force another one, e.g. `--brave` |
| 404 on empty query | Provide a non-empty search query (validated client-side since v2.2.1) |
| 502 backend unavailable | All upstream backends failed or the ddgs queue is saturated — wait a few seconds and retry; do not hammer |
| Thin/sparse results from Duck | Try `--backend auto` (multi-engine) or `--backend brave,mojeek` |
| Exit code 1 | Search error — backend failure, auth error, or all instances down |
| Exit code 2 | Wrong option or value (unknown category, `--max 0`) |

## Duck API backend chain (2026-09 server, v1.3.0)

`/duck/search` and `/duck/news` run: **query cache** (12h TTL, 15min with `timelimit`) → **ddgs/yahoo on amd** → **private SearXNG via lubu** (circuit-breaker protected). Consequences:

- Identical queries within the TTL return identical cached results — fast repeats.
- `404` = genuinely no results; `502` = all backends failed or queue saturated (retry later).
- `--backend` overrides the server-pinned `yahoo` engine per request (`auto` = multi-engine).
- Ad-click redirects (`bing.com/aclick`, `doubleclick.net`, `google.com/aclk`) are filtered client-side.
