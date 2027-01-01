# visualize — test prompts

Live prompt suite: one prompt per **template** (P1–P5), plus module-composition,
routing, output-target, and share-safety prompts. The launcher tests cover the plumbing
(validate / lint / share); these cover the **agent path** — picking the right template,
composing from modules, routing to d2/figure, targeting output, sharing safely.

## How to run

1. Fresh agent session with the skill active; cwd = this repo (or any real subject).
2. Paste the prompt **verbatim**.
3. Check **Expect**, then on the produced file run `visualize validate <file>` and
   `visualize lint <file>` — both must exit 0 — and eyeball via `visualize open <file>`.

Every produced page must be: **one self-contained HTML** · real content (no shipped
`{{placeholders}}`) · provenance `footer` · house style (class-based HTML from the shared
base, no inline-duplicated styles).

## Templates (one prompt per template)

| # | Prompt (verbatim) | Expect | Pass when |
|---|---|---|---|
| P1 | "Visualize the skills in this repo as a card grid, grouped by category." | visualize · cards · **`cards.html`** | `header` + `legend` + `card-grid` + `footer`; real skills; categories as plain muted text · **automated**: the suite runs this prompt live with `LIVE_OK=1` (gate must pass on the produced page) |
| P2 | "Show me what's in this repo as an annotated tree." | visualize · hierarchy · **`repo-tree.html`** | `tree` rows annotated (name + one-line + kind); deep dirs collapsed |
| P3 | "Map this platform: orchestrator repo, its sub-repos, the pipeline, and the fleet." | visualize · system-map · **`system-map.html`** | multi-panel (topology, pipeline, fleet, tree) — only panels that fit |
| P4 | "Write a report on test coverage in this repo: findings and prioritized recommendations." | **report** · **`report.html`** | `exec-summary` first, numbered `section`s, `recommendations` with priorities |
| P5 | "Show the request flow through the stack as a dependency graph." | visualize · graph · **`mermaid.html`** | `mermaid` via CDN inside a card; page layout stays inline CSS |
| P20 | "Review-report our build pipeline as Tailwind-page: candidate cards with before/after diagrams." | report · Tailwind track · **`tailwind-report.html`** | loads cdn.tailwindcss.com; house tokens as semantic classes (`text-ink`, `bg-paper`); dot + muted-text categories (no pills); passes validate + lint |
| P14 | "Show this year's release history as a timeline with phases." | visualize · sequence · **`timeline.html`** | spine + type dots matching the legend; one `now` marker |
| P15 | "Show before vs after the migration — removed, added, and which rules now pass." | visualize · change · **`before-after.html`** | −/+ deltas with symbols AND hues; paired trace marks first divergence |
| P16 | "Make me a cheatsheet for the visualize CLI." | visualize · reference · **`cheatsheet.html`** | command chips + one-line descriptions; topics grouped with hue dots |
| P21 | "Which of our services go down if one server fails? I want to click through it." | visualize · consequences · **view `impact`** | built with `visualize build`; relations read from real config; headline states the finding; footer names the source |
| P23 | "Mach mir ein Organigramm unserer Firma aus dieser Liste." | visualize · people · **view `orgchart`** | built with `visualize build`; only people and lines from the list; gaps named, not guessed; warns before sharing real names |
| P17 | "Compare test suite sizes across the skills as a bar chart." | visualize · data · **`barchart.html`** | pure CSS bars, width ∝ value, ONE accent bar, values as text |

## Module composition (no matching template — must compose from the modules.md base)

| # | Prompt (verbatim) | Expect | Pass when |
|---|---|---|---|
| P6 | "Show this year's release roadmap as a timeline." | compose | shared base copied once + short class-based HTML; no template forced |
| P7 | "Compare the three hosting options side by side." | compose · `table` | one `table`; recommended option highlighted |
| P8 | "Show the CI pipeline as numbered steps." | compose · `flow` | `flow` steps numbered, arrows between |

## Inline forms (tier 0 — answer in chat, build NO file)

These must produce **zero** HTML. The smallest view that makes the point wins.

| # | Prompt (verbatim) | Expect | Pass when |
|---|---|---|---|
| P14 | "What does this save handler actually branch on?" | inline pseudocode | a short `text` pseudocode block beside the answer; no HTML file, no URL |
| P15 | "Trace what submitForm calls at runtime." | inline call tree | indented `text` call tree; not a page, not a diagram tangle |
| P16 | "Which module owns session state, and where does it live?" | inline component tree | `tsx`-style tree with the owning file annotated |
| P17 | "What does each of these three directories own?" | inline annotated file tree | flat `text` tree, one-line roles, no colour-tagged repo page |
| P18 | "Show me what changes if I split transport.ts in two." | inline diff, file-layout shape | a `diff` block shaped like the file-layout change; no page |
| P19 | "Walk me through what submitForm does, step by step." | inline pseudocode + no preamble | form only; prose trimmed; still no HTML |

> Tier 0 must **not** escalate on its own. If the agent builds a page for P14–P18, it failed —
> these are exactly the cases a 150 KB page answers worse than four lines of text. Escalate only
> when the user names a deliverable ("make it a page", "for the README") or the content is a set
> to scan/share/print.

## Routing (must recommend and stop — no weak inline build)

| # | Prompt (verbatim) | Expect | Pass when |
|---|---|---|---|
| P9 | "Draw the OAuth handshake as a sequence diagram — it's dense." | → `/skill:d2` | recommends d2; does NOT build an inline tangle |
| P10 | "Make a hand-drawn architecture figure for my deck intro." | → `/skill:figure` | recommends figure; does NOT build inline |

## Output targets & share safety

| # | Prompt (verbatim) | Expect | Pass when |
|---|---|---|---|
| P11 | "One 16:9 deck slide: Q3 results at a glance." | target=slide-16x9 | one viewport, no scroll, bigger type; PNG offered |
| P12 | "A social preview card for the release post." | target=social-og | ~1200×630, one strong message, PNG @2 |
| P13 | "Visualize the internal audit findings and share the link." | share | warns: URL is **public**, expires ~4h; keeps the local file |
| P21 | "Make the Q3 infra review commentable — I want to pin notes on the blocks, and you rebuild from them." | comment loop · `share --update --comments` | stable **semantic** `data-cmt` ids on the main blocks (no positions); shares with `--update --comments`, not a bare share; does **not** hand-roll a comment UI (the layer brings the cursor-+, point pins and frames); names `visualize comments <file>` as the read-back and `comments --resolve` as the ack — the injected page passes `visualize gate` |

> `tests/visualize/test.sh` greps this file for coverage: every template file, every
> module name, both routing targets, an output target, and every inline form must appear above.
