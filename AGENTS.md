# Skale Skills — Agent Instructions

Pi package (`package.json` → `pi` manifest: `./skills`, `./extensions/*.ts`, `./prompts`).
pi reads skills from the **package copy** at `~/.pi/agent/git/github.com/devskale/skale-skills/`
(full clone made by `pi install`), never from this checkout — `pi install` updates it on demand.
External skills: install from upstream, never maintain locally ([RECOMMENDED-SKILLS.md](RECOMMENDED-SKILLS.md)).

## Commands

```bash
bash scripts/check.sh              # the gate: lint + typecheck + docs integrity (every commit)
bash scripts/check.sh --full       # gate + every suite below (pre-release)
bash scripts/lint.sh                # after touching extensions/*.ts (tsc --noEmit + Biome)
bash scripts/extension-drift.sh    # is the running agent's package clone in sync?
bash scripts/skill-filter.sh       # seed/inspect pi settings skill filter
bash tests/<skill>/test.sh         # one suite (focused run during dev)
```

Pre-push depth ladder: `git push` = lint + typecheck (~2s) · `CHECK=1 git push` = + fast gate ·
`RELEASE=1 git push` = full regression (live-browser suites rodney/surf skip honestly unless `LIVE_OK=1`) ·
`PUSH_SKIP_TESTS=1 git push` = escape hatch. Gate wiring: `git config core.hooksPath .githooks` (once).

Suites (PASS/FAIL/WARN — WARN = network-skip, never a hidden pass): statusline, fetch-url, web-search,
youtube, video-transcript-downloader, rodney, surf, chrome-autoallow, pdf2mark, improve-ux, visualize, d2, figure, peep,
issues, imagegen, heartbeat, loud-failures, skill-filter, skill-metadata, link-agents, docs, gdocs,
image-slim, image-normalize, xmodel, skillbert, ladybird, stale-deps, model-updater, tts-prep.
(This list is checked against `tests/*/` by the docs gate — a suite without a listing fails it.)

**Test cadence:** focused tests during dev (only what you changed), full regression only pre-release.

## Skills

| Skill | Command | What |
|-------|---------|------|
| fetch-url | `fetch-url "url"` | Web content extraction with smart fallback |
| web-search | `web-search "query"` | Search via SearXNG + Duck API |
| youtube | `youtube "query"` | YouTube search, anonymous via Invidious first, yt-dlp as fallback |
| vtd | `vtd transcript --url '...'` | Video/audio/transcript downloader (yt-dlp) |
| rodney | `rodney start/open/stop` | Headless Chrome. **Binary: Go fork at `~/code/clones/rodney` (branch `skale`) — build/test/release only on request** |
| surf | `surf open/click/read` | Drive your real Chrome (macOS AppleScript) |
| chrome-autoallow | `chrome-autoallow run --autoConnect …` | MCP entrypoint that auto-clicks Chrome's "Allow remote debugging?" dialog (macOS) |
| visualize | `visualize build/look/share` | One self-contained HTML + share URL; ready-made views in `views/` |
| model-sync | `/model-sync plan\|apply` (pi extension) | pi-native model catalog, modelupdater parity — opt-in via `~/.pi/agent/model-updater.json`; plan + log: [extensions/model-updater.md](extensions/model-updater.md) |
| d2 | `d2 validate/render` | Diagrams as code — knowledge skill |
| figure | `figure [share] <spec.fig.mjs> [--steps]` | Hand-drawn architecture figures |
| peep | `peep <command>` | Read X/Twitter via peep CLI |
| issues | `issues board/new/todo/…` | Cross-machine issue kanban (`.work/<project>/issues/`) |
| pdf2mark | `pdf2mark <file.pdf>` | PDF → Markdown (pdfplumber, llamaparse fallback) |
| improve-ux | `improve-ux discover/add/rate/ledger` | UI/UX improvement, curated reference sites |
| skillbert | `skillbert list/enable/disable <name>` | pi skill enablement across global/project/package scopes — groups, `why`, `doctor`; `install <owner/repo>` adopts third-party skills (only on explicit user request) |

Full install + activation + skill states: [docs/installation.md](docs/installation.md) ·
dev loop (edit-here ≠ runs-there): [docs/development.md](docs/development.md) ·
credentials (credgoo, never `.env` with real tokens): [docs/credgoo.md](docs/credgoo.md) ·
deprecation: [docs/deprecation.md](docs/deprecation.md) + [LAYOUT.md](LAYOUT.md) ·
ideas hub: [docs/ideas.md](docs/ideas.md) · all docs: [README.md → Docs](README.md).

## Hard rules

- **Externe Skills nur TESTEN/ENTWICKELN — Übernahme (installation) NUR auf ausdrücklichen Nutzer-Wunsch** (user, 2026-10-17). Playgrounding: `.clones/` → `.pi/skills/` → Play → Verdict → Clean ([docs/development.md](docs/development.md)). A good play-session ends in the verdict, never in an installation.
- **Failures loud, never silenced** — no `2>/dev/null`, `&>/dev/null`, `\|\| true` on critical ops (git pull, uv sync, credential calls). Failed auto-updates warn on stderr and skip `.last-update` so the next run retries. Benign swallows carry `# loud-ok` + reason. Enforced: `tests/loud-failures/test.sh`.
- **Never modify code that tests observe** (launcher flags `--update`/`--selfcheck`, `.last-update`, env-var fallback order) to make a failing test pass. The test is the finding: report it.
- **Chrome 136+ (March 2025): never** suggest `chrome --remote-debugging-port=9222` against the default profile — silently ignored there, `--user-data-dir` = blank profile, App-Bound Encryption breaks copied profiles. What works: [docs/browser-use/browser-tools-comparison.md](docs/browser-use/browser-tools-comparison.md).
- **Skill behavior change (flags, fallback, output format) → integration test** (real invocation of the command).
- **Never use:** `readlink -f` (breaks macOS) · `.env` with real tokens · `requirements.txt`.
- **Python:** type hints mandatory, Google-style docstrings, credentials via credgoo.
- **SKILL.md:** under 100 lines, short commands, link all `references/` files. Description ≤ 600 chars, What + Use-when.
- **Commit message quoting:** `git commit -F <datei>` (Heredoc `-m` mangles quotes/parens).
- **Watchlist:** [`watchlist.jsonl`](watchlist.jsonl) (repo root, JSONL). Fields: `status` (`watch\|review\|adopted\|rejected`), `type`, `name`, `source`, `why`, `added`; optional `verdict`, `install`. Parse-checked by the gate.

## Coding guidelines

[CODING_RULES.md](CODING_RULES.md) — read it when writing or reviewing skill code. Grounding:
[docs/codex-learnings.md](docs/codex-learnings.md) (as implementation gets cheaper, tests/boundaries/lint matter more).
Authoring best practices: [agent-skills](docs/agent-skills-best-practices.md) · [AGENTS.md](docs/agents-md-best-practices.md) · [pi-extensions](docs/pi-extensions-best-practices.md).

## Learning pipeline

Every session that surfaces a reusable lesson leaves a trace: **capture** (bug, convention, trap) →
**bake into docs** (short load-bearing rule over long explanation) → **automate** (once stable and
objectively checkable: `test.sh` / `scripts/lint.sh`) → **prune** (the test is the enforcement, the doc
becomes the pointer). Every real-world hit is an asset — rule, doc, or test, not a vanished conversation.
