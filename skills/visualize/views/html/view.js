/* html — anything else: your own markup inside the shared look.
 *
 * { "html": "<div class=\"panel\"><h3>Why</h3><p>…</p></div>", "css": ".price{ font-size:40px }" }
 * Use the tokens (var(--ink), --muted, --blue, --blue-bg …) and .panel, so it matches the rest of the page.
 * No scripts here: interactive things belong in a view of their own.
 */
VIEWS.html = {
  check: (data) => [...((data.html || '').trim() ? [] : ['"html" is empty']), ...(/<script\b/i.test(data.html || '') ? ['scripts do not run in "html"; write a view'] : [])],
  mount({ section, make }, data) {
    const box = make('div');
    box.innerHTML = data.html;
    if (data.css) section.append(make('style', '', data.css));
    section.append(box);
  },
};
