# Skill sources and load order

pi scans these locations (order matters for name-collision precedence: earlier = wins, loser skipped with a diagnostic).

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

## Current must-have set (house policy)

```
skillbert     — the manager (this skill)
web-search    — package skill, managed via skill-filter.sh
fetch-url     — package skill, managed via skill-filter.sh
```

Everything else: opt-in per project via `skillbert enable <name> --project`.
