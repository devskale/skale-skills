# Skill sources and load order

pi scans these locations (order matters for name-collision precedence: earlier = wins, loser skipped with a diagnostic).

## The three skill states (verified against pi source)

A skill exists in one of three states. The distinction matters: two of them look
"off" but behave completely differently.

| State | How | loaded by pi | in system prompt (`<available_skills>`) | agent auto-loads | `/skill:name` manual |
|---|---|---|---|---|---|
| enabled | no filter, no flag | yes | yes — name + description | yes | yes |
| hidden | frontmatter `disable-model-invocation: true` | yes | **no** — filtered out (`formatSkillsForPrompt`: `visibleSkills = skills.filter(s => !s.disableModelInvocation)`) | no | **yes** |
| disabled | `!`/`-` filter in settings.json | **no — never loaded** | no | no | **no — command falls through as unknown** |

Source evidence:
- `skills.js` `formatSkillsForPrompt` — hidden skills are excluded from the prompt block
- `agent-session.js` `_expandSkillCommand` — `/skill:name` looks up loaded skills; a filtered skill is not among them
- `resource-loader.js` — only `enabled` skill paths reach `loadSkills()`

Use `disable-model-invocation: true` for skills that should enter context only on explicit
request (CLI wrappers, side-effect skills). Use the `!` filter (skillbert disable) for skills
that should not exist for pi at all.

## Source scan order

| # | Source | baseDir | Gate |
|---|---|---|---|
| 1 | `<projekt>/.pi/skills/` | `<projekt>/.pi` | project trusted |
| 2 | `<projekt>/.agents/skills/` (cwd up to repo root) | `<projekt>/.agents` | project trusted |
| 3 | `~/.pi/agent/skills/` | `~/.pi/agent` | always |
| 4 | `~/.agents/skills/` | `~/.agents` | always |
| 5 | package skills (e.g. skale-skills) | package dir | package `skills[]` filter |

## Which settings file controls what

- **Global loose skills** (#3, #4): `skills[]` in `~/.pi/agent/settings.json` — one array covers both dirs.
- **Project skills** (#1, #2): `skills[]` in `<projekt>/.pi/settings.json`.
- **Package skills** (#5): the `skills` key inside the package object in `packages[]` — managed by `scripts/skill-filter.sh` (skale-skills repo).

## Project trust

`.pi/` resources (settings, skills, extensions) and project `.agents/skills/` load only after pi's trust prompt is accepted for that directory. Trust is stored in `~/.pi/agent/trust.json`. First start in an untrusted project prompts.

## Discovery details

- Directories containing `SKILL.md` are discovered **recursively** under each skills dir.
- Name collisions: first source in load order wins; the loser is skipped with a warning.
- `disable-model-invocation: true` in frontmatter hides a skill from the system prompt (still loadable via `/skill:name`).

## Other agents: where they read, and `sync`

Every other harness has its **own** scan list — none of them reads pi's `~/.pi/agent/skills`,
settings paths or packages. What each reads, verified against its own documentation or code:

| Agent | Personal skills dir (share target) | Also scans by itself | Verified |
|---|---|---|---|
| `claude-code` | `~/.claude/skills` | project `.claude/skills` up to the repo root, `--add-dir`, plugins — **not** `~/.agents/skills`; folder symlinks load | code.claude.com/docs/en/skills, 2026-12-29 |
| `pi-roam` | `~/.config/pi/skills` | `~/.agents/skills`; project `.pi/skills` and `.agents/skills` up to the git root — "Not read: pi's `~/.pi/agent/skills` …, settings' paths, packages" | `apps/roam/plugins/prompt/skills-found.ts`, 2026-12-28 |
| `agy` (Antigravity CLI) | `~/.gemini/config/skills` | `<workspace>/.agents/skills`; migrates from `.claude/skills`, `.gemini/skills`, `.cursor/skills`, `.agents/skills` | the binary's own text, 1.6.4, 2026-12-29 |
| `z-code` (ZCode app) | `~/.zcode/skills` | `~/.agents/skills` — read after it, a name in `~/.zcode/skills` wins (`collectUserSkillCandidates`); `<workspace>/.zcode/skills`, `<workspace>/.agents/skills`; does not know `disable-model-invocation` | its own code, 4.2.3, 2026-12-29 |
| `codex`, `cursor`, `copilot` | `~/.<agent>/skills` | not verified | vercel-labs/skills naming |

`gemini-cli` was in the registry until 0.5.6 and left it: not in use here — `agy` is the
Gemini-family harness. A test keeps it out.

`sync [--agent a] [--dry-run]` gives every registered agent (or one) a share for each
**user-scope** skill pi loads — ON and MANUAL alike; Roam and Claude honour
`disable-model-invocation: true` the way pi does, z-code does not know the flag (agy: not
verified), so MANUAL skills are offered there like any other — from a source it does not scan
itself, and
removes the shares of skills pi no longer loads. A real folder or a foreign link under a wanted
name is left alone and said (`!`); a broken link under a wanted name is relinked. Re-run it after
`enable`/`disable`; it is idempotent. `agents` shows, per agent, how much of pi's skills it
reaches and what `sync` would do. Project skills are never synced: every harness reads its own
project folders.

**Roam 1.10.0 and 1.11.0:** many *file-level* `SKILL.md` links made the server restart all its
file watchers in a loop and freeze the app (earendil-works/pi#13542; fixed on `main` by sorting
the followed links). Keep shares the way skillbert makes them — a directory link at the top of
the agent's dir, never single files — and an old build stays calm.

## Current must-have set (house policy)

```
skillbert     — the manager (this skill)
web-search    — package skill, managed via skill-filter.sh
fetch-url     — package skill, managed via skill-filter.sh
```

Everything else: opt-in per project via `skillbert enable <name> --project`.

## Third-party skills (upstream)

`skillbert install <owner/repo> [--skill <s>]` = `npx -y skills@latest add <owner/repo> -g -y`
→ the skill lands as a real directory in `~/.agents/skills/<name>`: source
`user:.agents`, state via the global `skills[]` filter like any local skill. The upstream goes to
`~/.skillbert/state.json` (`upstreams`), so `sources` reports `upstream` and `update <name>` runs
`npx skills update <name>`. Trying ≠ adopting: `install` is the explicit user decision after a
testbed verdict ([development.md](../../../docs/development.md)).

**What `npx skills add` really does** (vercel-labs/skills, read from source 2026-12-15 — not from
its README, which is silent on both):

- It **wipes and recreates** an existing `~/.agents/skills/<name>` (`cleanAndCreateDirectory`):
  no backup, no prompt. So `install` lists the repo first (`-l`) and refuses a name that is
  already there from anywhere else; a skill that this very upstream installed is never handed to
  npx again. An unreadable listing is a refusal too, and a digest check after the write reports
  anything the listing missed.
- Its security audit is **advisory**: it runs for public GitHub repos and prints
  `Security Risk Assessments`, but `-y` skips the only gate (`confirmProceed` returns at once) —
  a flagged skill installs with a warning. `install` says so after every run.

**Pi packages of other repos are invisible to skillbert.** `scan_packages` only evaluates
`packages[]` entries that are dicts with a `skills` filter, and only finds skills under
`<package>/skills/`. `pi install git:owner/repo` writes a plain string entry — pi loads the
package's skills, `skillbert list` does not show them. Install such skills individually with
`skillbert install owner/repo` (verified 2026-12-14 with `devskale/apisniffer`).
