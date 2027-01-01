/* orgchart — who reports to whom: an organigram that folds and always fits the screen.
 *
 * {
 *   "kinds": { "lead": ["gray", "Management"], "tech": ["blue", "Technology"] },
 *   "people": {
 *     "mara": { "name": "Mara Lind", "role": "Managing director", "kind": "lead" },
 *     "office": { "name": "Ben Roth", "role": "Assistant", "under": "mara", "staff": true },
 *     "tom": { "name": "Tom Berg", "role": "Head of technology", "under": "mara", "kind": "tech" },
 *     "dev": { "role": "Developer", "under": "tom", "open": true, "also": ["mara"] }
 *   }
 * }
 * people: exactly one has no "under" (the top). Departments work the same way: just a name.
 * kinds: what the colours mean (blue teal orange pink green gray); people without one take it from their boss.
 * staff: an assistant or advisory post beside the line. open: a vacant position. also: further bosses.
 * levels: how many levels start unfolded (default: all, or 3 with more than 40 people).
 */
VIEWS.orgchart = (() => {
  const COLOURS = ['blue', 'teal', 'orange', 'pink', 'green', 'gray'];
  const WORDS = {
    en: { below: (n) => `${n} below`, open: 'open position', also: 'also reports to', fold: 'Fold teams', unfold: 'Unfold all' },
    de: { below: (n) => `${n} darunter`, open: 'offene Stelle', also: 'berichtet auch an', fold: 'Teams einklappen', unfold: 'Alle ausklappen' },
  };

  function check(data) {
    const bad = [], { kinds = {}, people = {} } = data, ids = Object.keys(people);
    if (!ids.length) return ['no people'];
    for (const [k, v] of Object.entries(kinds)) if (!COLOURS.includes(v[0])) bad.push(`kind ${k}: unknown colour "${v[0]}" (${COLOURS.join(', ')})`);
    const tops = ids.filter((id) => !people[id].under);
    if (tops.length > 1) bad.push(`exactly one person may have no "under", found ${tops.length}: ${tops.join(', ')}`);
    for (const id of ids) {
      const p = people[id];
      if (!p.name && !(p.open && p.role)) bad.push(`person ${id}: no name (an open position needs "role" and "open")`);
      if (p.kind && !kinds[p.kind]) bad.push(`person ${id}: unknown kind "${p.kind}"`);
      for (const boss of [p.under, ...(p.also || [])]) if (boss && !people[boss]) bad.push(`person ${id}: unknown boss "${boss}"`);
      const seen = new Set();
      let at = id;
      while (people[at]?.under && !seen.has(at)) { seen.add(at); at = people[at].under; }
      if (at === id && seen.size) bad.push(`person ${id}: reports to themselves (${[...seen, id].join(' → ')})`);
    }
    return bad;
  }

  /** The tree below the top: every node with its staff, its team, its depth and how many are below. */
  function tree(data) {
    const { people } = data, under = {};
    for (const [id, p] of Object.entries(people)) (under[p.under || ''] ||= []).push(id);
    const node = (id, depth, kind) => {
      const own = people[id].kind || kind, kids = (under[id] || []).map((k) => node(k, depth + 1, own));
      return { id, depth, kind: own, kids, below: kids.reduce((n, k) => n + 1 + k.below, 0), staff: kids.filter((k) => people[k.id].staff), team: kids.filter((k) => !people[k.id].staff) };
    };
    return node(under[''][0], 0);
  }

  // From wide to narrow: whose team stands side by side? The rest is an indented list. The last always fits.
  // "tight" means narrower boxes.
  const SHAPES = [[() => true], [(n) => n.team.some((k) => k.kids.length)], [(n) => n.depth < 2 && n.team.some((k) => k.kids.length)], [(n) => n.depth < 1], [(n) => n.depth < 1, 'tight'], [() => false, 'list']];

  function mount({ section, head, make }, data, page) {
    const words = WORDS[page.lang] || WORDS.en, { people, kinds = {} } = data, top = tree(data), all = [];
    (function walk(n) { all.push(n); n.kids.forEach(walk); })(top);
    const levels = data.levels || (all.length > 40 ? 3 : Infinity), folded = new Set();
    const foldFrom = (depth) => all.forEach((n) => { if (n.kids.length && n.depth >= depth) folded.add(n.id); });
    foldFrom(levels - 1);
    const label = (id) => people[id].name || people[id].role;

    function card(n) {
      const p = people[n.id], box = make(n.kids.length ? 'button' : 'div', `card ${kinds[n.kind]?.[0] || 'gray'}${p.open ? ' open' : ''}`);
      box.append(make('b', '', label(n.id)));
      const second = p.open ? words.open : p.role;
      if (second) box.append(make('span', '', second));
      if (p.also?.length) box.append(make('span', 'also', `${words.also} ${p.also.map(label).join(', ')}`));
      if (n.kids.length) {
        box.type = 'button';
        box.dataset.id = n.id;
        box.append(make('span', 'below', words.below(n.below)));
        box.onclick = () => { if (!folded.delete(n.id)) folded.add(n.id); draw(n.id); };
      }
      return box;
    }

    function branch(n, wide) {
      const li = make('li'), list = (cls, nodes, side) => { const ul = make('ul', cls); ul.append(...nodes.map((k) => branch(k, side))); li.append(ul); };
      li.append(cards.get(n.id));
      if (!n.kids.length || folded.has(n.id)) return li;
      if (wide && n.team.length && wide(n)) {
        if (n.staff.length) list('staff', n.staff, null);
        list('row', n.team, wide);
      } else { li.className = 'down'; list('stack', [...n.staff, ...n.team], null); }
      return li;
    }

    const panel = make('div', 'panel'), chart = make('ul', 'chart');
    panel.append(chart);
    section.append(panel);
    const cards = new Map(all.map((n) => [n.id, card(n)])); // made once: a redraw only moves them
    let width = 0;
    function draw(focus) {
      for (const [id, box] of cards) if (box.dataset.id) box.setAttribute('aria-expanded', String(!folded.has(id)));
      for (const [shape, style = ''] of SHAPES) {
        chart.className = `chart ${style}`;
        chart.replaceChildren(branch(top, shape));
        if (chart.scrollWidth <= chart.clientWidth) break;
      }
      if (toggle) toggle.textContent = folded.size ? words.unfold : words.fold;
      if (focus) cards.get(focus).focus({ preventScroll: true });
    }

    let toggle;
    if (all.length > 8 && all.some((n) => n.depth > 1)) {
      toggle = make('button');
      toggle.type = 'button';
      toggle.onclick = () => { if (folded.size) folded.clear(); else foldFrom(1); draw(); };
      head.append(toggle);
    }
    const used = Object.entries(kinds).filter(([k]) => all.some((n) => n.kind === k));
    if (used.length > 1) {
      const legend = make('ul', 'kinds');
      for (const [, [colour, name]] of used) { const li = make('li', colour); li.append(make('i'), name); legend.append(li); }
      section.append(legend);
    }
    draw();
    new ResizeObserver(() => { if (panel.clientWidth && panel.clientWidth !== width) { width = panel.clientWidth; draw(); } }).observe(panel);
  }

  return { check, tree, mount };
})();
