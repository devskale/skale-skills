# Views — describe the page, let `visualize build` make it

Write a page description (JSON), build it, look at it:

```bash
visualize views                 # the views; `visualize views flow` prints one data format
visualize build page.json       # → page.html (one file; mistakes are listed, nothing half-built)
visualize look page.html        # hidden Chrome, desktop + phone, buttons pressed, pictures saved
```

```json
{ "title": "How a page gets made", "lead": "One or two sentences.", "source": "Source: [repo](https://…), date.",
  "theme": "light", "lang": "en",
  "blocks": [{ "view": "flow", "title": "From request to link", "text": "One sentence.", "kinds": {}, "steps": {}, "lines": [] }] }
```

`theme`: light, dark or auto (follows the reader's device). `lang`: `de` switches the built-in words.
`"half": true` puts two blocks side by side. Filled: [flow.json](../examples/flow.json) ·
[impact.json](../examples/impact.json) · [orgchart.json](../examples/orgchart.json) ·
[mermaid.json](../examples/mermaid.json).

## Which view answers the question?

| The reader asks | View |
|---|---|
| What happens, in which order, and where does it loop? | `flow` |
| What breaks if this is gone? What slips if this is late? | `impact` |
| What belongs to what? | `mindmap` |
| Who reports to whom? Who leads which team? | `orgchart` (organigram) |
| Who talks to whom, what ran when, how do the shares compare? | `mermaid` (sequence, gantt, git, pie) |
| Anything else: cards, comparison, table, text | `html` (your markup, same look) |

One page, one question. Combine views when they answer parts of it.

## impact: get the relations right

- Read every relation from code, config or the user. Is it `needs`, or only a fallback? Check what
  happens when the part is missing; one wrong `needs` makes the whole page wrong.
- The headline is the finding: build, read "Which single part hurts most?", then write the title.
- `source` says where the relations come from and what was left out. Don't claim it was tested
  if nothing was really switched off.

## orgchart: people need care

- Take names, roles and lines from the user or a file they gave you; never guess who leads whom. Ask about gaps,
  or leave them out and say so in `source`. A vacant post is `"open": true`, not an invented name.
- A shared page is public to everyone with the link. Real names: say so before the first share, offer roles only.
- List people in the order they should stand. Over 40 people it starts with three levels; `levels` changes that.

## look: what it can and cannot tell

It reports errors, files that did not load, text that is cut off, overlapping or outside the drawing,
sideways scrolling, and buttons that cause errors. Exit 1 = problems, 3 = could not look (no Chrome).
It cannot tell whether the page is good: **open the pictures it lists** and judge them yourself.
It starts its own Chrome with an empty profile and closes only that one.

## Add a view

A view is a folder in `views/`: `view.js` sets `VIEWS.<name> = { check(data), mount(block, data, page) }` and starts
with a comment that names it and shows its data; `view.css` scopes every rule with `.v-<name>` and uses the tokens
from `views/theme.css`. Touch the page only inside `mount`, so the builder and the tests can load it.
Nothing else has to be registered. Add a test to `tests/visualize/views.mjs`.
