---
disable-model-invocation: true
name: visualize
description: "Explain or present with the smallest view that makes the point — inline code forms or one self-contained HTML page with a shareable URL. Use when the user wants to visualize, compare, explain, or turn data/code into a page, diagram, or report, or wants one shared as a link."
license: MIT
compatibility: "python3 for the full gate suite; curl for share"
metadata:
  version: "1.19.0"
---

# visualize — one self-contained HTML for any set of things

Turns a request into **one HTML file** (content + layout inline, popular packages via CDN)
and gives the user a URL. Two modes: **Visualize** (a display of a set of things) and
**Report** (a structured document). `d2`/`figure` are manual-only — hand off to them, don't
build inline ([routing.md](references/routing.md)).

**Not every answer needs a page.** Pseudocode, a call tree, a component tree, or a
matched-shape diff often answers better and smaller ([code-forms.md](references/code-forms.md)).

## Workflow

1. **Understand** — does this need a page? If so, is it a *report* or a *visualize*? Then
   name the semantic pattern, then the structure. ([report.md](references/report.md) ·
   [patterns.md](references/patterns.md) · [structures.md](references/structures.md))
2. **Build** — first choice: describe the page as JSON and run `visualize build <page.json>`. The views
   (`flow`, `impact` "what breaks if…?", `mindmap`, `orgchart`, `mermaid`, `html`) bring layout, phone version and
   interaction; `visualize views <name>` prints a data format ([views.md](references/views.md)).
   By hand only if no view fits — start from the skin: copy `templates/skin.html`, pick a flavor via
   `<body data-skin="paper|swiss|terminal|blueprint">` (paper = Editorial-Default,
   swiss = Stats/Vergleiche, terminal = Infra/CLI, blueprint = Architektur) and build
   inside it (tokens, type scale, card/legend/table patterns are already right — never
   blank CSS). Animated workflow diagrams are opt-in from
   `templates/workflow-animated.html` ([animation.md](references/animation.md) —
   step-wave model; ends in the full static frame). Then set the output target, compose,
   and run `visualize gate [--json] <file>` — one command, all gates parallel (validate + slop +
   chartcheck + jscheck + boxcheck; exit 1 if any fails). Then `visualize look <file>` and **open its
   pictures**: no gate sees what a reader sees.
   ([output.md](references/output.md) · [modules.md](references/modules.md) ·
   [html-patterns.md](references/html-patterns.md))
3. **Deliver** — run `visualize share --update <file>` and answer with the link it prints
   (skale.dev/throway; run it again after changes → same link). "Share it" or "send me a link"
   means exactly this: don't ask where to. Local only (`visualize open`) if the user says so;
   ask first if the page shows something confidential. Limits, lifetimes and comments are the
   store's: read `https://skale.dev/throway/api`, don't assume. ([output.md](references/output.md) → Sharing)
4. **Comment loop** — viewers can comment on the shared page. Give the main blocks stable
   `data-cmt` ids, read back with `visualize comments <file>`, rebuild, `share --update`,
   `comments --resolve`. ([output.md](references/output.md) → Comments)

## Design principles

- **Visual first** — diagrams and layout carry the meaning; prose is sparse.
- **Scannable** — generous whitespace, neutral ink on warm paper, clear hierarchy.
- **Color is structure, not decoration** — category hues + `--ok/--warn/--bad` severity carry meaning.
- **Honest about scope** — if the user named a subset, visualize exactly that.
- **Be creative about the form** — templates are a floor, not a cage; pick the structure that reveals the mechanism.

## Hard style bans (the slop gate fails shares on these — don't generate them)

1. **No colored card accents — any edge, any side.** No `border-left/top/right/bottom:
   Npx solid <hue>` on cards/panels/callouts (inline or in CSS). This regenerates constantly
   because it *feels* like category structure — it is not. A card is a bordered box on
   paper; its category lives in the CONTENT: label text, small dot, severity hue on the
   value. Exception: neutral `--line` connectors that draw structure (timeline spine,
   tree guides).
2. **No violet/indigo fills** (`#5a4a8a`- to `#6366f1`-family backgrounds on buttons,
   badges, chips — muted counts too). Pick another hue for categories.
3. **No large colored circle badges** (≥20px `border-radius:50%` + colored background).
   Small dots (≤10px) and pill capsules are fine — pills are a taste call, the gate
   reports them as info only.

These cover what the gate flags as hardslop. Everything else the linter says
([promptlib.md §6 anti-patterns](references/promptlib.md)) is guidance, not gate.

Category color still carries meaning (e.g. a per-service hue on an infra page): keep it
as dot + label + value hue, and pick a flavor that gives it a home (`terminal` for
infra, `blueprint` for architecture). Fixing hardslop means moving hue to content —
never deleting the category distinction.

## Install

Ships in the **skale-skills** pi package — `pi install git:github.com/devskale/skale-skills`.
For a global `visualize` command, run this skill's `./install.sh` (Linux/macOS) or
`install.bat` (Windows).

## References

- **Decide:** [routing.md](references/routing.md) (d2/figure vs. inline) · [code-forms.md](references/code-forms.md) (smallest view first)
- **Examples:** [examples/pele-gallery.html](examples/pele-gallery.html) — six Mermaid types rendered by pele, house-themed (filled, real content) · page descriptions: [flow](examples/flow.json), [impact](examples/impact.json), [organigram](examples/orgchart.json), [mermaid](examples/mermaid.json)
- **Design:** [structures.md](references/structures.md) (intents → stacks) · [patterns.md](references/patterns.md) (semantic patterns) · [modules.md](references/modules.md) (page modules) · [report.md](references/report.md) (report mode)
- **Architektur:** [architecture-log.md](dev/architecture-log.md) — Review-Kandidaten, Entscheidungen, Verworfenes (dauerhafte Spur; Maintainer-Log in `dev/`)
- **Polish:** [promptlib.md](references/promptlib.md) (design moves) · [inspirations.md](references/inspirations.md) (visual references) · [animation.md](references/animation.md) (step-wave workflows, opt-in)
- **Output:** [output.md](references/output.md) (targets, share/update, comment loop) · [scaffolds.md](references/scaffolds.md) (template anatomy) · [html-patterns.md](references/html-patterns.md) (scaffold) · [chart-integrity.md](references/chart-integrity.md) (charts)
