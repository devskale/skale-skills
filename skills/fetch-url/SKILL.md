---
name: fetch-url
description: "Bash skill — run `fetch-url \"url\"` in your shell (not an MCP tool). Fetch and extract readable text from any web page. Use when the user wants to read an article, docs, or scrape a page."
license: MIT
compatibility: "Network + credgoo token for the bearer API"
metadata:
  version: "2.10.0"
---

# Fetch URL

```bash
fetch-url "https://example.com"          # That's it.
```

Extracts text from any webpage. Works globally after install. **No credentials needed** — pages are read on this machine; free third-party readers only step in when that fails.

## Keep it simple

- **Output is already cleaned.** No `head`, no `2>&1`. `fetch-url "url"` genügt. No URL yet? `web-search "query"` first — search finds, fetch-url reads.
- **Tool auto-selects per site** (articles/docs→defuddle, JS pages→render, Reddit/HN→w3m). `--tool` only when the default output is poor.
- **JS pages render locally by themselves.** Cloudflare wall? `--tool chrome`.
- **Confidential URL?** `--local` (or `FETCH_URL_LOCAL=1`) never asks a third party. Intranet/localhost URLs never do.

## Install & update

```bash
pi install git:github.com/devskale/skale-skills   # the pi package (loads the skill)
./install.sh                                      # once from this dir → global `fetch-url` (uv auto-installed)
fetch-url --update / --selfcheck                  # manual update / version+date
```

## Usage

```bash
fetch-url "https://example.com"           # Auto-selects best tool
fetch-url "https://reddit.com/r/python"   # Redirects to old.reddit.com, uses w3m
fetch-url "URL" --tool w3m               # Force specific tool (-v = verbose)
```

## Options

| Option | Description |
|--------|-------------|
| `--tool NAME` | direct, w3m, lynx, defuddle, render, jina, markdown, chrome, chawan, api |
| `--local` | Never send the URL to a third party |
| `-v, --verbose` | Show tool selection and redirects |
| `--no-clean` | Keep empty lines AND skip noise stripping (raw output) |
| `--update` | Update the skill now |
| `--selfcheck` | Show version and last update |

## Tools (Auto-Selected)

Selection: fast-path `Accept: text/markdown` first (zero third-party leak on
Cloudflare/Mintlify/docs/raw `.md`/`llms.txt`), then site hints (`settings.json`),
else defuddle → w3m → lynx → render → jina → markdown until the content check accepts.
A browser starts only when the HTML shows that the page needs JavaScript (then right after
defuddle) or when every light reader failed. 404, images and dead hosts fail at once. Only `jina`, `markdown` and `api` show the URL to
another server; stderr then says `NOTE  read via …`.

| Tool | Best For | Cost |
|------|----------|------|
| direct | Docs/blogs serving native `text/markdown`, raw `.md`, `llms.txt` | Free, local |
| w3m | Reddit, HN, simple HTML sites | Free, local |
| lynx | Wikipedia, text-heavy sites | Free, local |
| defuddle | Default: articles, docs, GitHub, Wikipedia (main content as Markdown; front pages/listings in full) | Free, local, needs Node |
| render | Only for pages that need JavaScript: headless Chrome, then defuddle | Free, local, needs Node (macOS: fetches its own windowless Chrome once, never opens yours) |
| jina | When nothing local works | Free API |
| markdown | StackOverflow, fallback | Free API (50/day) |
| api | Skale fetch endpoint (`amd.skale.dev`) | Free, needs credgoo key |
| chrome | Cloudflare/JS-protected sites | Free, needs Chrome |

## Site-Specific Behavior

Auto-selects per site (Reddit → old.reddit + w3m, StackOverflow blocks local readers → markdown, everything else → defuddle/render). Full per-site rankings: [references/sites.md](references/sites.md) — **read when** a site returns poor output.

## Configure (optional)

```bash
credgoo FETCH_URL_BEARER            # for the 'api' tool (no credgoo? uv tool install "credgoo @ git+https://github.com/devskale/python-openutils.git#subdirectory=packages/credgoo")
brew install w3m lynx chawan       # optional local browsers for better fallback
```

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `command not found` | Run `./install.sh` once, then `fetch-url "url"` — never full path, never `export PATH=` |
| gunzip error on GitHub | `--tool defuddle` (default for GitHub) |
| Empty result | `--tool chrome` / `--tool jina` |

## References

- [references/sites.md](references/sites.md) — per-site tool rankings. **Read when** a site returns poor output and you need to pick a better `--tool`.
- [references/github.md](references/github.md) — GitHub raw-URL patterns. **Read when** fetching GitHub file/README/directory content.
- [references/troubleshooting.md](references/troubleshooting.md) — detailed fixes. **Read when** a fetch fails or returns empty/garbled output.
- [dev/inspirations.md](dev/inspirations.md) — extraction engines worth studying (Defuddle, …). Maintainer notes (`dev/` — agent never loads these).
