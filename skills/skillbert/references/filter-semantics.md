# Filter semantics (verified against pi 1.12.0, `package-manager.ts`)

pi's `skills[]` array in settings.json controls enablement. Default: everything enabled.

## Pattern types

| Pattern | Meaning | Matching |
|---|---|---|
| `!pattern` | glob-exclude | minimatch against: rel path (from baseDir), filename, parent-dir name, full posix path |
| `+path` | force-include | **exact** only (rel path, parent dir, or full path) — overrides `!` |
| `-path` | force-exclude | **exact** only — overrides `+` (strongest statement) |
| `path` (plain) | include | only meaningful in package `skills[]` lists |

## Precedence (evaluation order per skill)

```
enabled = true
if any !pattern matches  -> enabled = false
if any +path matches     -> enabled = true
if any -path matches     -> enabled = false   (final)
```

## What the patterns match for a skill at `<baseDir>/skills/<name>/SKILL.md`

- `skills/<name>` — parent-dir rel path ✓
- `skills/<name>/**` — tree glob ✓
- `<name>` — parent-dir *name* ✓ (pi matches the bare directory name too!)
- `skills/<name>/SKILL.md` — file rel path ✓

**Gotcha:** because pi matches the bare parent-dir name, `!web-search` also excludes the package skill `web-search` if the package filter shares the baseDir. Package skills have their own baseDir (inside the package clone), so global `!` patterns do NOT hit package skills — that's why web-search/fetch-url must be managed via the package's own `skills[]` filter.

## baseDir per source

| Source | baseDir | settings file |
|---|---|---|
| `~/.pi/agent/skills/` | `~/.pi/agent` | `~/.pi/agent/settings.json` |
| `~/.agents/skills/` | `~/.agents` | `~/.pi/agent/settings.json` (same file!) |
| `<projekt>/.pi/skills/` | `<projekt>/.pi` | `<projekt>/.pi/settings.json` |
| `<projekt>/.agents/skills/` | `<projekt>/.agents` | `<projekt>/.pi/settings.json` |
| package skills | package dir | package `skills[]` in `packages` entry |

**Consequence:** one global `!skills/<name>/**` entry in `~/.pi/agent/settings.json` covers BOTH user sources (`~/.pi/agent/skills/` and `~/.agents/skills/`) — pi applies the same override list to each source's baseDir.

## skillbert's canonical writes

- enable: `+skills/<name>`
- disable: `!skills/<name>/**`

- group enable: removes what blocks the group; a member a wider `!` still blocks gets its own
  `+skills/<group>/<name>` (pi reads `+skills/<group>/**` as a literal path — it does nothing)
- package skill: edits that package's `skills[]`, keeping the include-set where there is one

Before writing, every older entry for exactly this skill is dropped, in any spelling. After it, the
result is evaluated again; if another entry still wins, the command fails and names it.

pi never looks into folders starting with a dot, and follows symlinks. `tests/skillbert/pi_parity.py`
compares all of this with a real pi.

Both forms work for all loose-skill sources. Removing an entry re-enables the default (enabled).
