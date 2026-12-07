# Firecrawl Local as a local scrape/crawl engine for web-search + fetch-url — idea

Status: **idea** — decided direction, deliberately not implemented. Nothing in this repo
depends on it. Listed in [ideas.md](ideas.md).

## Idea

Use [Firecrawl Local](https://github.com/firecrawl/firecrawl) (`firecrawl-local`, a single
Rust binary) as a local scrape/crawl/map engine and integrate it into the two web skills:

- **fetch-url**: add `firecrawl` as a tool in the auto-selection chain and as a `--tool`
  option — a local, free, markdown-first extractor for JS-heavy sites (currently the gap
  between `defuddle`/`w3m` and the third-party `jina`/`markdown` APIs and explicit-only
  `chrome`).
- **web-search**: use `firecrawl-local crawl/map` when a search result needs whole-site
  context (docs crawls, `--site` deep-dives) instead of looping `fetch-url` per page.

## What Firecrawl Local offers

- `scrape <url> --markdown` — single page to clean markdown (local, no API key).
- `crawl <url> --limit N --out ./pages` — whole-site crawl, one markdown file per page.
- `map <url>` — list every URL on a site.
- JS pages render in the machine's own Chrome/Chromium; PDFs and Office docs parsed
  locally. Static pages work without a browser.
- `serve` — Firecrawl v2 API on localhost:3002, so anything written against the
  Firecrawl API runs unchanged against the local binary.
- `init` — registers itself as an MCP server in detected agent configs (we would NOT use
  this; integration would go through the CLI, not MCP, to match the skills' bash-first
  design).

Install: `cargo install firecrawl-local` (needs Rust + C compiler; on macOS
`xcode-select --install`). Cargo is present on this machine; `firecrawl-local` is not
installed yet.

## Why it is only an idea

- It adds a Rust build dependency (`cargo install` compiles from source, minutes of
  build time) that the skills currently don't require — both are uv/pip-only today.
- The current chain already covers most sites: local `w3m`/`lynx`/`defuddle`, remote
  `jina`/`markdown`, explicit `chrome` for the hard cases. Firecrawl's marginal win is
  local JS rendering + whole-site crawls — real, but not yet a felt gap.
- The `crawl`/`map` use case (site-wide context for web-search) is a new capability
  class, not a drop-in replacement for anything — it deserves its own design pass
  (output dir conventions, resume, how results feed back into search answers).

## What integration would look like (when picked up)

1. `fetch-url`: new tool `firecrawl` in `settings.json` tool table + fallback chain after
   `defuddle`, before `jina` (local before remote). Requires a binary check with a clear
   "install via cargo install firecrawl-local" hint when missing.
2. `web-search`: a `--crawl <url>` mode or a follow-up recipe in references/ that shells
   out to `firecrawl-local crawl --limit 50` and returns a merged digest.
3. Tests: `tests/fetch-url/test.sh` gains a firecrawl case that skips honestly (WARN)
   when the binary is absent — same pattern as the live-browser suites.

## Related

- fetch-url references: [skills/fetch-url/references/sites.md](../skills/fetch-url/references/sites.md)
- web-search references: [skills/web-search/references/INDEX.md](../skills/web-search/references/INDEX.md)
- Upstream: https://github.com/firecrawl/firecrawl (AGPL-3.0 for the self-hosted server;
  check the Local binary's license terms before shipping anything that bundles it)
