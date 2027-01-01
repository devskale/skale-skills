# Routing — answer inline, build inline, or recommend d2 / figure

Three tiers, cheapest first. **Check tier 0 before anything else.**

## Tier 0 — answer inline (no file)

If one small form answers the question — pseudocode, call tree, component tree, annotated file
tree, or a diff matched to the shape — **answer inline** and build nothing. See
[code-forms.md](code-forms.md). No URL, no temp file, no validation.

Build a page only when the content is a **set** to scan/share/print, the user named a
deliverable, or no single inline form fits.

## Tier 1 — build inline (this skill's own diagram in a page)

`visualize` builds its own simple diagrams inline (SVG arrows, optional Mermaid) — good
for a small graph embedded in a page. But some challenges are **better served by `d2`
(auto-laid-out technical diagrams) or `figure` (hand-drawn presentation figures)**. Both
are manual-only (`/skill:d2` / `/skill:figure`), so `visualize` **recommends and stops** —
don't build a weak inline version. Neither shows up in
the agent's skill list, so name them to the user; `figure share` also gives a link.

## Decision

- **→ tier 0 (inline form)** — one explanation fits in a screen: the algorithm, a call path, a
  component boundary, a file's responsibility, or what a change does. Cheapest and clearest.
- **→ `d2`** — complex technical graphs: sequence / ER / class diagrams; dependency or
  call graphs with many nodes and edges (elk auto-layout handles the density, inline SVG
  tangles); diagrams that must be self-verifiable (d2 renders ASCII) or are the
  deliverable (committed `.svg`/`.png`/`.pdf`), not just one element in a throwaway page.
- **→ `figure`** — hand-drawn presentation figures: sketchy Excalidraw-style explainers,
  polished figures for a slide / report / deck.
- **→ impact graph** — the reader wants to *try* it: what breaks without this part, what slips with
  this task? Many nodes are fine here, the template lays them out ([impact-graph.md](impact-graph.md)).
- **→ inline** — the diagram is simple (a few nodes), *one element among many*, and the
  user wants a quick shareable page. Don't bounce trivial graphs to d2/figure.

## Pattern-aware tripwire

See [patterns.md](patterns.md): a pattern that is *at heart a dense technical graph* —
fan-in queue, trust boundary, long write-back loop — belongs in `d2` when the graph is
the point, not one panel among many. A pattern whose value is the *editorial sketch* —
stage framework as a deck figure, provenance trail — belongs in `figure`. If the real
content exceeds the pattern's complexity budget, that's the signal to hand it off.
[promptlib §10](promptlib.md) has the same routing as a per-pattern table.

## How to recommend

End the page with one line, e.g. *"This graph is complex — for a proper auto-laid-out
diagram, run `/skill:d2`; for a hand-drawn figure, `/skill:figure`."* Don't
over-recommend.
