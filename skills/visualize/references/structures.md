# Visualization structures

The catalogue of ways to lay out a set of things in one self-contained HTML page.
Pick ONE that fits the subject + intent. Don't combine structures unless the content
is genuinely two-sided (e.g. before/after comparison).

> **Before choosing a structure**, check [patterns.md](patterns.md). When behaviour,
> state, enforcement, or risk is the point (work queues up, a boundary is crossed, a
> loop feeds back, two things diverge), a *semantic pattern* owns the challenge and maps
> to one of these structures. Pattern first, then structure.

> **Before choosing a structure at all**, check [code-forms.md](code-forms.md). If the
> question is a single explanation — an algorithm, a call path, a component boundary, a
> file's responsibility, or what a change does — answer it inline and build no page.

## Choosing a structure

| Subject / intent | Structure |
|------------------|-----------|
| A set of distinct items, each with its own details | `cards` |
| Many items, quick scan, uniform | `overview-grid` |
| "Before vs after", "X vs Y", a change | `before-after` |
| A sequence of steps, a process, a roadmap | `timeline` |
| A curated list with rank/annotations | `list` |
| Dependencies, call graph, flow between things | `flow` |
| Consequences: "what breaks if…?" | view `impact` ([views.md](views.md)) |
| Parent/child, nesting, containment | `hierarchy` |
| Two or more options side by side | `comparison` |
| Multi-repo / multi-service orchestration, a platform, a fleet | `system-map` |

## Cards

Each item is a card with a title, a short body, and optional metadata (tags, numbers).
Best for heterogeneous items where each deserves its own space.

- Title row, then a few lines of body, then a metadata footer.
- Category goes as a **small dot in the category hue + plain muted text** in the footer —
  same hue as its legend entry; never colored pill badges (those read as AI-generated).
- Grid of cards (`grid-template-columns: repeat(auto-fill, minmax(280px, 1fr))`).
- **Default:** use `templates/cards.html` which is already the clean neutral house style.

## Overview grid

Uniform tiles, minimal text — best for "here's everything at a glance."
Each tile is a small labelled box. Hover can reveal a tooltip with one line.

## Before / after

Two columns side by side, usually with a change or delta between them.
The centrepiece of a "what would change" visualization.

- "Before" left, "After" right.
- Keep each column ~320px tall so they sit comfortably without scrolling.
- Use colour to highlight what *changed* (e.g. red = removed, emerald = added).

### Inside the columns — diagram vocabulary

The structure says *two columns*; it doesn't say what to draw in them. Borrow
vocabulary from the subject, drawn with hand-built divs + inline SVG (no framework).
Proven shapes (from mattpocock's improve-codebase-architecture report):

- **Cross-section (layered shallowness):** stack horizontal bands, one per layer a
  call/path passes through. Before: many thin bands each doing nothing. After: one
  thick band labelled with the consolidated responsibility.
- **Mass diagram (surface vs substance):** two rectangles per item — one for the
  exposed surface, one for the implementation behind it. Before: surface nearly as
  tall as the implementation. After: surface short, implementation tall (deep).
- **Collapse (many into one):** before: a tree of nested boxes. After: the same tree
  collapsed into one thick-bordered box, the formerly-internal parts shown faded
  inside it.

The rule that governs all of them: **if the diagram needs a paragraph to be
understood, redraw the diagram.** Prose never rescues a weak visual — and wins/bullets
inside a before/after name the gain in ≤6 words each ("tests hit one interface",
"pricing stops leaking"), not "easier to maintain".

## Timeline

A vertical or horizontal sequence of steps/phases, each with a label + one line.
Good for plans, roadmaps, processes, release notes.

- Vertical line with dots; each entry to the right.
- Add a "now" marker or phase grouping when it helps.

## List

A ranked or curated list, each row with a rank, a name, and an annotation.
Good for "top N", "recommendations", "the things, in order".

- Numbered rows, name in a medium weight, annotation in muted text.
- Optional: a reason column for recommendations.

## Flow

Graph-shaped relationships: dependencies, call graphs, sequences.
Use when the point is "X connects to Y connects to Z."

- If the graph is small and stable, hand-draw boxes + inline SVG arrows.
- If it's complex, Mermaid (see html-patterns.md) — but keep the page layout in inline CSS.

## Hierarchy

Nesting/containment: parent → child, tree, folder structure, org chart.
- Nested boxes with indentation, or a tree with connecting lines.
- Collapse interactions are a nice-to-have, not required — the page must render statically.
- **Big hierarchies (>30 nodes, unknown depth, exploratory use):** `markmap.html`
  instead — a static tree breaks down and interactivity (click-collapse, zoom) is the
  honest form. Threshold is a guide: an org chart with 8 nodes stays static; a document
  outline with 60 headings goes markmap.
- **For a repo/`tree` view:** use the *annotated tree* — indented rows with a name,
  one-line description, and colour-coded kind tag (skill/ext/docs/…). See
  [promptlib.md](promptlib.md) §8 for the full recipe and CSS.

## Comparison

Two or more options side by side, each with the same set of attributes.
- A table or aligned columns; rows are attributes, columns are options.
- Highlight the recommended option.

---

## System map

For a **multi-repo / multi-service / multi-machine platform** — an orchestrator with
sub-repos, a server fleet, a pipeline. A single flat tree undersells this; a *system map*
shows how the parts relate. Usually **several panels in one page**, each a different lens:

1. **Repo topology** — the metarepo box containing its sub-repos, each annotated with role
   (frontend/backend/lib/data) + deploy target.
2. **Pipeline / data flow** — the end-to-end flow as horizontal steps (upload → … → review).
3. **Fleet / topology** — the servers/machines and what runs where.
4. **Tree (top level)** — the orchestration skeleton (CLI, central config, sub-repos, docs).

Pick the panels that fit the platform — not all four always apply. See
[promptlib.md](promptlib.md) §9 for the full recipe and CSS.

---

## Anti-patterns

- **Kitchen sink** — don't cram every structure into one page. One strong structure.
- **Generic dashboard** — avoid corporate chrome, heavy borders, dense tables of numbers.
  Editorial and scannable instead.
- **Prose-heavy** — the visuals carry the meaning. Cut paragraphs to bullets.
- **External deps: default track stays inline.** The inline base works with zero
  network; CDN tracks (Mermaid for graphs, Tailwind for irregular layouts — see
  [html-patterns.md](html-patterns.md)) are opt-in per page. Content must stay readable
  when a CDN fails — colour and polish may drop, structure must not.
