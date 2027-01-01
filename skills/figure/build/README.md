# build/ — the figure compositor

Assemble full diagrams from the CC0 icon set **repeatably and consistently**. You write a
small spec (nodes + edges + badges); the compositor lays it out with the house palette,
Patrick Hand font, standard boxes, dashed arrows, and numbered step badges — then renders a
matching SVG **and** PNG. Same spec → identical figure, every time.

## Files

- `compose.mjs` — the library. `composeSVG(spec)` → house-style SVG string. Owns the
  palette, boxes, arrows, badges, frame and the seeded hand-drawn wobble.
- `layout.mjs` — resolves where everything goes, using `grid.mjs` (columns and rows) and
  `route.mjs` (arrows); `font-metrics.mjs` holds the glyph widths.
- `steps.mjs` — which parts are visible at which step (`--steps`).
- `share.mjs` — the page behind `figure share`; the upload is `visualize share`.
- `review_figure.mjs` — the lint. `--strict` also fails on warnings.
- `raster.mjs` — shared SVG→PNG renderer (`rsvg-convert` / librsvg). Uses the bundled Patrick Hand; no font
  install needed.
- `build_figures.mjs` — CLI. Builds the given specs, or all of `diagrams/`, → `<name>.svg` + `<name>.png`.

## Build

The toolchain needs **`rsvg-convert`** (from **librsvg**) for the PNG step — a lightweight
native rasterizer; the SVG step is pure Node with zero dependencies. Install it once:

```
# macOS
brew install librsvg
# Linux (Debian/Ubuntu / Fedora)
sudo apt install librsvg2-bin      # or: sudo dnf install librsvg2-tools
```

Nothing to install from npm. `figure x.fig.mjs` runs `build_figures.mjs`; `figure --help` lists the
options. From this skill's folder:

```
npm run figures        # build all diagrams
npm run icons          # re-render assets/**/*.svg -> matching *.png
npm run build          # both
```

If `rsvg-convert` is missing, the build emits only the SVG and says so. If it is present but
a render fails, the build exits 1.

Rendered images (`.svg` + `.png`) are written to `$XDG_CACHE_HOME/generated/<name>/`
(default `~/.cache/generated/<name>/`; override with the `FIGURE_OUT_DIR` env var) — **not** next to the spec — so this skill's
`diagrams/` stays clean. The examples' committed renders are refreshed by copying them over.
Without arguments the builder scans `diagrams/` **recursively**.

## Authoring a figure

Keep `<name>.fig.mjs` **in the project the figure belongs to** and pass its path to the
builder; a package update can replace this skill's folder. `diagrams/` is for the skill's own
examples. The file default-exports a spec.
Nodes go on a grid (`col`, `row`); columns and rows size themselves, and so does the canvas.
Worked example: `../diagrams/examples/web-search/web-search.fig.mjs`. Pixel coordinates
(`x`, `y` = top-left, plus `width`/`height` of the figure) still work, also mixed with the grid:
`../diagrams/architectures/rewoo-agent/rewoo-agent.fig.mjs`.

Figure fields: `name`, `title`, `nodes`, `edges`, `groups`, and optionally `gapX` (100), `gapY`
(80), `width`, `height`, `frame: false`, `frameColor`.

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

### Node fields

| field | meaning |
|-------|---------|
| `id` | unique handle used by edges |
| `col, row` | grid position, from 1; fractions sit between cells (`1.5`) |
| `x, y` | top-left in pixels; overrides `col` / `row` for that axis |
| `w, h` | size (default 150×150) |
| `icon` | icon basename from `../assets/icons/` (e.g. `llm-brain`) |
| `label` | text under the icon; wraps and shrinks (20 → 14px) to fit, `\n` forces a break |
| `color` | semantic stroke colour: `red amber green lilac blue tan maroon` (or a hex) |
| `fill` | override the soft background fill |
| `agent` | `true` → white box + ink border (the "LLM Agent" convention) |
| `plain` | `true` → draw icon/label with no box |
| `iconSize`, `labelSize` | fine-tuning; a fixed `labelSize` never shrinks |
| `step` | show from this step on, instead of with its first arrow (`--steps`) |

### Step images

`--steps` writes `<name>.step-01.png`, `-02`, …: same size, nothing moves, each adding one badge.
An arrow brings both its boxes along. Arrows without a badge appear once both ends are there.
The last image is the full figure.

### Sharing

`figure share a.fig.mjs [b.fig.mjs …] [--steps]` puts the figures on one page on skale.dev/throway.
The link is `fig-<name>-<hash of the spec paths>`, so sharing again updates the same page and never
touches someone else's. The spec itself is not uploaded. Pages expire if unused; share again to
bring one back. `VISUALIZE_THROWAWAY` points to another store.

### Group fields

A labelled panel behind related nodes, e.g. "Data sources".

| field | meaning |
|-------|---------|
| `nodes` | member ids; the outline fits itself around them |
| `label`, `color` | heading and tint |
| `id` | only needed if an edge should start or end at the group |

### Edge fields

| field | meaning |
|-------|---------|
| `from, to` | node or group ids |
| `fromSide, toSide` | anchor sides `top/right/bottom/left`; each one omitted is chosen automatically |
| `route` | `'straight'` → direct line, diagonal if need be |
| `path` | explicit polyline `[[x,y],…]` (overrides routing) |
| `dashed` | default `true`; set `false` for a solid arrow |
| `badge` | step number in the cream/orange-dashed badge; also the order for `--steps` |
| `step` | the same order without showing a number |
| `badgeT` / `badgeAt` | override badge position: fraction along the path, or absolute `[x,y]` |
| `label` | edge label; `labelT` / `labelAt` / `labelOffset` override its position |
| `branch` | `'yes'` (green) or `'no'` (red); `branchT` / `branchAt` / `branchOffset` override |

**You normally don't set any of the `*T` / `*At` / `*Offset` overrides.** By default the
compositor:
- routes each **arrow** straight where possible, otherwise at right angles around boxes, with
  few bends and crossings (`route.mjs`);
- puts each **badge** in clear space on its line, as close to the middle as it can;
- puts each **label** beside the line where it covers no box, text or other arrow;
- draws **all badges and labels on top of the nodes**, so nothing can hide them.

If a route is not what you want, set `fromSide` / `toSide` first, `path` last.

## Design notes

- **Icons are embedded, not linked** (nested `<svg>`), so the SVG needs no sidecar files.
- **The font is not embedded in the SVG.** A viewer without Patrick Hand installed shows its
  own cursive font; share the PNG, or build with `--outline` for an SVG with text as shapes.
- **Strokes wobble, but repeatably** — each element's wobble is seeded by its id.
- **Consistency comes from the library**, not the spec: palette, font, badge/arrow/box
  styling live in `compose.mjs`. Change them there and every figure updates on rebuild.
- **No sans, ever** — all text is Patrick Hand with a `cursive` fallback (see
  `../styleguide/STYLE.md` §3).
- Everything the compositor draws is self-made/CC0; keep it that way (`../LICENSING.md`).
- Prefer this route for pipeline/architecture diagrams that must stay consistent across a
  document. For one-off freehand sketches, Excalidraw in the same style is still fine.
