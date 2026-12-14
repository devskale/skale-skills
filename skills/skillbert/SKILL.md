---
name: skillbert
description: "Manage pi skill enablement — list, enable, disable skills across global, project, and package scopes. Use when the user wants to see which skills are active, turn skills on/off, add project-only skills, or slim down the default skill load."
license: MIT
compatibility: "Python 3.11+ (uv), pi settings.json"
metadata:
  version: "0.5.2"
---

# Skillbert

```bash
SKILL_DIR="$(dirname "$(dirname "$(readlink -f "$0" 2>/dev/null || echo "$0")")")"
```

Run scripts relative to this skill directory. All commands are non-interactive and safe: they only edit `skills[]` arrays in settings.json, never delete skill files.

## Commands

Start with `audit` — it shows the whole picture (active load, hidden skills, risks) and points to `doctor` or `list` for detail.

```bash
uv run scripts/skillbert.py list              # all skills: enabled/disabled, source, package
uv run scripts/skillbert.py enable <name>     # global force-include (+skills/<name>)
uv run scripts/skillbert.py disable <name>    # global glob-exclude (!skills/<name>/**)
uv run scripts/skillbert.py enable <name> --project   # project scope (<projekt>/.pi/settings.json)
uv run scripts/skillbert.py disable <name> --project
uv run scripts/skillbert.py enable <name> --package   # skale-skills package filter
uv run scripts/skillbert.py disable <name> --package
uv run scripts/skillbert.py why <name>        # which filter entry causes the status
uv run scripts/skillbert.py groups           # list skill groups (member counts, status)
uv run scripts/skillbert.py group enable <g>    # whole group on (one tree-glob)
uv run scripts/skillbert.py group disable <g>   # whole group off
uv run scripts/skillbert.py group enable <g> --uses N  # timed: auto-off after N days
uv run scripts/skillbert.py rank               # usage ranking
uv run scripts/skillbert.py sources            # per-skill update path (package/upstream/local)
uv run scripts/skillbert.py update <name>      # update via the right path (pi update / npx skills)
  source-register <name> <url>            # register an upstream for a skill/group
uv run scripts/skillbert.py install <owner/repo> [--skill <s>] [--agent <a>] [--list]   # adopt a third-party skill (npx skills add -g)
uv run scripts/skillbert.py cleanup [--apply]  # sweep: dangling symlinks, stale patterns/counters, empty dirs
uv run scripts/skillbert.py recommend list    # curated interesting skills
  recommend add <n> [--type s] [--cat c] [--why "..."]
  recommend trial <n> [--days N]          # sandbox a recommendation
uv run scripts/skillbert.py doctor            # full sanity: stale, duplicates, broken frontmatter, budget
uv run scripts/skillbert.py audit             # one-page management summary
```

## Skill groups

A group is a **subdirectory of a skills dir without its own SKILL.md** (e.g. `~/.agents/skills/matt-pocock/` containing 34 skills). pi discovers nested skills recursively; one tree-glob pattern toggles the whole group (`!skills/matt-pocock/**`). Membership = filesystem, no config drift. Single opt-in from a group: `enable matt-pocock/tdd` (group/name).

**Timed groups** (`--uses N`): for "ab und wann dazuschalten" sets. One calendar day = one use; every skillbert run ticks the counter (`~/.skillbert/state.json`) and auto-disables the group at 0. No hook needed — self-healing on next run.

**Trial sandbox** (`trial install <path> [--days N]`): newest hype skills land in `~/.agents/skills/.trial/`, enabled with auto-expiry. Expired trials are DELETED — no permanent clutter. `trial keep <name>` promotes a winner to permanent. `recommend` keeps a curated list of interesting skills/groups; `recommend trial <name>` sandboxes one. **Adoption** (`install <owner/repo>`): the explicit step after a verdict — runs the real `npx skills add -g` (security audit on) into `~/.agents/skills/`, registers the upstream for `update`; only on the user's explicit wish (trying ≠ adopting, see `references/sources.md`).

## Agent shares

**pi is the default agent and owner** of all skills (settings, groups, trial). Other agents only ever receive symlink shares into their personal skills dir — filesystem as source of truth: the symlink IS the share state, no config drift. Both agents read the same files; `pi update --extensions` updates all shares at once.

Agents (vercel-labs naming): `claude-code` (default for share), `codex`, `gemini-cli`, `cursor`, `copilot`. Groups link every member individually (agents load personal skills flat). `unshare` only ever removes symlinks pointing at our target — never real skill dirs, never foreign links. `cleanup` sweeps dangling shares in every agent dir.

## Workflow: slim defaults, project opt-in

1. `list` → see everything loaded
2. `disable <name>` for each skill you don't want globally
3. In a project needing more: `enable <name> --project` (writes `<projekt>/.pi/settings.json`)
4. `doctor` to clean stale patterns after removing skills

## Must-haves

`skillbert`, `web-search`, `fetch-url` are never disabled (script refuses).

## The three skill states (verified against pi source)

| State | loaded | in system prompt | agent auto-loads | `/skill:name` |
|---|---|---|---|---|
| ON (enabled, no flag) | yes | yes (name+desc) | yes | yes |
| MANUAL (enabled + `disable-model-invocation: true`) | yes | **NO** (filtered out) | no | yes |
| off (disabled, `!` filter) | **never loaded** | no | no | **NO — not callable** |

`list` shows all three states: ON / MANUAL / off. MANUAL = hidden from the prompt, still callable via `/skill:name`. Many CLI-wrapper skills (peep, rodney, surf) are MANUAL by design.

## Gotchas

- **Apply after change:** restart pi or `/reload` — settings.json is read at startup.
- **Three scopes:** global (`~/.pi/agent/settings.json` skills[]), project (`<projekt>/.pi/settings.json`), package (skale-skills `packages[].skills`). One command per scope: no flag, `--project`, `--package`.
- **Plain-path entries:** `skills[]` entries without `!`/`+`/`-` are paths pi loads directly (e.g. `"../../.pi/skills"`), resolved relative to the settings file. `list` shows these as `:path` source.
- **Package filter semantics differ:** plain patterns form an include-set (only listed skills load); global/project filters default to everything-on. skillbert writes the correct form per scope.
- **Extensions & MCP servers** are NOT skills — those stay with `scripts/skill-filter.sh` in the skale-skills repo.
- **`-` vs `!`:** `-path` matches exact paths only (no `**` globs); `!pattern` is the glob exclude. skillbert always writes the correct form.
- **Project trust:** project skills load only when pi trusts the project (`.pi/` resources require trust confirmation on first start).
- **Three states, not two:** `disable-model-invocation: true` (frontmatter) ≠ disabled. The flag hides the skill from the system prompt but `/skill:name` still works; a `!` filter unloads it completely. See the state table above.

## References

- `references/filter-semantics.md` — pi's `!`/`+`/`-` pattern rules, precedence, baseDir matching (read when debugging why a filter doesn't do what you expect)
- `references/sources.md` — all skill sources, load order, which settings file controls each
