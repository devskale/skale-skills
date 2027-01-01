---
name: figure
description: Draw hand-drawn-style architecture or workflow figures (sketchy Excalidraw look) as SVG + PNG from a small .fig.mjs spec, and share them as a link. Use when the user wants a presentation-style diagram figure.
license: MIT
compatibility: "Node 18+ (build scripts use ESM .mjs)"
metadata:
  author: skale-dev
  version: "1.6.1"
disable-model-invocation: true
---

# figure — hand-drawn architecture figures from a spec

Write a small spec (nodes + edges + badges) → a consistent hand-drawn SVG **and** PNG from
CC0 icons + the Patrick Hand font. Same spec → same figure. Runs only via `/skill:figure`.

> **Ecosystem:** auto-laid-out technical diagrams (sequence/ER/class, many nodes) → the
> **`d2`** skill · shareable page/report (cards, timelines, one HTML + URL) → the
> **`visualize`** skill · `figure` = hand-drawn, durable presentation figures, at its
> best with 5–12 boxes.

> **Provenance:** vendored from [skale-dev/rag-eval](https://github.com/skale-dev/rag-eval/tree/main/figure)
> (commit `d9fd6424`, 2026-07-28). Everything is CC0/OFL, see `LICENSING.md`; third-party
> reference images were **not** copied (`styleguide/reference/NOTICE.md`).

## Quick start

```bash
figure my-fig.fig.mjs                      # -> ~/.cache/generated/<name>/{*.svg,*.png}
figure my-fig.fig.mjs --out docs/figures --watch    # rebuild on every save
figure my-fig.fig.mjs --steps              # also one PNG per step, for slides
figure share my-fig.fig.mjs --steps        # upload to skale.dev/throway, link = last line
figure lint my-fig.fig.mjs                 # check only · figure icons = all icon names
```

- **No `figure` command?** Run `./install.sh` in this folder, or call the file `figure` in it directly.
- **Needs:** Node ≥18. PNG uses `rsvg-convert` (`brew install librsvg`) — no
  Playwright/Chromium; if missing, the build emits only the SVG and says so.
- **"Share it", "send me a link", "show me online"** → run `figure share` right away and answer with
  the link; don't ask where to. After changes run it again: same link. Anyone with the link can
  see the figure, so ask first only if it shows something confidential.
- **As a file:** send the PNG; the SVG needs Patrick Hand. `--outline` adds an SVG that doesn't.
- **Always-on lint:** specs that can't be drawn (unknown icon or node, missing position,
  duplicate ids) exit 1. Warnings don't block: text collisions, labels too big for their
  box, arrows through nodes, text on arrows, anything out of bounds. Fix them, then look
  at the PNG.

## Authoring

Keep `<name>.fig.mjs` (a default-exported spec) in the project the figure belongs to, not in
this skill's folder: a package update can replace it. Place nodes by `col` / `row` (from 1;
`1.5` = in between). Arrows, line breaks, text and canvas size are automatic, so add `path`,
`labelT` or `labelSize` only if the result needs it. `--steps` follows the badge numbers. All fields: `build/README.md`. Worked example:
`diagrams/examples/web-search/web-search.fig.mjs`.

```js
export default {
  name: 'my-figure', title: 'My Pipeline',
  nodes: [
    { id: 'q',   col: 1, row: 1, icon: 'doc-envelope',      color: 'tan',   label: 'Query' },
    { id: 'agt', col: 2, row: 1, icon: 'llm-agent-brain',   agent: true,    label: 'Decide' },
    { id: 'db',  col: 3, row: 1, icon: 'database',          color: 'tan',   label: 'Orders' },
    { id: 'out', col: 2, row: 2, icon: 'doc-lines-success', color: 'green', label: 'Answer' },
  ],
  groups: [{ id: 'src', label: 'Data sources', nodes: ['db'], color: 'tan' }],   // optional
  edges: [
    { from: 'q',   to: 'agt', badge: 1 },
    { from: 'agt', to: 'src', badge: 2, label: 'look up' },   // arrows may end at groups
    { from: 'agt', to: 'out', badge: 3 },
  ],
};
```

## House style (short version)

- **Golden rule:** every diagram is a *hand-drawn sketch*, not a corporate flowchart.
- **One font everywhere:** Patrick Hand (OFL) — font stacks end in `cursive`, never `sans-serif`.
- **Dashed arrows** are the default connector; thin dark-grey stroke, simple arrowhead.
- **Numbered step badges** (cream `#FDF0D0`, dashed orange border) on every transition,
  in execution order — the compositor snaps them to clear whitespace.
- **Semantic colour** (agent = red, LLM = amber, success = green, web = blue …):
  palette table in `styleguide/STYLE.md` §7.

Full style: `styleguide/STYLE.md` · licensing policy (non-negotiable, no vendor logos,
no CC-BY): `LICENSING.md`.

## Layout

| Path | What |
|------|------|
| `build/` | compositor — `compose.mjs` (library), `raster.mjs` (SVG→PNG), `build_figures.mjs` (CLI); see `build/README.md` |
| `assets/` | CC0 icons, images, house font — **reuse before redrawing**; see `assets/README.md` |
| `styleguide/` | house style (`STYLE.md`) + reference NOTICE |
| `diagrams/` | specs + built output — examples: `architectures/` (react/rewoo/traditional RAG), `examples/` |
| `_scratch/` | **gitignored** local one-off figures — don't commit |

## Install

`pi install git:github.com/devskale/skale-skills`, then enable `figure` via `pi config`.
