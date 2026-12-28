# Repo layout — the three "not shipped" states

This repo keeps three categories of material out of what users get. They are easy to
confuse and must stay distinct, because **they are excluded from the pi package in
different ways**.

| Folder | State | Shipped? | What it holds |
|--------|-------|----------|---------------|
| [`docs/ideas.md`](docs/ideas.md) → `docs/*.md` | **Idea** — a well-developed issue | No | Rationale, alternatives, decision already made |
| [`under-review/`](under-review/) | **Under review** — built, decision open | No | Implemented but unshipped skills/extensions |
| [`deprecated/`](deprecated/) | **Deprecated** — finished, retired | No | Retired skills and tools, kept for archaeology |

The difference that matters:

- An **idea** is an issue that has been *reasoned through*: the decision is written down and
  nobody is waiting on it. It was never code. This is the slow lane of the issue board —
  if a doc here still needs a decision, it is an issue and belongs on the board.
- **Under review** is real code with tests, awaiting a shipping decision.
- **Deprecated** is shipped-then-retired code, kept so the reasoning survives.

## Why `deprecated/` sits outside `skills/`

`package.json` → `pi.skills` is `["./skills"]`, and pi discovers `SKILL.md`
**recursively** — everything under `skills/` is a candidate. Two readers walk that tree
without reading the manifest: pi, and the open skills CLI (`npx skills add`).

Until 2026-10-06 the archive lived at `skills/deprecated/`. That needed a
`!skills/deprecated/**` exclude for pi, and retired skills still showed up as
*installable* in `npx skills add devskale/skale-skills --list` (20 entries, including
`todo` and `viewimg`). The move to top-level `deprecated/` ended both: **nothing in the
archive sits in a discovery root, so nothing needs an exclude** — for pi, for `npx
skills`, for zcode, for every agent.

Consequences:

- **Do not add an exclude for it.** `!deprecated/**` in the manifest or in a settings
  filter matches nothing (the `./skills` glob never reaches the folder) and only
  suggests a mechanism that does not exist. Entries pointing at `skills/deprecated/…`
  in an older `settings.json` are harmless no-ops.
- **Only live, installable skills go under `skills/`.** An unfinished one belongs in
  `under-review/`, a finished one in `deprecated/` — the checklist is
  [docs/deprecation.md](docs/deprecation.md).
- **Non-skill retirements live there too** (`skiller/`, a Python CLI with no
  `SKILL.md`): one archive for everything retired, whatever its shape.

## Invariants to preserve when adding or moving anything

1. `skills/` holds live skills only. Retiring one moves it to `deprecated/` — nothing
   else is needed, and nothing else should be added
   ([docs/deprecation.md](docs/deprecation.md)).
2. `tests/docs/test.sh` fails on `docs/` files no hub references. Sketches therefore need a
   row in `docs/ideas.md`; that page is the single hub for that folder (AGENTS.md links to
   the page, not to individual sketches, so the table does not grow there).
3. `under-review/` content must never gain a manifest, installer, or `link-agents.sh`
   entry — that is what makes it "not shipped".
