// figure — the figure skill, drawn by itself.
// Depicts the post-deepening architecture: a spec flows into layout(), which resolves a
// pure-data model that TWO consumers read — composeSVG (model -> SVG) and review_figure
// (model -> bounds/collisions). One model, two adapters over the seam.
//
// Badge logic: the numbered spine traces resolution (1 spec in -> 2 resolve model). The
// two consumer edges are unnumbered (they read the SAME model concurrently, not in
// sequence) — mirroring how fetch-url left parallel alternatives unnumbered.
// Lint:  node build/review_figure.mjs diagrams/examples/figure/figure.fig.mjs

export default {
  name: 'figure',
  title: 'figure skill — itself',

  nodes: [
    { id: 'spec',    col: 1, row: 1.5, icon: 'doc-lines',       color: 'tan',   label: 'Spec\n.fig.mjs' },
    { id: 'layout',  col: 2, row: 1.5, icon: 'llm-agent-brain', agent: true,    label: 'layout()' },
    { id: 'model',   col: 3, row: 1.5, icon: 'doc-lines',       color: 'lilac', label: 'Resolved\nmodel' },
    { id: 'compose', col: 4, row: 1,   icon: 'code-tools',      color: 'green', label: 'composeSVG()' },
    { id: 'review',  col: 4, row: 2,   icon: 'code-tools',      color: 'blue',  label: 'reviewSpec()' },
    { id: 'svg',     col: 5, row: 1,   icon: 'doc-lines-success', color: 'green', label: 'SVG + PNG' },
    { id: 'lint',    col: 5, row: 2,   icon: 'doc-lines-success', color: 'green', label: 'Lint report' },
  ],

  edges: [
    { from: 'spec',   to: 'layout', badge: 1 },
    { from: 'layout', to: 'model',  badge: 2, label: 'resolve' },
    // the same model feeds both consumers: alternatives, not steps, so no numbers
    { from: 'model',  to: 'compose', label: 'draw' },
    { from: 'model',  to: 'review',  label: 'check' },
    { from: 'compose', to: 'svg' },
    { from: 'review',  to: 'lint' },
  ],
};
