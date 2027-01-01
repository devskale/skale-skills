# figure/

Hand-drawn-style architecture figures from a small spec. Start with `SKILL.md`.

- **`build/`** — the compositor: write a spec, get a consistent SVG + PNG. Field reference
  and build details in `build/README.md`.
- **`assets/`** — reusable icons (`icons/`), images (`images/`) and the house font
  (`fonts/`). Reuse before redrawing; see `assets/README.md`.
- **`styleguide/STYLE.md`** — the house style.
- **`diagrams/`** — example specs (`*.fig.mjs`), each with a committed `.svg` + `.png`.
- **`LICENSING.md`** — **read this.** Everything published must be usable **without
  attribution** (self-made / CC0 / OFL). No vendor logos.

```bash
./install.sh                     # once: puts `figure` into ~/.local/bin
figure path/to/my-fig.fig.mjs
figure share path/to/my-fig.fig.mjs    # upload, print the link
```

Needs Node 18+, no npm packages. PNG output needs `rsvg-convert` (`brew install librsvg`).
