# CODING_RULES

Single source of truth for repo conventions and coding rules (replaces the former
CONVENTION.md). This repo is the **source of truth** for all local skills,
extensions, and prompts — they become active via the **pi package**
(`pi install git:github.com/devskale/skale-skills`, see
[docs/installation.md](docs/installation.md)); for live-dev overrides use the
session-only flags in [docs/development.md](docs/development.md).

Every rule here is **objectively checkable** — some already enforced via
`test.sh`/grep/lint, the rest as review checkpoints.

## Directory Structure

```
skale-skills/
├── skills/          # Skill source files (SKILL.md in subdirs)
├── extensions/      # Extension source files (.ts or subdirs with index.ts)
├── prompts/         # Prompt template source files (.md)
├── notable/         # Reference cards for notable packages
├── tests/           # Per-skill test suites (tests/<skill-name>/test.sh)
├── index-skills.py  # Reindex tool
└── SKILL-INDEX.md   # Auto-generated index
```

## Adding Resources

### Skills

1. Create `skills/<name>/SKILL.md` with frontmatter (`name`, `description`)
2. Run `uv run index-skills.py` to update the index
3. Ship: commit + push + `pi update` — the package activates it
4. Live-dev before shipping: `pi --skill skills/<name>/SKILL.md` (session-only, zero cleanup)

### Extensions

1. Create `extensions/<name>.ts` (single file) or `extensions/<name>/index.ts`
2. Run `uv run index-skills.py` to update the index
3. Ship: commit + push + `pi update`
4. Live-dev before shipping: `pi -ne -e ./extensions/<name>.ts`
   (`-ne` first — extension tool-name collisions are a hard load error, see [docs/development.md](docs/development.md))

**Shared helper modules** (imported by multiple extensions, no default factory)
go in `extensions/lib/*.ts` — a subdir pi does **not** auto-discover as extensions
(no `index.ts`/`package.json`), so they don't need `!` exclusions in the
`./extensions/*.ts` glob. Extensions import them via `./lib/<name>`.

### Prompts

1. Create `prompts/<name>.md` with optional frontmatter (`description`)
2. Run `uv run index-skills.py` to update the index
3. Ship: commit + push + `pi update`

## Notable Packages

External pi packages referenced here. **Not active in this dev repo** — documented
for reference and index discovery.

### Adding

Create `notable/<package-name>.md`:

```markdown
# pi-web-access

- **Install:** `pi install npm:pi-web-access`
- **Repo:** https://github.com/nicobailon/pi-web-access
- **Provides:** librarian (skill)
- **Config:** optional API keys in `~/.pi/web-search.json`
- **Scope:** project (`.pi/settings.json`)
```

Required fields: **Install**, **Provides**, **Scope**
(`project` = `.pi/settings.json`, `global` = `~/.pi/agent/settings.json`).
Optional: **Repo**, **Config**, **Notes**.

### Removing

1. Remove the package from `.pi/settings.json` or `~/.pi/agent/settings.json`
2. Run `pi uninstall <package>` if it was installed
3. Delete `notable/<package-name>.md`
4. Run `uv run index-skills.py`

## Index & Activation

`SKILL-INDEX.md` is auto-generated (`uv run index-skills.py` — always run it after
adding/removing/renaming a resource). **Machine-local and gitignored** — it reflects
the `~/.pi` state of whichever machine generates it, so committing it would ship a
perpetually stale snapshot. Status badges:

- 🟢 **global** — symlinked to `~/.pi/agent/` (active everywhere)
- 🔵 **package** — provided by a global npm package (active everywhere)
- 📝 **notable** — project-local package (reference only, not active here)
- ⚪ **available** — in this repo but not active anywhere

| Method | Scope | Where documented |
|--------|-------|------------------|
| **pi package** (this repo) | global, filtered via `pi config` | [docs/installation.md](docs/installation.md) |
| Project-local `.pi/skills/` | project only, no config | pi docs |
| Settings entries (`"skills": [...]`) | global or project | [docs/installation.md](docs/installation.md) |
| Session-only flags (`pi --skill`, `pi -ne -e`) | one run, zero cleanup | [docs/development.md](docs/development.md) |
| Loose symlink into `~/.pi/agent/` | legacy — conflicts with the package | [docs/installation.md](docs/installation.md) |

## Repo Rules

- This repo is for **development only** — no project-local `.pi/skills/`, `.pi/extensions/`, `.pi/prompts/`
- Activation happens via the **pi package** (`pi install` + `pi config`), not loose symlinks
- Always run `uv run index-skills.py` after adding, removing, or renaming a resource
- Notable packages are documented, not activated

---

## Skill Best Practices

### File Structure

#### SKILL.md `description` — the always-loaded context budget

The frontmatter `description` sits in every session's context for every skill, every turn.
It is a **routing pointer, not documentation**. Enforced by `tests/skill-metadata/test.sh`
(hard cap 600 chars; target median ≈ 200).

A description is exactly two things:

1. **What it does** — one sentence.
2. **Use when** — the routing signal: when should the agent reach for this skill.

Banned from descriptions (they live in the body, loaded on demand):

- **Mechanics** — backends, auth methods, flags, install steps, config keys
- **Feature enumerations** — one branch written twelve ways ("tweets/threads/replies,
  mentions, timelines, home feed, bookmarks, likes, news/trending, lists") collapses to
  "tweets, threads, timelines, bookmarks, search"
- **Trigger synonyms** — "read a tweet, tweet thread, X, Twitter" is one trigger, not four
- **Load-bearing exceptions that stay**: the `Bash skill — run \`cmd\` in your shell (not an
  MCP tool)` flag (routing-critical) and user-invoked skills may skip the Use-when clause
  entirely (`disable-model-invocation: true` needs no routing signal — Matt Pocock's
  `implement` is 56 chars).

Benchmark (2026-10-01, medians): mattpocock/skills 136 · anthropics/skills 289 ·
emilkowalski/skills 425. Ours went 535 → 191 in this pass; the test keeps it there.

Every skill must have:

```
skill-name/
├── SKILL.md           # Required: frontmatter + instructions
├── pyproject.toml     # Required for Python: dependencies, version
├── install.sh         # Required: creates ~/.local/bin/<command> symlink
├── <command>          # Required: bash launcher with symlink resolution
├── scripts/           # Optional: main Python/Node code
├── references/        # Optional: detailed docs loaded on demand
├── .env.example       # Required if skill uses credentials
├── .gitignore         # Required: .venv/, .env, uv.lock, *.egg-info/, .last-update
└── settings.json      # Optional: tool config, site hints, fallback order
```

Files that must **not** exist:
- `requirements.txt` — use `pyproject.toml` instead
- `.env` with real tokens — use credgoo or `.env.example` only
- `*.egg-info/` — must be gitignored

### SKILL.md

**Frontmatter** — required fields:

```yaml
---
name: skill-name          # Must match directory name
description: What it does and when to use it. Include trigger words and file extensions.
metadata:
  author: org-name
  version: "2.6.0"        # Must match pyproject.toml
---
```

**Body** — keep it under 100 lines (**enforced**: add a line-count check to the
skill's `test.sh`). Use `fetch-url "url"` not `cd ~/.pi/.../ && uv run scripts/...`.

**Keeping it short** — full curated list:
[docs/agent-skills-best-practices.md](docs/agent-skills-best-practices.md) §5 "Size budget":

- SKILL.md is the **routing layer**, not the knowledge base — what/when, one start
  command, the 2–3 most load-bearing gotchas, links to `references/`.
- **Assume the model is smart** — write only what it can't know; every paragraph must
  justify its token cost.
- **Gotchas > 5** → `references/gotchas.md` (top 2–3 stay inline); details move to
  `references/`, examples to `assets/` — move, don't delete.
- Bullets over prose; one worked example, not three.

**Anti-patterns:**
- Long `cd ~/.pi/agent/skills/<name> && uv run scripts/<file>` — use the installed command
- Verbose explanations of basic concepts
- Unlinked reference files — SKILL.md must mention every file in `references/`

### Launcher (`<command>` file)

The bash launcher must:

1. **Resolve symlinks** — not hardcoded paths
2. **Support `--update`** and **`--selfcheck`** flags
3. **Auto-update** in background after 7 days
4. **Write `.last-update`** timestamp

Template (using shared [scripts/lib/launcher.sh](scripts/lib/launcher.sh)):

```bash
#!/usr/bin/env bash
SELF="${BASH_SOURCE[0]}"
while [ -L "$SELF" ]; do
    DIR="$(cd "$(dirname "$SELF")" && pwd)"
    SELF="$(readlink "$SELF")"
    [[ "$SELF" != /* ]] && SELF="$DIR/$SELF"
done
SKILL_DIR="$(cd "$(dirname "$SELF")" && pwd)"

# shellcheck source=../../scripts/lib/launcher.sh
source "$SKILL_DIR/../../scripts/lib/launcher.sh"
skale_launcher_init "<skill-name>" --uv --version-source pyproject
skale_launcher_handle_meta "$@"    # --update/--self-update, --selfcheck (optional skill_selfcheck / skill_selfcheck_extra hooks)
skale_launcher_autoupdate "$@"     # 7d cycle, loud stderr on failure, 1h .last-update-fail backoff, SKALE_NO_AUTO_UPDATE=1 opt-out

cd "$SKILL_DIR" && exec uv run scripts/main.py "$@"
```

All plumbing (`GIT_ROOT`, `UV_PROJECT_ENVIRONMENT` in `~/.cache/skale-skills/<name>`, `--update`, `--selfcheck`,
7-day background auto-update with 1h `.last-update-fail` backoff, and automatic `uv lock --upgrade-package` for
any `git =` dependency in `pyproject.toml`) lives in ONE place: `scripts/lib/launcher.sh`.
Enforcement: `bash tests/loud-failures/test.sh` + `bash tests/stale-deps/test.sh`.

**Update & Locks:** `uv.lock` ist gitignored — ein Cache, kein Pin. Ein bare
`uv sync` bleibt deshalb unbegrenzt auf dem ersten Stand, auch im wöchentlichen
Auto-Update. Hat ein Skill eine Abhängigkeit aus dem eigenen Git
(`credgoo = { git = … }`), hebt der Launcher sie im `--update`- UND im
Auto-Update-Pfad gezielt an:

```bash
uv lock --upgrade-package credgoo && uv sync      # nie `uv sync` allein
```

Fremd-Abhängigkeiten bleiben gepinnt (keine Drift ohne Code-Änderung —
Entscheid 2026-11-16). Retro 2026-11-26: fetch-url und web-search trugen
credgoo 0.1.14, das das Backend cfworker nicht kannte und leer lieferte —
still, mit exit 0. Enforcement: `bash tests/stale-deps/test.sh`

**Never use:** `readlink -f` (breaks on macOS), hardcoded absolute paths, `cd "/hardcoded/path"`.

`--update` and auto-update must **never** operate in the caller's cwd — the git
root is walked up from `SKILL_DIR` (`GIT_ROOT`), not from `pwd`.

### install.sh

```bash
#!/usr/bin/env bash
set -e
SKILL_DIR="$(cd "$(dirname "$0")" && pwd)"
cd "$SKILL_DIR"

# 1. Ensure uv
# 2. uv sync
# 3. ln -sf "$SKILL_DIR/<launcher>" "$HOME/.local/bin/<command>"
# 4. date +%s > "$SKILL_DIR/.last-update"
```

**Never use:** `cat > wrapper << EOF` with hardcoded paths — use symlinks instead.

---

## Coding Rules (always-on)

Grounded in [Learnings from the Codex repo](docs/codex-learnings.md) — as
implementation gets cheaper, tests, boundaries, and lint matter *more*, not less.

### Decision Hierarchy: Structure > Model > Heuristic (User-Regel 2026-12-02)

When code must decide something, pick the mechanism by the nature of the
decision — never let path-guessing or string-matching stand in for either:

1. **Structure** — if the decision follows from constructed data (paths,
   config, ownership), decide it **at the source of truth** and carry the
   result as part of the data structure. Example: `scan_skill_sources()`
   returns `(label, baseDir, settingsPath)` as one unit — no downstream
   consumer re-derives which settings file belongs to a source. Incident:
   the `settings_path` heuristic in skillbert v3.0 resolved `user:.agents`
   to a nonexistent file and silently reported every skill as ON.
2. **Model** — if the decision is semantic/fuzzy (relevance, similarity,
   "do these belong together?"), use a decision model via codemode
   (`models.classify()` / decision-classifier extension) with explicit
   inputs and a boolean outcome. Never a heuristic proxy for a judgment call.
3. **Heuristic** — last resort only, and only for genuinely unstructured
   best-effort hints. A heuristic that silently changes behavior (not just
   annotates output) is a bug, not a heuristic.

Rule of thumb: if you can write a test that pins the decision, it belongs
in tier 1 or 2. If the test would need a fixture per environment, the
heuristic is hiding a missing structure.

### Latenz & Fail-Verhalten (User-Regel 2026-10-24: „wenn failen, dann schnell und ehrlich")

- Interactive Skills machen **nur rasche Fetches/Calls**. Ein Fallback mit
  35–150 s Laufzeit (Wayback/archive.org, Vorfall 2026-10-24) gehört NICHT
  in die automatische Kette — Best case zu lang, Worst case ein Marathon.
- Block/Fehler = **sichtbar in Sekunden**, nicht nach Minuten: ehrlich failen
  (klare Fehlermeldung mit Ursache), niemals langsam ins Timeout kriechen.
- Langsame Pfade nur als **bewusstes Opt-in** (expliziter Flag/Tool, der die
  Wartezeit ankündigt) — oder gar nicht. Messbar am Smoke: blockierte Seite
  muss in < 10 s durchfallen (fetch-url-Referenz: 6 s).

### Invocation & cwd

- Skills are invoked **bare**: `web-search "query"`, `fetch-url "url"` — from
  **any** cwd. No leading `cd <dir> &&`, no `export PATH=`, no fully-qualified
  launcher path.
- Launcher and scripts must be **cwd-independent**:
  - Launcher resolves `SKILL_DIR` via `BASH_SOURCE[0]` + symlink loop — never cwd.
  - Scripts resolve config/data files via `Path(__file__).parent` (→ absolute
    `SKILL_DIR`-relative paths) — never `os.getcwd()`, never bare relative paths.
  - No artifacts (temp files, downloads, output) in the caller's cwd.
- `cd "$SKILL_DIR" && exec uv run …` is acceptable **only** when the script
  doesn't read/write relative to the caller's cwd. It runs the script with
  `SKILL_DIR` as its cwd (the caller's *shell* cwd is unaffected — child process),
  so relative writes land in the skill dir, not the caller's. When output belongs
  to the caller's cwd, use:
  ```bash
  uv run --project "$SKILL_DIR" "$SKILL_DIR/scripts/main.py" "$@"
  ```

**Review stop** — fix, don't document, if any of these appear as the "usual"
invocation in a skill, guide, or agent prompt:
- `cd <anywhere> && <skill-command>`
- `export PATH="$HOME/.local/bin:$PATH"` as a prerequisite
- Full launcher path (`~/.pi/agent/skills/.../search`) as the standard call
- `cd "$SKILL_DIR" && uv run` in a launcher whose script writes to the caller's cwd

### Test Integrity

(Codex: "Never add or modify any code related to `CODEX_SANDBOX_*`")

- Code that tests observe — launcher flags (`--update`, `--selfcheck`), sentinel
  files (`.last-update`), env-var fallback order, output format — is **frozen**.
  A test that looks like it's in the way is the finding: report it, never "fix"
  it away.
- Test behavior that can regress; prune fake rigor — tests of statically defined
  values, negative tests of removed logic.
- Behavior changes (flag parsing, backend fallback, output format) MUST add an
  **integration test** — a real invocation of the command.
- Assert output goes under `$(mktemp -d)`, never a fixed `/tmp` path — two
  concurrent suites (two agent sessions) clobber each other otherwise. Gated in
  `scripts/check.sh`.
- A bare `ok` sits in a `then`/`else` branch — an unconditioned `ok` counts a
  pass nothing asserted. Gated in `scripts/check.sh`.
- Multi-command launchers carry an **explicit command list** in their suite:
  every command must be in `--help` AND exercised in the suite file (see
  `tests/issues`, `tests/improve-ux`, `tests/visualize`). Explicit lists misparse
  nothing — a central launcher-parsing mirror was tried 2026-10-15 and trimmed
  to this for exactly that reason.

### Exit-code propagation

`[ $? -ne 0 ] && exit 1` returns **1 on success** — the test's own failure
status leaks when the condition is false. visualize's `validate` shipped that
for a year, masked by a trailing command that reset the status (found
2026-10-15 while decoupling jscheck). Propagate through `if` / `|| exit`;
`… && exit … || …` with a same-line fallback is fine. Gated: `scripts/check.sh`
greps every tracked bash file for the pattern.

### Unambiguous Call Sites

(Codex enforces with a custom lint — 38 rules)

- Keyword arguments over positional `True`/`None`/magic numbers:
  `fetch(url, timeout_ms=1000)`, not `fetch(url, True, None, 1000)`.
- When an external API can't take keywords, comment each argument with its exact
  parameter name: `foo(/*enabled*/ False, 1000 /*timeout_ms*/)`.

### Migrations Leave Tombstones

(Codex's TUI migration)

Stage big behavior changes: new path alongside the old → flip the default →
delete the old path → leave a **tombstone** so it can't creep back: a grep
assertion in `test.sh` that fails if the old pattern returns (e.g. a retired
backend must not be re-imported). One-time cleanup erodes on a repo many agents
touch; CI doesn't forget.

### Credentials

- **Always use credgoo.** Never hardcode tokens, never commit `.env` with real
  secrets. Full guide: [docs/credgoo.md](docs/credgoo.md); resolution order in
  [AGENTS.md → Credentials](AGENTS.md#credentials--credgoo-first-class-citizen).
- Resolution order: env var → `credgoo` → `.env` (last resort, gitignored).
- Check related keys as fallback (e.g. `WEB_SEARCH_BEARER` if `FETCH_URL_BEARER` not set).
- `.env.example` is required when a skill uses credentials.

### Versions

Three places must agree:
- `SKILL.md` → `metadata.version: "2.6.0"`
- `pyproject.toml` → `version = "2.6.0"`
- Test: version alignment check — gated **centrally** in
  `tests/skill-metadata/test.sh` for every skill with a pyproject (found in the
  wild 2026-10-15: youtube 2.2.0 vs 2.1.0).

Default bump is **patch (+0.0.1)** — for every change, regardless of size. Minor
(+0.1.0) or major only when the user asks explicitly. Same policy for the repo
`package.json`. Bump commits are separate `chore:` commits — stage `package.json`
alone, never together with the change.

### Venv & Dependencies

**Keep the venv OUT of the repo** — pi runs `git clean -fdx` inside a package
after every update, which deletes any `.venv/`/`node_modules/`/`package-lock.json`
in the package path. Set in **BOTH launcher and install.sh**:

```bash
export UV_PROJECT_ENVIRONMENT="${UV_PROJECT_ENVIRONMENT:-$HOME/.cache/<pkg>/<skill>}"
```

Never commit `.venv/`, `node_modules/`, or `package-lock.json`. See
[docs/agent-skills-best-practices.md](docs/agent-skills-best-practices.md) →
Python dependencies & pi package updates.

### macOS Compatibility

- Never use `readlink -f` — GNU-only, doesn't exist on macOS
- Use `BASH_SOURCE` for script path resolution, not `$0`
- Validate syntax with `bash -n` before running
- Avoid nested `$(cd "$(dirname ...)" && pwd)` inside `$(...)` — can break in bash 3.2
- **Mode-Variablen am Anfang des Command-Zweigs initialisieren** (`fresh=`, `rp=`,
  `force_update=` …), nicht lazy im ersten Pfad, der sie braucht — unter `set -u`
  ist ein lazy initialisierter Zweig ein `unbound variable`-Fehler im anderen
  (zwei Live-Funde im visualize-Launcher 2026-10, beide von `bash -n` + Tests
  gefangen, beide vermeidbar durch Initialisierung am Zweig-Anfang)

### Python Style

- **Type hints mandatory** for all function args and return values
- **Google-style docstrings**
- **Graceful fallback** for optional imports: `try: import requests; except ImportError: requests = None`
- **Sanitize auth tokens** from error messages: `str(e).split("Authorization")[0]`
- **Separate connect/read timeouts**: `timeout=(5, 15)` not `timeout=30`
- **Error context**: capture `last_error` in loops instead of silently `continue`

---

## Testing

Every skill must have `tests/<skill-name>/test.sh`. Test categories:

| Category | What to check |
|----------|---------------|
| Command available | `command -v <name>` |
| Launcher flags | `--update`, `--selfcheck`, stamp file |
| cwd independence | run from a foreign dir; no artifacts left behind (**automated**: web-search/fetch-url `test.sh`) |
| Help output | Key flags present |
| Live smoke test | Real fetch/search against public APIs (resilient to network issues) |
| Code quality | Type hints, docstrings, no macOS-incompatible patterns |
| File structure | Required files exist, dead files don't |
| `.gitignore` | Covers `.venv/`, `.env`, `uv.lock`, `*.egg-info/`, `.last-update` |
| Version alignment | every version carrier (`pyproject.toml`, `package.json`) == `SKILL.md` — gate: `tests/skill-metadata` |

Live network tests must be **resilient** — warn, don't fail on flakiness. A network skip
is a `WARN`, never a hidden `PASS`:

```bash
RESULT=$(command "test" --flag 2>&1) || true   # capture only; the branches below decide
if echo "$RESULT" | grep -q "expected"; then
    PASS=$((PASS + 1))
else
    echo "  WARN: no result (network?)" >&2
    WARN=$((WARN + 1))
fi
```

**Never assert on third-party page content.** Live sites change their markup
without notice — example.com dropped `<h1>Example Domain</h1>` in Oct 2026 and
broke two suites (surf, rodney) in one session. For content asserts, generate a
local fixture and serve it via `file://`:

```bash
FIXTURE="$TMPDIR/mytest.html"
printf '<!doctype html><title>T</title><h1>H</h1>' > "$FIXTURE"
# open "file://$FIXTURE", assert against it, then CLEAN UP the opened tab
```

Deterministic, offline, drift-proof. Live network tests stay allowed for
"does it respond at all" checks — just never `assert` on the served content.
Also: any test that opens browser tabs must close them before exiting and
assert the cleanup (surf's "test tabs cleaned up" check is the pattern).

## Linting & Typechecking (extensions)

Run the repo's quick check on `extensions/*.ts` before shipping changes:

```bash
bash scripts/lint.sh            # typecheck + Biome lint
bash scripts/lint.sh --fix      # + Biome safe auto-fixes
bash scripts/lint.sh --type     # typecheck only
bash scripts/lint.sh --lint     # Biome lint only
# or: npm run lint / lint:fix / typecheck
```

- **Two gates:** `tsc --noEmit` (strict) + Biome lint (`biome check`, scoped to `extensions/`).
- **Self-healing toolchain:** deps install into `~/.cache/skale-skills/lint/`
  (NOT the repo) — same `git clean -fdx` protection as `UV_PROJECT_ENVIRONMENT`.
- **Type symlinks:** `scripts/lint.sh` recreates `node_modules/@earendil-works/*` and
  `node_modules/@types/node` from the installed pi package when missing or dangling,
  and fails loudly when that package ships no `@types/node` (TS2688 otherwise). It finds
  the package through the `pi` binary on `PATH` (symlink chain → package root);
  `PI_PACKAGE` overrides, Homebrew and `npm root -g` are fallbacks.
- **Biome config** is a correctness gate (unused imports/params/vars = errors),
  not a reformatter.
- **Exit code** non-zero on any error — the pre-push hook runs it (wired with
  `git config core.hooksPath .githooks`).

## Content Validation Lessons (fetch-url)

- **Scan only the first ~1500 chars** — real error pages are short
- **Strong patterns** (1 hit = reject): "checking your browser", "ray id:", "please enable javascript"
- **Weak patterns** (need 2+ hits): "cloudflare", "forbidden", "captcha", "access denied"
- **Long content is always valid** — no error page is >3000 chars
- A single word in a headline must NOT reject the whole page

**Site-specific tool hints** go in `settings.json`, not hardcoded in Python:

```json
{
  "site_tool_hints": {
    "reddit.com": ["w3m", "lynx", "jina"],
    "news.ycombinator.com": ["w3m", "lynx", "jina"],
    "github.com": ["w3m", "jina", "markdown"]
  }
}
```

Priority: **free local tools first** (w3m, lynx), then free APIs (jina, markdown).

**w3m config:** always set `accept_encoding identity` — prevents gunzip errors
on GitHub and other sites.

## Rules Ladder

Where a guideline goes (from [docs/codex-learnings.md](docs/codex-learnings.md)):

1. A correction shows up **repeatedly in review** → write it here so the next
   human or agent sees it **before** making the same mistake.
2. Once the rule is stable and objectively checkable → **automate it**
   (assertion in `test.sh`, grep check, lint) and prune the prose.
   Expensive-and-checkable rules earn automation; judgment calls stay prose.

## Replacing a Canonical Doc

Lesson from CONVENTION.md → CODING_RULES.md (first draft shipped with gaps a
user review caught). Before a new doc replaces a canonical one:

1. **Coverage-diff** — every heading/rule of the old file must survive somewhere
   (grep the old file's rule keywords against the new one; missing = gap).
2. **Update inbound refs** — `rg '<OldName>'` repo-wide; historical logs
   (release-notes, worklogs) stay untouched.
3. **One language** — match the repo standard (english here).
4. **`git rm`** the old file so git records a rename (history/blame stays).
5. **Separate `chore:` bump commit** for `package.json` — never mixed with the
   doc change.
