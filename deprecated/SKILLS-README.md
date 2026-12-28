# Deprecated skills

These skills have been retired from the active package. They live here at `deprecated/<name>/SKILL.md` for reference and archaeology.

**How they're kept out of the running agent:** by location. `package.json` → `pi.skills` is `["./skills"]`, and this folder sits outside that glob — pi (which discovers `SKILL.md` **recursively**), the open skills CLI and every other agent stop at `skills/`. No manifest exclude and no settings entry is involved. Until 2026-10-06 the archive lived at `skills/deprecated/` and needed `!skills/deprecated/**` in the manifest — and still showed up as *installable* in `npx skills add devskale/skale-skills --list`. Filter entries pointing at `skills/deprecated/…` in an older `settings.json` are harmless no-ops.

> **Use `!` (glob exclude), not `-` (force-exclude), for tree excludes in a settings filter.** `matchesAnyExactPattern` (used for `-`) does exact string matching and **does not expand globs** — so `-skills/<name>/**` is a silent no-op. (Exact single-file entries like `-skills/youtube/SKILL.md` are fine as `-` since they're exact paths.)

| Skill | Was | Replaced by |
|---|---|---|
| `todo` | TODO.md task tracking for multi-step work | — |
| `agent-skill-creator` | Guide for creating skills for any AI agent | — |
| `agents-md-init` | Create and update AGENTS.md files | — |
| `command-creator` | Custom commands for pi and OpenCode | — |
| `improve-skill` | Improve skills from session transcripts | — |
| `readme-write` | Generate and update README.md files | — |
| [`viewimg`](viewimg/SKILL.md) | Display an image in the terminal (view-only, no VLM) | `read img.jpg` (native display) + `read_image`/`/readimg` (VLM). See [docs/image-display-deprecation.md](../../docs/image-display-deprecation.md) |

To use one anyway, symlink it to a depth pi scans:

```bash
ln -s "$PWD/deprecated/<name>" ~/.pi/agent/skills/<name>
```

## Archiving a skill (convention)

When a skill is superseded, **archive** it here rather than deleting or leaving it live. Full checklist in [docs/deprecation.md](../../docs/deprecation.md):

1. `git mv skills/<name> deprecated/<name>` — out of the discovery root.
2. `git mv tests/<name> tests/deprecated/<name>` — keep the backward-compat suite with the code.
3. Add a row to the table above (Skill | Was | Replaced by).
4. Fix the `~/.local/bin/<cmd>` symlink to the new path.
5. Regenerate `SKILL-INDEX.md` (`uv run index-skills.py`).
6. Update `AGENTS.md` + any docs; point the migration guide at the new path.

**Being outside `skills/` is what retires it — not depth, not a filter.** pi loads `SKILL.md` recursively, so a deeper folder inside `skills/` would still load; the top-level location is the whole mechanism. Do not move anything back under `skills/`, and do not "harden" it with an exclude: `!deprecated/**` matches nothing, because the `./skills` glob never reaches this folder.

**Path-depth gotcha:** test scripts reach the repo root with `cd "$(dirname "$0")/../.."`. Moving a test one level deeper (to `tests/deprecated/<name>/`) silently lands it in `tests/` and every check fails with exit 127 — bump the `../` depth to match and re-run before committing.
