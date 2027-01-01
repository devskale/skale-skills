# Curated UI/UX reference sites

The shipped list of example sites this skill grounds improvements in.
`improve-ux sites [<word>]` prints it together with your own sites and their
ratings, best first. Your own additions go to
`~/.local/share/skale-skills/improve-ux/sites.md`, so an update never touches them.

## Component galleries & libraries

| Site | Focus |
|------|-------|
| [beautifului.dev](https://beautifului.dev) | Crafted primitives for AI-native interfaces (verified 2026-09-12) |
| [beui.dev](https://beui.dev) | 109 animated React/Next.js components — Tailwind 4, Framer Motion, shadcn-distributed |
| [rareui.com](https://rareui.com) | Rare animated React components, one file each, shadcn-CLI installable |
| [ui.shadcn.com](https://ui.shadcn.com) | shadcn/ui — accessible React+Tailwind components, the default reference for shadcn stacks |
| [reui.io/components](https://reui.io/components) | Tailwind/React component registry, shadcn-style — free shadcn UI components (verified 2026-09-12) |
| [opensourceui.in](https://opensourceui.in) | Free MIT copy-paste library — 200+ production-ready React/Next.js components across 30 categories (audio, notifications, widgets, tables, socials, pricing, forms, mockups…), TypeScript + Tailwind v4, live previews + copy-to-clipboard source |
| [coss.com/ui](https://coss.com/ui) | Modern UI component library built on Base UI (verified 2026-09-12) |

## Craft, motion & taste

| Site | Focus |
|------|-------|
| [60fps.design](https://60fps.design/) | Animation inspiration clips for mobile & web apps (added 2026-09-12, web+X validated) |
| [lightswind.com](https://lightswind.com/components) | 100+ animated React components, Tailwind-based, blocks & templates (added 2026-09-12) |
| [motion.dev](https://motion.dev/ui) | Animated marketing sections from the Motion makers — skinnable via shadcn tokens (added 2026-09-12) |
| [www.hover.dev](https://www.hover.dev/) | Animated UI components & templates for React + TailwindCSS (added 2026-09-12) |
| [animate-ui.com](https://animate-ui.com/) | Free animated React + Tailwind components (Framer Motion), copy-paste (added 2026-09-12) |
| [transitions.dev](https://transitions.dev) | UI transitions for AI agents — examples with skill + refine tool (verified 2026-09-12) |
| [emilkowal.ski/ui/you-dont-need-animations](https://emilkowal.ski/ui/you-dont-need-animations) | Emil Kowalski: when motion helps and when it hurts. **Read before adding ANY animation.** |

## Audits & systems

| Site | Focus |
|------|-------|
| [designsystems.surf](https://designsystems.surf) | Design-system gallery + articles on what makes each system good (added 2026-09-12) |
| [designsystemsrepo.com](https://designsystemsrepo.com/design-systems/) | Directory of 100+ real design systems (Zendesk Garden, Yelp, Gympass Yoga…) with screenshots (added 2026-09-12) |
| [designsystemchecklist.com](https://designsystemchecklist.com) | Design-system audit checklist — great for structured reviews (verified 2026-09-12) |
| [ui-skills.com](https://ui-skills.com) | UI craft for design engineers — by ibelick (verified 2026-09-12) |

## Systems & real-world patterns

| Site | Focus |
|------|-------|
| [nngroup.com](https://www.nngroup.com/articles/) | Nielsen Norman Group: research-based articles on usability — charts, forms, navigation, bulk actions (verified 2027-01-02) |
| [clig.dev](https://clig.dev) | Command Line Interface Guidelines — output, help, errors, empty states for CLIs (verified 2027-01-02) |
| [lucide.dev](https://lucide.dev) | Consistent open-source icon set (verified 2027-01-02) |
| [pageflows.com](https://pageflows.com/) | User-flow recordings from top apps — onboarding, upgrade, empty states (added 2026-09-12, web+X validated) |
| [refero.design](https://refero.design/) | Searchable UI flows & patterns from real apps — strong mobbin alternative (added 2026-09-12, web+X validated) |
| [carbondesignsystem.com](https://carbondesignsystem.com/patterns/empty-states-pattern/) | IBM Carbon empty-states pattern — anatomy, types, in-depth alternatives (added 2026-09-12) |
| [m3.material.io](https://m3.material.io) | Material Design 3 — Google's open-source design system: tokens, components, motion, a11y |
| [mobbin.com](https://mobbin.com) | Real-world UI patterns from 1000+ apps & 200 sites — great for screens/empty states |
| [easings.net](https://easings.net) | Easing-function picker for natural motion curves |

## Inspiration galleries (real sites & screens)

| Site | Focus |
|------|-------|
| [www.awwwards.com](https://www.awwwards.com/) | Award-winning web design — the reference for polished, top-tier sites (added 2026-09-12, web+X validated) |
| [www.siteinspire.com](https://www.siteinspire.com/) | Curated web-design gallery, filterable by style, type, industry (added 2026-09-12, web+X validated) |
| [land-book.com](https://land-book.com/) | Landing-page gallery with category filters (added 2026-09-12, web+X validated) |
| [onepagelove.com](https://onepagelove.com/) | One-page website gallery — examples + templates (added 2026-09-12, web+X validated) |
| [muz.li](https://muz.li/) | Design trend & pattern roundups (websites, landing pages, motion) (added 2026-09-12, web+X validated) |
| [www.toools.design](https://www.toools.design/) | The mega-directory of 100+ design inspiration sites & tools (added 2026-09-12, web+X validated) |

## Agent-skill collections (grounding for the whole review)

| Source | Focus |
|--------|-------|
| [github.com/jakubkrehel/skills](https://github.com/jakubkrehel/skills) | Collection of agent skills for building great interfaces — UI (border radius, optical alignment, hit areas, animation), typography, colors/palettes/contrast, accessibility, layout, product writing, plus interface-review, break (state stress-test) & variant skills |

## Ratings protocol

`improve-ux rate <site>` after every run, for **every** site you opened:

- Add `--helped` **only if it produced a change you kept**. A site that gave
  nothing is rated without it. Rating only the hits makes the ranking useless.
- `--verified` once you have opened the site and the focus text is right;
  `--note "…"` for what it was good for.
- Order: the share of helpful uses, where many uses count for more than a
  single lucky one (9/9 before 1/1).
- A site that keeps failing to help: say so and suggest dropping it.

## Adding sites

`improve-ux add <url> "<one-line focus>" --group <heading>`. Open the site first
and write the focus from what you saw. `--group` takes a heading from this file
(part of it is enough) or a new one. To extend this shipped list, work in a
checkout of the repo and pass `--file skills/improve-ux/references/SITES.md`.
