/* impact — "what breaks if…?": a dependency graph whose parts can be switched off.
 *
 * {
 *   "columns": ["Skills", "On your computer", "Online"],
 *   "things": ["skill", "skills"],
 *   "parts": {
 *     "search": { "col": 0, "name": "Search", "needs": ["uv"], "oneOf": ["exa", ["ytdlp", "net"]], "uses": { "net": "sharing" } },
 *     "uv": { "col": 1 }, "ytdlp": { "col": 1 }, "exa": { "col": 2, "name": "Exa" }, "net": { "col": 2 }
 *   },
 *   "presets": [{ "label": "uv", "off": ["uv"] }, { "label": "the internet", "col": 2 }]
 * }
 * columns: left to right; the first holds what people care about, it is counted and listed.
 * needs: stops without any of these. oneOf: works while one is left (inner list = all of them together).
 * uses: loses one named feature; if that takes more parts: { "speech": ["transcripts", "ffmpeg"] }.
 */
VIEWS.impact = (() => {
  const WORDS = {
    en: {
      things: ['part', 'parts'], off: 'Switch off:', reset: 'Everything back on', allOn: 'Everything is on.',
      hurts: 'Which single part hurts most?', happens: 'What happens', nothing: 'Nothing else is affected.',
      state: { off: 'switched off', stops: 'stops', partly: 'works partly' }, and: ' and ',
      sum: (gone, s, p, [one, many]) => `Without ${gone}: ${s} ${s === 1 ? `${one} stops` : `${many} stop`}, ${p} ${p === 1 ? 'works' : 'work'} partly.`,
      rank: (s, p) => `${s} stop, ${p} partly`, needs: (n) => `needs ${n}`, none: (n) => `none of its ${n} options is left`,
      left: (k, n) => `${k} of ${n} options left`, loses: (f) => `loses ${f}`,
      solid: 'can’t work without it', dashed: 'one of several options, or only for one feature',
    },
    de: {
      things: ['Teil', 'Teile'], off: 'Ausschalten:', reset: 'Alles wieder an', allOn: 'Alles ist an.',
      hurts: 'Welcher Ausfall schadet am meisten?', happens: 'Was passiert', nothing: 'Sonst ist nichts betroffen.',
      state: { off: 'ausgeschaltet', stops: 'fällt aus', partly: 'läuft eingeschränkt' }, and: ' und ',
      sum: (gone, s, p, [one, many]) => `Ohne ${gone}: ${s} ${s === 1 ? `${one} fällt aus` : `${many} fallen aus`}, ${p} ${p === 1 ? 'läuft' : 'laufen'} eingeschränkt.`,
      rank: (s, p) => `${s} aus, ${p} eingeschränkt`, needs: (n) => `braucht ${n}`, none: (n) => `keine der ${n} Möglichkeiten ist übrig`,
      left: (k, n) => `${k} von ${n} Möglichkeiten übrig`, loses: (f) => `verliert: ${f}`,
      solid: 'geht nicht ohne', dashed: 'eine von mehreren Möglichkeiten oder nur für eine Funktion',
    },
  };
  const all = (x) => [].concat(x);

  function check(data) {
    const bad = [], { parts = {}, columns = [], presets = [] } = data;
    if (!Object.keys(parts).length) bad.push('no parts');
    for (const [id, p] of Object.entries(parts)) {
      if (!columns[p.col]) bad.push(`part ${id}: no column ${p.col}`);
      const uses = Object.entries(p.uses || {}).flatMap(([part, v]) => [part, ...all(v).slice(1)]);
      for (const ref of [...(p.needs || []), ...(p.oneOf || []).flat(), ...uses]) if (!parts[ref]) bad.push(`part ${id}: unknown part "${ref}"`);
    }
    for (const p of presets) for (const ref of p.off || []) if (!parts[ref]) bad.push(`preset ${p.label}: unknown part "${ref}"`);
    return bad;
  }

  /** Everything that needs no page: simulation, ranking, line-up of the columns. */
  function model(data, TEXT = WORDS.en) {
    const { parts } = data, IDS = Object.keys(parts);
    const name = (id) => parts[id].name || id;
    const needsOf = (id) => parts[id].needs || [];
    const optionsOf = (id) => (parts[id].oneOf || []).map(all);
    const usesOf = (id) => Object.entries(parts[id].uses || {}).map(([part, v]) => ({ part, lost: all(v)[0], takes: [part, ...all(v).slice(1)] }));

    // What still works with the parts in `off` gone. Starts with everything running and removes
    // whatever has lost something it needs until nothing changes, so circles are handled too.
    function simulate(off) {
      const up = new Set(IDS.filter((id) => !off.has(id)));
      const ok = (ids) => ids.every((id) => up.has(id));
      for (let changed = true; changed;) {
        changed = false;
        for (const id of up) {
          const options = optionsOf(id);
          if (ok(needsOf(id)) && (!options.length || options.some(ok))) continue;
          up.delete(id);
          changed = true;
        }
      }
      const out = {};
      for (const id of IDS) {
        const options = optionsOf(id), left = options.filter(ok).length, missing = needsOf(id).filter((n) => !up.has(n));
        if (off.has(id)) { out[id] = { state: 'off', why: [] }; continue; }
        if (!up.has(id)) { out[id] = { state: 'stops', why: missing.length ? missing.map((n) => TEXT.needs(name(n))) : [TEXT.none(options.length)] }; continue; }
        const lost = [...new Set(usesOf(id).filter((u) => !ok(u.takes)).map((u) => u.lost))], why = [];
        if (lost.length) why.push(TEXT.loses(lost.join(', ')));
        if (left < options.length) why.push(TEXT.left(left, options.length));
        out[id] = { state: why.length ? 'partly' : 'ok', why };
      }
      return out;
    }

    const MAIN = IDS.filter((id) => parts[id].col === 0);
    const count = (res, state) => MAIN.filter((id) => res[id].state === state).length;
    // Which single part outside the first column does the most damage.
    function ranking() {
      return IDS.filter((id) => parts[id].col !== 0)
        .map((id) => { const r = simulate(new Set([id])); return { id, stops: count(r, 'stops'), partly: count(r, 'partly') }; })
        .filter((r) => r.stops + r.partly > 0)
        .sort((a, b) => b.stops - a.stops || b.partly - a.partly);
    }

    // One line per pair of parts, drawn as its strongest relation.
    function edgesOf() {
      const found = new Map();
      const add = (a, b, kind) => { const k = JSON.stringify([a, b]); if (!found.has(k)) found.set(k, { a, b, kind }); };
      for (const id of IDS) {
        needsOf(id).forEach((n) => add(id, n, 'needs'));
        optionsOf(id).flat().forEach((n) => add(id, n, 'oneOf'));
        usesOf(id).forEach((u) => add(id, u.part, 'uses'));
      }
      return [...found.values()];
    }

    // Order every column so that lines cross little and stay short. Seeded: same data, same picture.
    function arrange(edges) {
      const cols = data.columns.map((_, c) => IDS.filter((id) => parts[id].col === c)), C = (id) => parts[id].col, y = {};
      const place = (col) => col.forEach((id, i) => { y[id] = (i + 0.5) / col.length; });
      cols.forEach(place);
      const cost = () => {
        const gaps = cols.map(() => []);
        let sum = 0;
        for (const { a, b } of edges) {
          const [l, r] = C(a) < C(b) ? [a, b] : [b, a], span = C(r) - C(l);
          sum += Math.abs(y[a] - y[b]) * (span ? 3 : 5);
          for (let i = 0; i < span; i++) gaps[C(l) + i].push([y[l] + (y[r] - y[l]) * i / span, y[l] + (y[r] - y[l]) * (i + 1) / span]);
        }
        for (const g of gaps) for (let i = 0; i < g.length; i++) for (let j = i + 1; j < g.length; j++) if ((g[i][0] - g[j][0]) * (g[i][1] - g[j][1]) < 0) sum++;
        return sum;
      };
      let seed = 7;
      const random = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 2 ** 32; };
      const rounds = Math.min(20000, Math.round(6e7 / (edges.length ** 2 + 1)));
      let now = cost(), best = now, kept = cols.map((c) => [...c]);
      for (let k = 0; k < rounds; k++) {
        const heat = 3 * (1 - k / rounds) + 0.02, col = cols[Math.floor(random() * cols.length)], before = [...col];
        const i = Math.floor(random() * col.length), j = Math.floor(random() * col.length);
        if (i === j) continue;
        if (random() < 0.5) [col[i], col[j]] = [col[j], col[i]]; else col.splice(j, 0, col.splice(i, 1)[0]);
        place(col);
        const next = cost();
        if (next <= now || random() < Math.exp((now - next) / heat)) {
          now = next;
          if (next < best) { best = next; kept = cols.map((c) => [...c]); }
        } else { col.splice(0, col.length, ...before); place(col); }
      }
      return kept;
    }
    return { IDS, name, simulate, count, ranking, edgesOf, arrange };
  }

  function mount({ section, make }, data, page) {
    const TEXT = WORDS[page.lang === 'de' ? 'de' : 'en'], { parts } = data, things = data.things || TEXT.things;
    const { IDS, name, simulate, count, ranking, edgesOf, arrange } = model(data, TEXT);
    const tryEl = make('div', 'try'), sumEl = make('p', 'sum'), controls = make('div', 'controls');
    const headsEl = make('div', 'heads'), graphEl = make('div', 'graph'), keyEl = make('div', 'key'), board = make('div', 'panel board');
    const startTitle = make('h3'), rankEl = make('ol', 'ranking'), startEl = make('div'), effectsTitle = make('h3'), hitEl = make('ul', 'hit'), effectsEl = make('div');
    const aside = make('aside'), lay = make('div', 'layout');
    sumEl.setAttribute('role', 'status');
    controls.append(tryEl, sumEl);
    graphEl.append(document.createElementNS('http://www.w3.org/2000/svg', 'svg'));
    graphEl.firstChild.setAttribute('aria-hidden', 'true');
    board.append(headsEl, graphEl, keyEl);
    startEl.append(startTitle, rankEl);
    effectsEl.append(effectsTitle, hitEl);
    aside.append(startEl, effectsEl);
    lay.append(board, aside);
    section.append(controls, lay);

    const graph = graphEl, svg = graph.querySelector('svg'), edges = edgesOf(), cols = arrange(edges), off = new Set(), box = {}, C = (id) => parts[id].col;
    const SVG = 'http://www.w3.org/2000/svg', last = cols.length - 1;
    section.style.setProperty('--cols', cols.length);
    section.style.setProperty('--rows', Math.max(...cols.map((c) => c.length)));
    data.columns.forEach((c) => headsEl.append(make('span', '', c)));

    cols.forEach((ids) => {
      const col = make('div');
      col.className = 'col';
      for (const id of ids) {
        const b = make('button');
        b.type = 'button';
        b.append(make('span', '', name(id)), make('small'));
        b.onclick = () => { if (!off.delete(id)) off.add(id); update(); };
        // mouse or keyboard only: after a tap the highlight would stay on
        b.onpointerenter = (ev) => { if (ev.pointerType === 'mouse') focusOn(id); };
        b.onfocus = () => { if (b.matches(':focus-visible')) focusOn(id); };
        b.onpointerleave = b.onblur = () => focusOn(null);
        col.append(b);
        box[id] = b;
      }
      graph.append(col);
    });
    for (const e of edges) { e.path = document.createElementNS(SVG, 'path'); e.path.setAttribute('class', e.kind); svg.append(e.path); }

    function focusOn(id) {
      graph.classList.toggle('dim', id !== null);
      for (const b of Object.values(box)) b.classList.remove('lit');
      for (const e of edges) {
        const on = e.a === id || e.b === id;
        e.path.classList.toggle('lit', on);
        if (on) { box[e.a].classList.add('lit'); box[e.b].classList.add('lit'); }
      }
      if (id !== null) box[id].classList.add('lit');
    }

    function draw() {
      const g = graph.getBoundingClientRect(), R = {};
      for (const id of IDS) {
        const r = box[id].getBoundingClientRect();
        R[id] = { l: r.left - g.left, r: r.right - g.left, t: r.top - g.top, b: r.bottom - g.top, y: (r.top + r.bottom) / 2 - g.top };
      }
      // spread the line ends along each box side so they do not pile up in one point
      const ends = new Map(), at = new Map();
      const end = (e, id, other, side) => { const k = side + id; if (!ends.has(k)) ends.set(k, { id, list: [] }); ends.get(k).list.push({ e, y: R[other].y }); };
      for (const e of edges) {
        const d = C(e.b) - C(e.a), loop = C(e.a) === 0 ? 'l' : 'r';
        end(e, e.a, e.b, d ? (d > 0 ? 'r' : 'l') : loop);
        end(e, e.b, e.a, d ? (d > 0 ? 'l' : 'r') : loop);
      }
      for (const { id, list } of ends.values()) {
        list.sort((p, q) => p.y - q.y);
        const step = Math.min(6, (R[id].b - R[id].t - 12) / list.length);
        list.forEach((x, i) => { if (!at.has(x.e)) at.set(x.e, {}); at.get(x.e)[id] = R[id].y + (i - (list.length - 1) / 2) * step; });
      }
      // longer lines pass between the boxes of the columns they cross
      const lanes = new Map(edges.map((e) => [e, []]));
      for (let c = 1; c < last; c++) {
        const ids = cols[c];
        if (!ids.length) continue;
        const gaps = [];
        for (let i = 0; i <= ids.length; i++) {
          const above = i ? R[ids[i - 1]].b : 0, below = i < ids.length ? R[ids[i]].t : g.height;
          gaps.push({ y: (above + below) / 2, room: below - above, use: [] });
        }
        for (const e of edges) {
          const [l, r] = C(e.a) < C(e.b) ? [e.a, e.b] : [e.b, e.a];
          if (!(C(l) < c && c < C(r))) continue;
          const want = R[l].y + (R[r].y - R[l].y) * (c - C(l)) / (C(r) - C(l)), price = (x) => Math.abs(x.y - want) + x.use.length * 5;
          gaps.reduce((p, q) => (price(q) < price(p) ? q : p)).use.push({ e, y: R[r].y });
        }
        for (const gap of gaps) {
          gap.use.sort((p, q) => p.y - q.y);
          const step = Math.min(3, (gap.room - 4) / gap.use.length);
          gap.use.forEach(({ e }, i) => lanes.get(e).push({ l: R[ids[0]].l, r: R[ids[0]].r, y: gap.y + (i - (gap.use.length - 1) / 2) * step }));
        }
      }
      const curve = (x1, y1, x2, y2) => `C${(x1 + x2) / 2},${y1} ${(x1 + x2) / 2},${y2} ${x2},${y2}`;
      for (const e of edges) {
        const [l, r] = C(e.a) <= C(e.b) ? [e.a, e.b] : [e.b, e.a], yl = at.get(e)[l], yr = at.get(e)[r];
        let d;
        if (C(l) === C(r)) {
          const left = C(l) === 0, x = left ? R[l].l : R[l].r, bend = left ? -Math.min(x, 12 + Math.abs(yl - yr) / 6) : 24;
          d = `M${x},${yl}C${x + bend},${yl} ${x + bend},${yr} ${x},${yr}`;
        } else {
          let x = R[l].r, y = yl;
          d = `M${x},${y}`;
          for (const lane of lanes.get(e)) { d += `${curve(x, y, lane.l, lane.y)}L${lane.r},${lane.y}`; x = lane.r; y = lane.y; }
          d += curve(x, y, R[r].l, yr);
        }
        e.path.setAttribute('d', d);
      }
    }

    const join = (a) => (a.length < 2 ? a.join('') : a.slice(0, -1).join(', ') + TEXT.and + a[a.length - 1]);
    function update() {
      const res = simulate(off), dead = (id) => res[id].state === 'off' || res[id].state === 'stops';
      for (const id of IDS) {
        const { state } = res[id];
        box[id].className = `n ${state}${box[id].classList.contains('lit') ? ' lit' : ''}`;
        box[id].setAttribute('aria-pressed', off.has(id));
        box[id].querySelector('small').textContent = TEXT.state[state] || '';
      }
      for (const e of edges) e.path.classList.toggle('cut', dead(e.b));
      // a preset that is fully off goes by its label instead of a long list
      const gone = new Set(off), labels = [];
      for (const p of presets) if (p.ids.length > 1 && p.ids.every((id) => gone.has(id))) { labels.push(p.label); p.ids.forEach((id) => gone.delete(id)); }
      sumEl.textContent = off.size ? TEXT.sum(join([...labels, ...[...gone].map(name)]), count(res, 'stops'), count(res, 'partly'), things) : TEXT.allOn;
      startEl.hidden = off.size > 0;
      effectsEl.hidden = off.size === 0;
      const order = cols[0].filter((id) => res[id].state === 'stops').concat(cols[0].filter((id) => res[id].state === 'partly'));
      hitEl.replaceChildren(...order.map((id) => {
        const li = make('li'), b = make('b', '', `${name(id)} ${TEXT.state[res[id].state]}`);
        b.className = res[id].state;
        li.append(b, make('span', '', res[id].why.join('; ')));
        return li;
      }));
      if (!order.length) hitEl.append(make('li', '', TEXT.nothing));
      draw();
    }
    const only = (ids) => { off.clear(); ids.forEach((id) => off.add(id)); focusOn(null); update(); };

    const presets = (data.presets || []).map((p) => ({ label: p.label, ids: p.off || IDS.filter((id) => C(id) === p.col) }));
    const button = (label, ids) => { const b = make('button', '', label); b.type = 'button'; b.onclick = () => only(ids); return b; };
    tryEl.append(make('span', '', TEXT.off), ...presets.map((p) => button(p.label, p.ids)), button(TEXT.reset, []));
    startTitle.textContent = TEXT.hurts;
    effectsTitle.textContent = TEXT.happens;
    rankEl.append(...ranking().slice(0, 9).map((r) => {
      const li = make('li'), b = button(name(r.id), [r.id]);
      b.append(make('span', '', TEXT.rank(r.stops, r.partly)));
      li.append(b);
      return li;
    }));
    for (const [kind, text] of [['needs', TEXT.solid], ['uses', TEXT.dashed]]) {
      const item = make('span'), line = document.createElementNS(SVG, 'svg'), p = document.createElementNS(SVG, 'path');
      p.setAttribute('class', kind);
      p.setAttribute('d', 'M0,2H30');
      line.setAttribute('aria-hidden', 'true');
      line.append(p);
      item.append(line, text);
      keyEl.append(item);
    }
    new ResizeObserver(() => { if (graph.clientWidth) draw(); }).observe(graph);
    update();
  }

  return { check, model, mount };
})();
