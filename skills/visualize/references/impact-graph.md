# Impact graph — "what breaks if…?"

[`templates/impact-graph.html`](../templates/impact-graph.html): a dependency graph the reader
can switch parts off in. Filled: [`examples/impact-graph.html`](../examples/impact-graph.html).

**Use it** when the question is about consequences: an outage, a late task, a changed module.
**Use `d2`** when the graph is only looked at, or committed as a picture.

## Fill it

Copy the template. Change the header, `DATA`, `TEXT` and the footer; the `ENGINE` block lays out,
routes lines, simulates and ranks by itself.

- `columns` run left to right. The first holds what the reader cares about: it is counted and listed.
  Two to four columns, up to about 16 parts each.
- `needs`: stops without any of these. `oneOf`: works while one is left; an inner list means
  "all of these together". `uses`: loses one named feature, e.g. `{ throway: 'sharing' }`.
  If the feature takes more parts: `{ speech: ['transcripts', 'ffmpeg'] }`.
- Parts in any column may depend on each other, also in circles.
- `TEXT.one` / `TEXT.many` name the things ("server", "task"); translate `TEXT` for other languages.
- `presets`: three or four buttons, with the most surprising one first.

## Get it right

- Read every relation from code, config or the user. Is it `needs` or only a fallback? Check what
  the code does when the part is missing; a wrong solid line makes the whole page wrong.
- The headline is the finding. Open the page, read "Which single part hurts most?", then write it.
- The footer says where the relations come from and what was left out. If nothing was really
  switched off, don't claim it was tested.
- Click each preset once and compare the list with what you know.
