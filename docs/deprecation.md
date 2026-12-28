# Deprecating a skill — the procedure

When a skill is superseded (like `viewimg` → `read img.jpg`), **archive** it rather than
deleting it or leaving it live: history stays for archaeology, the active package stays
clean. The folder semantics live in [LAYOUT.md](../LAYOUT.md); this page is the how-to.

## Steps

1. **Move** `skills/<name>/` → `deprecated/<name>/` (`git mv`). The move alone retires
   it: `package.json` → `pi.skills` is `["./skills"]` and the archive sits outside that
   glob, so pi, `npx skills` and every other agent stop seeing it — no manifest exclude,
   no settings entry. (This is the 2026-10-06 cut. Before it the archive lived at
   `skills/deprecated/` and needed `!skills/deprecated/**` in the manifest.)
2. **Move** `tests/<name>/` → `tests/deprecated/<name>/` alongside it (the backward-compat
   suite stays with the code) — mind the path-depth trap below.
3. **Add a row** to [`deprecated/SKILLS-README.md`](../deprecated/SKILLS-README.md)
   (Skill | Was | Replaced by).
4. **Fix the `~/.local/bin/<cmd>` symlink** — it points into the old path and silently
   breaks otherwise.
5. **Regenerate** `SKILL-INDEX.md` locally (`uv run index-skills.py`) — machine-local, gitignored.
6. **Update references** in AGENTS.md and other docs; point the migration guide at the new
   path. `tests/docs/test.sh` fails on dead links and docs orphans, so a moved doc must be re-linked.
7. Keep the archived `SKILL.md`'s deprecation banner and migration table; the launcher
   stays functional for backward-compat but is frozen (no further development).

## Load-bearing traps

**Location is the mechanism.** pi discovers `SKILL.md` recursively, so directory depth
*inside* `skills/` does **not** hide a skill — being outside `skills/` does. Anything
moved back under `skills/`, or symlinked into a scanned root such as `~/.pi/agent/skills/`
or `~/.agents/skills/`, is live again for whoever reads that root.

**Old filter entries are no-ops, not a safety net.** `-skills/deprecated/<name>/SKILL.md`
and `!skills/deprecated/**` in a `settings.json` written before 2026-10-06 match nothing
today. They are harmless — do not rely on them, and do not add new ones.

**Use `!` (glob exclude), never `-` (force-exclude), for tree excludes** — in settings
filters (e.g. `!skills/<name>/**`): `-` does exact string matching and silently ignores
the `**` glob. Exact single-file entries like `-skills/youtube/SKILL.md` are fine as `-`.

**Never prefix manifest glob-excludes with `./`.** pi matches patterns against
package-root-relative paths via minimatch, and `!./skills/deprecated/**` silently matched
**nothing** — minimatch does not strip the leading `./`. Confirmed against pi's own matcher
(2026-09-21): `"./skills/deprecated/**"` → false, `"skills/deprecated/**"` → true. The
broken form shipped for weeks while deprecated skills stayed active on fresh installs.
The manifest carries no exclude today; the rule applies the moment one is needed again.

**Bump the path depth when moving a test deeper.** Test scripts reach the repo root with
`cd "$(dirname "$0")/../.."`. Moving one level deeper (e.g. `tests/viewimg/` →
`tests/deprecated/viewimg/`) lands the script in `tests/` instead of the root and every
check fails with exit 127. Always re-run the moved suite before committing.

## Helper: `scripts/skill-filter.sh`

Manages the settings/MCP filters so nobody hand-edits JSON and hits the `-` vs `!` trap.
It edits `~/.pi/agent/settings.json` (per-user filter); the **package-author** manifest
in `package.json` is edited directly, since it ships with the package:

```bash
scripts/skill-filter.sh list                          # show package filters + MCP servers
scripts/skill-filter.sh disable skill youtube         # → -skills/youtube/SKILL.md
scripts/skill-filter.sh enable  skill youtube         # → +skills/youtube/SKILL.md
scripts/skill-filter.sh disable extension imagegen    # → -extensions/imagegen.ts
scripts/skill-filter.sh disable mcp chrome-devtools   # → "enabled": false in ~/.pi/agent/mcp.json (entry kept)
```

It writes the correct `!` glob for tree excludes and `-`/`+` exact paths for single
resources (matching what `pi config` generates), and never touches real settings/MCP files
in its test suite (`tests/skill-filter/` runs against temp copies).

> Its `deprecated` special case (`disable skill deprecated`, and the
> `!skills/deprecated/**` entry that `seed-defaults` writes) predates the 2026-10-06 move
> and matches nothing. Harmless — retired skills need no filter.
