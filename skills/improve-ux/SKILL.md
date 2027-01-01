---
disable-model-invocation: true
name: improve-ux
description: Improve UI/UX grounded in curated reference sites, with a ratings loop and findings ledger. Use when polishing a component, page, or design system (hierarchy, spacing, motion, accessibility, copy).
license: MIT
compatibility: "Network for reference-site study; browser for screenshots"
metadata:
  version: "0.5.0"
---

# improve-ux

Improve a UI by grounding each change in concrete patterns from curated reference
sites and numeric standards — then record what helped, so both the reference
list and the target's progress get better run over run.

Taste comes **from the references**, not from memory alone. A change you cannot
cite is an opinion; cut it or find support for it. Where a standard exists
(WCAG, Material, DTCG), cite the **number**, not the vibe.

## Topic router — load only what the task needs

| Task | Read first |
|------|------------|
| Accessibility pass | [references/sota/a11y.md](references/sota/a11y.md) |
| Animation / transitions | [references/sota/motion.md](references/sota/motion.md) |
| Colors, tokens, theming | [references/sota/tokens.md](references/sota/tokens.md) |
| Empty / loading states | [references/sota/states.md](references/sota/states.md) |
| Choosing a11y tooling | [references/sota/tooling.md](references/sota/tooling.md) |
| Any visual grounding | `improve-ux sites [<word>]` — pick 1–3, best rated first |
| Whole-review / deep dive | [references/deep-review.md](references/deep-review.md) — external skill bundle |

Never load every topic file "to be safe" — route, then read.

## Workflow

### 1. Understand the target
Component(s), page(s), flow? Stack, goal? **Check for an existing findings
ledger first** (`improve-ux ledger show`) — continue the last pass instead of
restarting from zero. Ask only if genuinely ambiguous.

### 2. Route & pick references
Topic router above → read that one file. Then pick 1–3 sites from
`improve-ux sites <word>` (shipped list: [references/SITES.md](references/SITES.md)).

### 3. Ground in real patterns
Fetch the chosen sites (`fetch-url` / curl); extract concrete, applicable
patterns — spacing scales, easing curves, focus styles, copy tone. Name each
pattern precisely enough to implement it.

### 4. Improve — priority ladder, capped
Order: **a11y blockers** → **structure & hierarchy** → **interaction & motion**
→ **copy & polish**. Stop or defer when a pass gets big (≤ ~7 kept changes);
deferred items go to the ledger. Every change cites its source in one clause:

> Button target padded to 44×44 CSS px (per WCAG 2.5.5).

### 5. Verify
[references/verify.md](references/verify.md) — before/after screenshots via
`rodney`, plus `improve-ux axe` for a11y. Not done until verified.

### 6. Record
- **Sites:** `improve-ux rate <site>` for **every** site you opened, with `--helped`
  only when a change was kept. Rating only the hits makes the order useless.
- **Target:** new findings with `ledger add`, closed ones with `ledger set F3 fixed`.
  Everything deferred stays open; the next pass starts there
  ([references/ledger.md](references/ledger.md)).

## Commands

```bash
improve-ux sites [<word>]                         # reference sites with ratings, best first
improve-ux rate <site> [--helped] [--note "…"]    # record a use; rate --top lists rated ones
improve-ux ledger init <name> [--stack "…"]       # findings ledger for this project
improve-ux ledger add "<issue>" [--severity blocker|major|minor] [--citation C] [--fix F]
improve-ux ledger set F1 F2 fixed|open            # close or reopen
improve-ux ledger show [<name>]                   # open items first
improve-ux axe                                    # a11y check of the page open in rodney
improve-ux discover [--x] [--all]                 # search for new sites (--x: X via peep)
improve-ux add <url> "<focus>" --group <heading>  # add one to your own list
```

`discover` shows each candidate once (`--all` repeats them). Open the ones that fill
a gap, write the focus from what you saw, then `add`. Its queries:
[references/discovery-queries.txt](references/discovery-queries.txt). Ratings, ledgers
and own sites live in `~/.local/share/skale-skills/improve-ux`.

## Rules

- Numbers over vibes; cite the criterion — full tables live in the topic files.
- Accessibility is never optional; verify with axe-core, not by eye.
- Prefer OKLCH ramps + DTCG tokens over hardcoded literals.
- One source of truth per pattern: cite, don't restate.
- Small reviewable diffs; defer the rest to the ledger.
