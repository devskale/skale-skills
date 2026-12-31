---
name: skillbert
description: "Manage pi skill enablement — list, enable, disable skills across global, project, and package scopes. Use when the user wants to see which skills are active, turn skills on/off, add project-only skills, or slim down the default skill load."
license: MIT
compatibility: "Python 3.11+ (uv), pi settings.json"
metadata:
  version: "0.6.0"
---

# Skillbert

Installed as `skillbert` (`bash install.sh` → `~/.local/bin`); run it from any directory. Commands are non-interactive: `enable`/`disable` only edit `skills[]` arrays; `install`, `trial` and `cleanup --apply` do write and delete under `~/.agents/skills` — each only when asked.

## Commands

Start with `audit` — it shows the whole picture (active load, hidden skills, risks) and points to `doctor` or `list` for detail.

```bash
skillbert list              # all skills: enabled/disabled, source, package
skillbert enable <name>     # global force-include (+skills/<name>)
skillbert disable <name>    # global glob-exclude (!skills/<name>/**)
skillbert enable <name> --project   # project scope (<projekt>/.pi/settings.json)
skillbert disable <name> --project
skillbert enable <name> --package   # the filter of the package it comes from
skillbert disable <name> --package
skillbert why <name>        # which filter entry causes the status
skillbert groups             # list skill groups (member counts, status)
skillbert group enable <g>    # whole group on
skillbert group disable <g>   # whole group off
skillbert group enable <g> --uses N  # timed: auto-off after N days
skillbert rank               # usage ranking
skillbert sources            # per-skill update path (package/upstream/local)
skillbert update <name>      # update via the right path (pi update / npx skills)
  source-register <name> <url>            # register an upstream for a skill/group
skillbert install <owner/repo> [--skill <s>] [--agent <a>] [--list]   # adopt a third-party skill
skillbert share <name> [--agent <a>]   # symlink-share one skill/group into another agent's skills dir (unshare, shares likewise)
skillbert sync [--agent <a>] [--dry-run]  # every skill pi loads into every agent (or one) it can't already see; stale shares go
skillbert agents             # who reaches what of pi's skills, and what sync would do
skillbert cleanup [--apply]  # sweep: dangling symlinks, stale patterns/counters, empty dirs (folders with files are only reported)
skillbert recommend list    # curated interesting skills
  recommend add <n> [--type s] [--cat c] [--why "..."]
  recommend trial <n> [--days N]          # sandbox a recommendation
skillbert doctor            # full sanity: stale, duplicates, broken frontmatter, budget
skillbert audit             # one-page management summary
skillbert --selfcheck | --update
```

## Skill groups

A group is a **subdirectory of a skills dir without its own SKILL.md** (e.g. `~/.agents/skills/matt-pocock/` containing 34 skills). pi discovers nested skills recursively; one tree-glob pattern toggles the whole group (`!skills/matt-pocock/**`). Membership = filesystem, no config drift. Single opt-in from a group: `enable matt-pocock/tdd` (group/name).

**Timed groups** (`--uses N`): for "ab und wann dazuschalten" sets. One calendar day = one use; every skillbert run ticks the counter (`~/.skillbert/state.json`) and auto-disables the group at 0. No hook needed — self-healing on next run.

**Trial sandbox** (`trial install <path> [--days N]`): newest hype skills land in `~/.agents/skills/trial/`, enabled with auto-expiry. Expired trials are DELETED — no permanent clutter. `trial keep <name>` promotes a winner to permanent. `recommend` keeps a curated list of interesting skills/groups; `recommend trial <name>` sandboxes one. **Adoption** (`install <owner/repo>`): the explicit step after a verdict — runs the real `npx skills add -g` into `~/.agents/skills/`, registers the upstream for `update`; only on the user's explicit wish (trying ≠ adopting, see `references/sources.md`). It refuses to overwrite a skill that is already there under the same name. Upstream's security audit is advisory (a flagged skill installs with a warning) — read the `Security Risk Assessments` lines before `enable`.

## Agent shares

**pi is the default agent and owner** of all skills (settings, groups, trial). Other agents only ever receive symlink shares into their personal skills dir — filesystem as source of truth: the symlink IS the share state, no config drift. Both agents read the same files; `pi update --extensions` updates all shares at once.

Agents: `claude-code` → `~/.claude/skills` (default), `codex`, `cursor`, `copilot`, `pi-roam` → `~/.config/pi/skills`, `agy` (Antigravity) → `~/.gemini/config/skills`, `z-code` (ZCode) → `~/.zcode/skills` — where each reads and what it scans natively: [sources.md](references/sources.md#other-agents-where-they-read-and-sync). `sync` gives every agent each user-scope skill pi loads (ON and MANUAL) that it cannot already see, and drops shares pi no longer loads; re-run after `enable`/`disable`. Groups link every member individually (agents load personal skills flat). `unshare` only ever removes symlinks pointing at our target — never real skill dirs, never foreign links. `cleanup` sweeps dangling shares in every agent dir.

## Workflow: slim defaults, project opt-in

1. `list` → see everything loaded
2. `disable <name>` for each skill you don't want globally
3. In a project needing more: `enable <name> --project` (writes `<projekt>/.pi/settings.json`)
4. `doctor` to clean stale patterns after removing skills

## Must-haves

Keep `skillbert`, `web-search` and `fetch-url` on. That is a house rule: the script does not stop you.

## The three skill states (verified against pi source)

| State | loaded | in system prompt | agent auto-loads | `/skill:name` |
|---|---|---|---|---|
| ON (enabled, no flag) | yes | yes (name+desc) | yes | yes |
| MANUAL (enabled + `disable-model-invocation: true`) | yes | **NO** (filtered out) | no | yes |
| off (disabled, `!` filter) | **never loaded** | no | no | **NO — not callable** |

`list` shows all three states: ON / MANUAL / off. MANUAL = hidden from the prompt, still callable via `/skill:name`. Many CLI-wrapper skills (peep, rodney, surf) are MANUAL by design.

## Gotchas

- **Apply after change:** restart pi or `/reload` — settings.json is read at startup.
- **Three scopes:** global (`~/.pi/agent/settings.json` skills[]), project (`<projekt>/.pi/settings.json`), package (`packages[].skills`). No flag = global, or the package when the skill comes only from there. A project can add a global skill, not switch one off.
- **Plain-path entries:** `skills[]` entries without `!`/`+`/`-` are paths pi loads directly (e.g. `"../../.pi/skills"`), resolved relative to the settings file. `list` shows these as `:path` source.
- **Package filter semantics differ:** plain patterns form an include-set (only listed skills load); global/project filters default to everything-on. skillbert writes the correct form per scope.
- **Extensions & MCP servers** are NOT skills — those stay with `scripts/skill-filter.sh` in the skale-skills repo.
- **`+`/`-` vs `!`:** `+path` and `-path` match exact paths only (no `**` globs); `!pattern` is the glob exclude. Every switch is checked against these rules and fails loudly if another entry wins.
- **Project trust:** project skills load only when pi trusts the project (`.pi/` resources require trust confirmation on first start).
- **Three states, not two:** `disable-model-invocation: true` (frontmatter) ≠ disabled. The flag hides the skill from the system prompt but `/skill:name` still works; a `!` filter unloads it completely. See the state table above.

## References

- `references/filter-semantics.md` — pi's `!`/`+`/`-` pattern rules, precedence, baseDir matching (read when debugging why a filter doesn't do what you expect)
- `references/sources.md` — all skill sources, load order, which settings file controls each
