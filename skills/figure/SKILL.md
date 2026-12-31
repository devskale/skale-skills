---
name: figure
description: Draw hand-drawn-style architecture or workflow figures (sketchy Excalidraw look) as SVG + PNG from a small .fig.mjs spec. Use when the user wants a presentation-style diagram figure.
license: MIT
compatibility: "Node 18+ (build scripts use ESM .mjs)"
metadata:
  author: skale-dev
  version: "1.3.0"
disable-model-invocation: true
---

# figure — hand-drawn architecture figures from a spec

> **Manual only** — invoke explicitly with `/skill:figure`; the agent won't reach for it
> on its own.

Write a small spec (nodes + edges + badges) → a consistent hand-drawn SVG **and** PNG,
assembled from CC0 icons + the Patrick Hand font. Same spec → identical figure every
time; a palette change in the library re-styles every figure on rebuild.

> **Ecosystem:** auto-laid-out technical diagrams (sequence/ER/class, many nodes) → the
> **`d2`** skill · shareable page/report (cards, timelines, one HTML + URL) → the
> **`visualize`** skill · `figure` = hand-drawn, durable presentation figures where you
> place every node yourself.

> **Provenance:** vendored from the [`figure/` toolchain](https://github.com/skale-dev/rag-eval/tree/main/figure)
> in skale-dev/rag-eval (commit `d9fd6424`, 2026-07-28). Compositor, icons, font, house
> style are CC0/OFL — see `LICENSING.md`; third-party reference images were **not**
> copied (`styleguide/reference/NOTICE.md`).

## Quick start

```bash
# <skill> = this skill's folder; run from your own project
node <skill>/build/build_figures.mjs my-fig.fig.mjs    # -> ~/.cache/generated/<name>/{*.svg,*.png}
FIGURE_OUT_DIR=docs/figures node <skill>/build/build_figures.mjs my-fig.fig.mjs
```

- **Output:** `$XDG_CACHE_HOME/generated` (default `~/.cache/generated/`); override with `FIGURE_OUT_DIR`.
- **Needs:** Node ≥18. PNG uses `rsvg-convert` (`brew install librsvg`) — no
  Playwright/Chromium; if missing, the build emits only the SVG and says so.
- **Share the PNG:** the SVG does not embed Patrick Hand, so it needs the font installed.
- **Always-on lint:** specs that can't be drawn (unknown icon or node, missing coordinates,
  duplicate ids) exit 1. Warnings don't block: text collisions, labels too big for their
  box, arrows through nodes or ending in space, anything out of bounds. Fix them, then look
  at the PNG. Lint only: `node <skill>/build/review_figure.mjs --strict x.fig.mjs`.

## Authoring

Keep `<name>.fig.mjs` (a default-exported spec) in the project the figure belongs to, not in
this skill's folder: a package update can replace it. Coordinates are absolute; `(x,y)` is a node's top-left; author on a loose grid.
Full node/edge field reference: `build/README.md`. Worked example:
`diagrams/architectures/rewoo-agent/rewoo-agent.fig.mjs`.

```js
export default {
  name: 'my-figure', title: 'My Pipeline', width: 1200, height: 760,
  nodes: [
    { id: 'q',   x: 60,  y: 110, icon: 'doc-envelope',      color: 'tan',   label: 'Query' },
    { id: 'agt', x: 300, y: 110, icon: 'llm-agent-brain',   agent: true,    label: 'Decide' },
    { id: 'out', x: 540, y: 110, icon: 'doc-lines-success', color: 'green', label: 'Answer' },
  ],
  edges: [
    { from: 'q',   to: 'agt', badge: 1 },
    { from: 'agt', to: 'out', badge: 2, branch: 'yes' },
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

Ships in the `skale-skills` pi package: `pi install git:github.com/devskale/skale-skills`,
then enable `figure` via `pi config`. Standalone symlink:
`ln -s "$(pwd)/skills/figure" ~/.pi/agent/skills/figure`.
