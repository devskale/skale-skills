<div align="center">

# Skale Skills

**One install turns any AI coding agent into a web-fetching, browser-driving, image-generating powerhouse.**

[![built for pi](https://img.shields.io/badge/built_for-pi-7c3aed?style=flat-square)](https://pi.dev)
[![agents](https://img.shields.io/badge/works_with-pi_·_Claude_Code_·_Codex_·_OpenCode-1f6feb?style=flat-square)](#selective--other-agents)
[![skills](https://img.shields.io/badge/skills-15_·_extensions-6-success?style=flat-square)](#whats-included)
[![platform](https://img.shields.io/badge/platform-macOS_·_Linux_·_Windows-lightgrey?style=flat-square)](#install)
[![creds](https://img.shields.io/badge/credentials-credgoo-critical?style=flat-square)](#credentials--credgoo)

A [pi](https://pi.dev) package of **skills, extensions, and prompts** — credential-safe, zero-config defaults, works anywhere that speaks skills/MCP.

</div>

---

## Install

```bash
pi install git:github.com/devskale/skale-skills
```

**One command loads every skill, extension, and prompt into [pi](https://pi.dev).** Public backends work with zero credentials — install and go. For the full setup (all global shell commands in `~/.local/bin`, zcode symlinks, pi package sync), run the repo installer:

```bash
./install.sh        # idempotent — safe to re-run (install.bat on Windows)
```

Per-skill commands still install standalone: `./skills/web-search/install.sh`.

> Want to try without installing? `pi -e git:github.com/devskale/skale-skills`
> On Claude Code, Codex, or OpenCode, or need just a few skills? → [Selective & other agents](#selective--other-agents)

---

## Highlights

| | |
|---|---|
| 🔍 **Web search** | SearXNG out-of-the-box + optional Duck API for `site:`/`filetype:` filters, images, news, video |
| 📄 **Page fetch** | Readable text from any URL — auto-selects `w3m`/`lynx`/reader APIs with smart fallback |
| 🏄 **Real-session browser** | Drive your *actual*, logged-in Chrome — no daemon, no debug port, no dialogs |
| 🤖 **Headless browser** | Scrape, screenshot, PDF, a11y audits, CI assertions on isolated Chrome |
| 🎬 **YouTube + media** | Search via Invidious; download video/audio/subtitles/transcripts (yt-dlp) |
| 🎨 **Diagrams & images** | D2 + figure compositing; text→image (Pollinations/TU) the model can see and iterate on |
| 🖼 **Pages that share themselves** | One self-contained HTML per topic — house skin (4 flavors), parallel quality gates, AI-slop lint (fail-closed), stable share URLs that edit in place |
| 🔐 **Credential-safe** | All keys flow through [credgoo](#credentials--credgoo) — no `.env` with real tokens |
| 🧩 **Cross-agent** | Native pi package; also installable into Claude Code, Codex, OpenCode |

---

## Architecture

<p align="center">
  <img src="docs/architecture.svg" alt="skale-skills architecture" width="720">
</p>

**pi** loads this package (skills + extensions + prompts); skills reach **credgoo** for credentials and the **Web** for fetch / search / browser control.

Source: [`docs/architecture.d2`](docs/architecture.d2) · edit and re-render with `d2 docs/architecture.d2 docs/architecture.svg`.

---

## Flagship skills

Five skills are production-hardened — full docs and flow diagrams (most ship test suites too). Each entry indexes its own sub-site of documentation.

### 🏄 `surf` — drive your real Chrome

⭐ **No daemon, no debug port, no extension, no per-connection “Allow remote debugging?” dialog.** 30+ commands, CI assertions, `--json`, zero deps.

<p align="center">
  <img src="docs/diagrams/surf-flow.png" alt="surf flow — how a command reaches your real Chrome" width="560">
</p>

```bash
surf setup && surf tabs
surf select w2.t5 && surf text "h1"            # read a background tab, no focus steal
surf fill "input[name=q]" "x" && surf submit "form"
surf wait ".result" && surf assert '...' '5'    # exit 1 on fail
```

📖 [guide + comparison](docs/browser-use/surf.md) · [command reference](skills/surf/references/commands.md) · [source](skills/surf) · [tests](tests/surf/furious.sh)

### 🔍 `web-search` — backend auto-select

Public SearXNG out-of-the-box (or private via `credgoo searx`); optional Duck API (`credgoo WEB_SEARCH_BEARER`) for advanced filters. Images, news, videos.

<p align="center">
  <img src="docs/diagrams/web-search-flow.png" alt="web-search — backend auto-select" width="560">
</p>

```bash
web-search "agentic browser 2026" --max 10
web-search "swift" --categories images
web-search "openai" --time-range week
```

📖 [SKILL.md](skills/web-search/SKILL.md) · [references](skills/web-search/references) · [source](skills/web-search)

### 📄 `fetch-url` — extract readable text

Readable text from any page; auto-selects the best tool with smart fallback (`w3m`/`lynx`/`chawan` + reader APIs). Works on Reddit, StackOverflow, GitHub, docs.

<p align="center">
  <img src="docs/diagrams/fetch-url-flow.png" alt="fetch-url — the fallback chain" width="560">
</p>

```bash
fetch-url "https://news.ycombinator.com"
fetch-url "https://github.com/devskale/skale-skills"
```

📖 [SKILL.md](skills/fetch-url/SKILL.md) · [references](skills/fetch-url/references) · [source](skills/fetch-url)

### 🎨 `figure` — hand-drawn architecture figures

Write a small spec (nodes + edges + numbered step badges), get a consistent **hand-drawn SVG + PNG** — sketchy Excalidraw style, pastel fills, dashed arrows, semantic colour. The bundled Node compositor assembles CC0 icons + the Patrick Hand font. Same spec → identical figure every time.

<p align="center">
  <img src="docs/images/figure.png" alt="figure example" width="560">
</p>

📖 [SKILL.md](skills/figure/SKILL.md) · [source](skills/figure)

### 🖼 `visualize` — one self-contained HTML, one stable URL

Turn any set of things into **one self-contained HTML page** — report, comparison, block diagram, timeline — and share it with a URL that **stays valid while you edit**: the pin ledger maps each file to its URL, re-sharing is a PUT in place.

<p align="center">
  <img src="docs/diagrams/visualize-flavors.png" alt="visualize — one system, four skin flavors" width="560">
</p>
<p align="center">
  <img src="docs/diagrams/visualize-showcase.png" alt="visualize — every pattern on one page" width="560">
</p>

- **Ready-made views** — `flow`, `impact` ("what breaks if…?"), `mindmap`, `orgchart`, `mermaid`, `html`: describe the page as JSON, `visualize build` does layout, phone version and interaction ([how](skills/visualize/references/views.md)).
- **House skin v3, four flavors** — `paper` (editorial), `swiss` (poster stats), `terminal` (infra/CLI), `blueprint` (architecture). Style by construction: start from the skin, not blank CSS.
- **`visualize gate`** — all quality gates in parallel behind one command (self-contained check, slop lint, dataviz integrity, JS syntax); exit 1 if any fails.
- **AI-slop lint, fail-closed** — card-edge accents and violet fills fail the share (`exit 1`). No API or no token? The gate degrades to a local hard-ban subset (the same three bans, still `exit 1` on a hit) and reports the mode — it never silently skips. `exit 3` is the residual "could not check at all".
- **Templates** — block diagram (SVG arrows, blueprint flavor), before/after, module diff, timeline, report, cards, cheatsheet, barchart.

```bash
visualize build page.json     # page description + ready-made views → page.html
visualize look page.html      # see it in a hidden Chrome, desktop + phone
visualize gate page.html      # all gates parallel: validate + slop + chartcheck + jscheck
visualize share page.html     # → URL; re-share = same URL (PUT in place)
```

📖 [SKILL.md](skills/visualize/SKILL.md) · [templates](skills/visualize/templates) · [references](skills/visualize/references) · [source](skills/visualize) · [tests](tests/visualize/test.sh)

---

### 🔓 `chrome-autoallow` — unblock the Chrome DevTools MCP

The `mcp.json` entrypoint for `chrome-devtools-mcp --autoConnect`: arms an Accessibility watcher when the server spawns and presses **Allow** in Chrome's “Allow remote debugging?” dialog (asked once per Chrome run) — nothing else. No daemon; installed as a symlink, so it never drifts from the source.

```json
{"mcpServers":{"chrome-devtools":{"command":"chrome-autoallow","args":["run","--autoConnect","--channel=beta"]}}}
```

📖 [skill](skills/chrome-autoallow/SKILL.md) · [setup guide + config locations](docs/browser-use/chrome-dev.md) · [tests](tests/chrome-autoallow/test.sh)

## Quick start

```bash
# 1. Install everything into pi
pi install git:github.com/devskale/skale-skills

# 2. Browse & automate your real Chrome
#    (one-time: Chrome → View → Developer → Allow JavaScript from Apple Events)
surf setup && surf tabs

# 3. Fetch a page · search the web · pull a transcript
fetch-url "https://news.ycombinator.com"
web-search "agentic browser 2026" --max 10
vtd transcript --url 'https://youtube.com/watch?v=…'

# 4. Turn it into one shareable page (stable URL — re-share edits in place)
visualize gate page.html && visualize share page.html
```

---

## What's included

### Skills

| Skill | What it does |
|---|---|
| **[surf](skills/surf)** ⭐ | Drive your real, logged-in Chrome via AppleScript — no ack, no deps |
| **[web-search](skills/web-search)** ⭐ | Web search via SearXNG + Duck API (images, news, videos) |
| **[fetch-url](skills/fetch-url)** ⭐ | Web content extraction with smart fallback (Reddit, SO, GitHub, docs) |
| **[figure](skills/figure)** ⭐ | Hand-drawn architecture/pipeline figures from a small spec |
| **[rodney](skills/rodney)** | Headless Chrome automation (scrape, screenshot, PDF, a11y, CI assertions) |
| **[youtube](skills/youtube)** | YouTube search, anonymous via Invidious first (`--anonymous`: only) |
| **[video-transcript-downloader](skills/video-transcript-downloader)** | Download video/audio/subtitles/transcripts (yt-dlp) |
| **[d2](skills/d2)** | Diagrams-as-code with the D2 language |
| ~~**viewimg**~~ | **DEPRECATED** — use `read img.jpg` (canonical) or `read_image`/`/readimg` for VLM analysis. Archived at [`deprecated/viewimg/`](deprecated/viewimg/); [migration guide](docs/image-display-deprecation.md) |
| **[visualize](skills/visualize)** ⭐ | One self-contained HTML per topic — house skin (4 flavors), parallel gates, share with a stable URL (re-share = PUT in place) |
| **[peep](skills/peep)** | Read X/Twitter via the `peep` CLI (timelines, threads, search, bookmarks) |
| **[improve-ux](skills/improve-ux)** | UI/UX improvements grounded in curated reference sites, with a rating loop |
| **[tts-prep](skills/tts-prep)** | Turn Hacker News, an article or a topic into a script for the ear and speak it with the local TTS rig (guide, no command) |
| **[issues](skills/issues)** | Cross-machine issue kanban (`.work/<project>/issues/`) — board, triage, doctor |
| **[pdf2mark](skills/pdf2mark)** | PDF → Markdown — local extraction, cloud-OCR fallback for scans |
| **[chrome-autoallow](skills/chrome-autoallow)** | Unblocks the Chrome DevTools MCP — auto-clicks Chrome's “Allow remote debugging?” dialog (macOS) |
| **[skillbert](skills/skillbert)** | pi skill enablement — list/enable/disable across scopes, groups, `why`, `doctor` |

_Retired: 6 skills (todo, agent-skill-creator, agents-md-init, command-creator, improve-skill, readme-write) moved to [`deprecated/`](deprecated/)._

_Naming-brainstorm archive: [SKILL-NAMES.md](SKILL-NAMES.md) — every candidate name from the December 2026 session._

### Extensions (pi)

| Extension | What it does |
|---|---|
| **[heartbeat](extensions/heartbeat.ts)** | Recurring reminder/heartbeat timer the agent can start/stop |
| **[statusline](extensions/statusline.ts)** | Custom footer — machine name, token stats, context usage |
| **[xmodel](extensions/xmodel.ts)** | Model/thinking fast-switcher + vision pipeline — `read` is display-only (never VLM), understanding is opt-in via `read_image` tool / `/readimg` command |
| **[imagegen](extensions/imagegen.ts)** | Text→image (any provider/modelid, self-healing defaults) with ASCII preview + `read` for inline display |
| **[image-slim](extensions/image-slim.ts)** | Strips image payloads from compaction summaries — keeps context lean on image-heavy sessions |
| **[model-updater](extensions/model-updater.ts)** | pi-native model catalog with modelupdater parity — `/model-sync plan\|apply\|explain\|import-excludes`; pi keeps the curated list fresh in `models-store.json` (opt-in: `~/.pi/agent/model-updater.json`) |

### Prompts

| Prompt | What it does |
|---|---|
| **[learn](prompts/learn.md)** | Learning and study workflow |

---

## Credentials — credgoo

All keys flow through [credgoo](docs/credgoo.md) — no `.env` with real tokens, no hardcoded secrets:

```bash
credgoo --setup                 # first-time setup
credgoo WEB_SEARCH_BEARER       # fetch a key (prints to stdout)
```

Resolution order: **env var → credgoo → `.env`** (gitignored, last resort). Current services: `WEB_SEARCH_BEARER`, `FETCH_URL_BEARER`, `searx`.

> Public backends (SearXNG, free reader APIs) need **no credentials at all** — they're the zero-config default.

---

## Selective & other agents

### pi (native) — selective install

Install the package once, then activate only the skills you use. **All 15 skills ship in the package** — every one is toggleable in `pi config` (or `pi config -l` for project scope), regardless of which are active. This example turns on only `web-search` and `fetch-url`; the rest are listed as comments — uncomment any to activate:

```jsonc
// ~/.pi/agent/settings.json
{
  "packages": [{
    "source": "git:github.com/devskale/skale-skills",
    "skills": [
      "web-search",   // ✅ active
      "fetch-url",    // ✅ active
      // "surf",                       // uncomment any line to activate
      // "rodney",
      // "youtube",
      // "video-transcript-downloader",
      // "d2",
      // "figure",
      // "visualize",
      // "peep",
      // "issues",
      // "pdf2mark",                   // disable-model-invocation: callable, not auto-routed
      // "improve-ux",
      // "skillbert",
      // "chrome-autoallow",           // macOS only
    ],
    "extensions": ["extensions/heartbeat.ts", "extensions/statusline.ts", "extensions/xmodel.ts"]
  }]
}
```

Prefer a checklist? `pi config` opens a TUI of every skill/extension from installed packages — **space** to toggle, **Tab** to switch scope.

Filter semantics: omit a key = load **all** of that type · `[]` = load **none** · plain names = **whitelist** (only these load).

📖 [docs/installation.md](docs/installation.md) (install + activate + the loose-symlink conflict gotcha)

### One-liners (skale.dev relay)

Every skill installs with one line — the relay picks the right path for the machine (pi-native if pi is there, else the open skills CLI):

```bash
curl -fsSL https://skale.dev/s/visualize | bash    # one skill (pi → npx fallback)
curl -fsSL https://skale.dev/s/pi | bash -s visualize                 # one skill, pi whitelist
curl -fsSL https://skale.dev/s/pi | bash -s fetch-url web-search surf # a subset
curl -fsSL https://skale.dev/s/pi | bash -s all                       # the whole repo (= pi install)
curl -fsSL https://skale.dev/s/pi                                      # usage + installable list
curl -fsSL https://skale.dev/s/available                              # agent-readable slug list
```

### Claude Code, Codex, OpenCode

```bash
npx skills@latest add devskale/skale-skills --skill visualize -g   # skills CLI (80+ agents)
openskills install devskale/skale-skills                           # OpenSkills

# or symlink any single skill (works everywhere)
ln -s "$PWD/skills/surf" ~/.pi/agent/skills/surf
ln -s "$PWD/skills/surf" ~/.claude/skills/surf
```

---

## Managing skills across agents

Install skills into pi or other agents using the ecosystem's standard tools:

```bash
openskills install <org>/<repo>       # multi-agent skill installer
npx @anthropic-ai/skills add <name>   # Anthropic skills
# browse/discover: https://skills.sh
```

See [`RECOMMENDED-SKILLS.md`](RECOMMENDED-SKILLS.md) for the full list of sources.

---

## Docs

| Topic | Doc |
|---|---|
| Browser automation (surf, rodney, chrome-devtools-mcp comparison) | [docs/browser-use/](docs/browser-use/) |
| Skill flow diagrams (web-search, fetch-url, surf, figure) | [docs/skill-diagrams.md](docs/skill-diagrams.md) |
| Install & activate | [docs/installation.md](docs/installation.md) |
| Dev loop (edit → ship → clean) | [docs/development.md](docs/development.md) |
| Credentials (credgoo) | [docs/credgoo.md](docs/credgoo.md) |
| Text-to-Speech (sttts-Stack: speak.sh, API, Streaming) | [docs/tts.md](docs/tts.md) |
| Coding guidelines grounding (Codex learnings) | [docs/codex-learnings.md](docs/codex-learnings.md) |
| Authoring best practices | [agent-skills](docs/agent-skills-best-practices.md) · [AGENTS.md](docs/agents-md-best-practices.md) · [pi-extensions](docs/pi-extensions-best-practices.md) |
| Extensions (statusline, heartbeat, imagegen, image-slim, model-updater) | [extensions/heartbeat.md](extensions/heartbeat.md) · [extensions/statusline.md](extensions/statusline.md) · [extensions/imagegen.md](extensions/imagegen.md) · [extensions/image-slim.md](extensions/image-slim.md) · [extensions/model-updater.md](extensions/model-updater.md) |
| Agent-agnostic plan + roadmap | [docs/agent-agnostic.md](docs/agent-agnostic.md) |
| pi-web-access package (librarian skill) | [docs/pi-web-access.md](docs/pi-web-access.md) |
| pi architecture background | [pi-architecture.md](pi-architecture.md) |
| Release notes | [release-notes.md](release-notes.md) |
| Rodney headless Chrome setup | [guides/rodney-setup.md](guides/rodney-setup.md) |
| Impeccable setup notes | [guides/impeccable-setup.md](guides/impeccable-setup.md) |
| Google Drive MCP (official, `drive_*` tools) — config schema, re-auth by hand, troubleshooting | [guides/gdrive-mcp-setup.md](guides/gdrive-mcp-setup.md) |

### Repo layout

```
skills/      → 15 live skills (surf, rodney, fetch-url, web-search, figure, …)
deprecated/  → retired skills + tools (top level, outside the package glob — never loaded)
extensions/  → pi extensions (heartbeat, statusline, xmodel, imagegen, image-slim, model-updater)
prompts/     → prompt templates (learn)
docs/        → guides + best-practices (browser-use, install, credgoo, …)
guides/      → setup guides (rodney, impeccable)
scripts/     → the gate (check.sh), lint.sh, playground.sh, skill-filter.sh, link-agents.sh
tests/       → one suite per skill/extension — `bash scripts/check.sh --full` runs them all
```

---

## Running tests

One gate, two depths — plus every suite on its own:

```bash
bash scripts/check.sh            # the gate: lint, typecheck, shell/ruff, JSON, skill metadata, docs integrity
bash scripts/check.sh --full     # gate + every suite under tests/*/ (pre-release; live-browser suites need LIVE_OK=1)
bash tests/fetch-url/test.sh     # one suite — the focused run while developing
bash tests/docs/test.sh          # docs integrity: dead links in hubs + orphaned docs
```

Suites report `PASS / FAIL / WARN` — a `WARN` is an honest network-skip, never a hidden pass. Wire the hooks once per checkout (`git config core.hooksPath .githooks`): pre-commit runs the gate, pre-push follows the depth ladder in [AGENTS.md](AGENTS.md).

---

## Contributing

Every skill follows [`CODING_RULES.md`](CODING_RULES.md): `SKILL.md` + launcher (symlink resolution, `--update`/`--selfcheck`, auto-update) + `install.sh`/`install.bat` + `.gitignore` + `tests/<name>/test.sh`. Python skills use type hints + Google docstrings + credgoo.

**Don'ts:** `readlink -f` (breaks macOS) · `requirements.txt` · `.env` with real tokens · `amd1.mooo.com` endpoints (migrated to `*.skale.dev`).

---

<div align="center">

<sub>Built with [pi](https://pi.dev) · credentials by [credgoo](docs/credgoo.md) · skills for every agent.</sub>

</div>
