---
name: skillbert
description: "Manage pi skill enablement — list, enable, disable skills across global, project, and package scopes. Use when the user wants to see which skills are active, turn skills on/off, add project-only skills, or slim down the default skill load."
license: MIT
compatibility: "Python 3.11+ (uv), pi settings.json"
metadata:
  version: "1.1.0"
---

# Skillbert

```bash
SKILL_DIR="$(dirname "$(dirname "$(readlink -f "$0" 2>/dev/null || echo "$0")")")"
```

Run scripts relative to this skill directory. All commands are non-interactive and safe: they only edit `skills[]` arrays in settings.json, never delete skill files.

## Commands

```bash
uv run scripts/skillbert.py list              # all skills: enabled/disabled, source, package
uv run scripts/skillbert.py enable <name>     # global force-include (+skills/<name>)
uv run scripts/skillbert.py disable <name>    # global glob-exclude (!skills/<name>/**)
uv run scripts/skillbert.py enable <name> --project   # project scope (<projekt>/.pi/settings.json)
uv run scripts/skillbert.py disable <name> --project
uv run scripts/skillbert.py enable <name> --package   # skale-skills package filter
uv run scripts/skillbert.py disable <name> --package
uv run scripts/skillbert.py why <name>        # which filter entry causes the status
uv run scripts/skillbert.py doctor            # stale filter patterns
```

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
| enabled (no flag) | yes | yes (name+desc) | yes | yes |
| enabled + `disable-model-invocation: true` in frontmatter | yes | **NO** (filtered out) | no | yes |
| disabled (`!` filter) | **never loaded** | no | no | **NO — not callable** |

Key: `disable-model-invocation` hides a skill from the prompt but keeps it manually callable. A `!` filter removes it from pi entirely — `/skill:name` falls through as unknown.

## Gotchas

- **Apply after change:** restart pi or `/reload` — settings.json is read at startup.
- **Three scopes:** global (`~/.pi/agent/settings.json` skills[]), project (`<projekt>/.pi/settings.json`), package (skale-skills `packages[].skills`). One command per scope: no flag, `--project`, `--package`.
- **Package filter semantics differ:** plain patterns form an include-set (only listed skills load); global/project filters default to everything-on. skillbert writes the correct form per scope.
- **Extensions & MCP servers** are NOT skills — those stay with `scripts/skill-filter.sh` in the skale-skills repo.
- **`-` vs `!`:** `-path` matches exact paths only (no `**` globs); `!pattern` is the glob exclude. skillbert always writes the correct form.
- **Project trust:** project skills load only when pi trusts the project (`.pi/` resources require trust confirmation on first start).
- **Three states, not two:** `disable-model-invocation: true` (frontmatter) ≠ disabled. The flag hides the skill from the system prompt but `/skill:name` still works; a `!` filter unloads it completely. See the state table above.

## References

- `references/filter-semantics.md` — pi's `!`/`+`/`-` pattern rules, precedence, baseDir matching (read when debugging why a filter doesn't do what you expect)
- `references/sources.md` — all skill sources, load order, which settings file controls each
