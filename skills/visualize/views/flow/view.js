/* flow — steps, branches and loops, laid out from a list; upright on phones, animated.
 *
 * {
 *   "kinds": { "work": ["blue", "Making the page"], "done": ["green", "Online"] },
 *   "steps": { "build": ["work", "Build", "one short detail"], "share": ["done", "Share", "uploaded"] },
 *   "lines": [["build", "share"], ["share", "build", "change it"]]
 * }
 * kinds: what the colours mean, two to four (blue teal orange pink green gray).
 * lines: from, to, optional label. A line that leads back is found and drawn as a loop.
 */
VIEWS.flow = (() => {
  const COLOURS = ['blue', 'teal', 'orange', 'pink', 'green', 'gray'];

  function check(data) {
    const bad = [], { kinds = {}, steps = {}, lines = [] } = data;
    if (!Object.keys(steps).length) bad.push('no steps');
    for (const [k, v] of Object.entries(kinds)) if (!COLOURS.includes(v[0])) bad.push(`kind ${k}: unknown colour "${v[0]}" (${COLOURS.join(', ')})`);
    for (const [id, s] of Object.entries(steps)) if (!kinds[s[0]]) bad.push(`step ${id}: unknown kind "${s[0]}"`);
    for (const l of lines) for (const id of l.slice(0, 2)) if (!steps[id]) bad.push(`line ${l[0]} → ${l[1]}: unknown step "${id}"`);
    return bad;
  }

  // Put every step in a rank (column, or row on phones), find the lines that lead back,
  // keep a free lane where a line skips ranks, and order each rank so lines cross little.
  function layout(flow) {
    const ids = Object.keys(flow.steps), out = new Map(ids.map((id) => [id, []])), state = {}, back = new Set();
    const lines = flow.lines.map(([from, to, label]) => ({ from, to, label }));
    for (const l of lines) out.get(l.from).push(l);
    const visit = (id) => {
      state[id] = 'open';
      for (const l of out.get(id)) { if (state[l.to] === 'open') back.add(l); else if (!state[l.to]) visit(l.to); }
      state[id] = 'done';
    };
    ids.forEach((id) => { if (!state[id]) visit(id); });
    const rank = Object.fromEntries(ids.map((id) => [id, 0]));
    for (let pass = 0; pass < ids.length; pass++) for (const l of lines) if (!back.has(l)) rank[l.to] = Math.max(rank[l.to], rank[l.from] + 1);
    const ranks = Array.from({ length: Math.max(...Object.values(rank)) + 1 }, () => []);
    ids.forEach((id) => ranks[rank[id]].push(id));
    const near = {}, link = (a, b) => { (near[a] ||= []).push(b); (near[b] ||= []).push(a); };
    lines.forEach((l, i) => {
      l.back = back.has(l);
      l.via = [];
      if (l.back) return;
      for (let r = rank[l.from] + 1; r < rank[l.to]; r++) { const v = `~${i}.${r}`; ranks[r].push(v); rank[v] = r; l.via.push(v); }
      const stops = [l.from, ...l.via, l.to];
      for (let k = 1; k < stops.length; k++) link(stops[k - 1], stops[k]);
    });
    const spot = (id) => { const r = ranks[rank[id]]; return (r.indexOf(id) + 0.5) / r.length; };
    for (let pass = 0; pass < 8; pass++) {
      const order = pass % 2 ? [...ranks.keys()].reverse() : [...ranks.keys()], side = pass % 2 ? 1 : -1;
      for (const r of order) {
        const want = new Map(ranks[r].map((id) => { const n = (near[id] || []).filter((o) => rank[o] === r + side); return [id, n.length ? n.reduce((s, o) => s + spot(o), 0) / n.length : spot(id)]; }));
        ranks[r] = [...ranks[r]].sort((a, b) => want.get(a) - want.get(b));
      }
    }
    return { ranks, rank, lines };
  }

  function mount({ section, head, make }, data, page) {
    const SVG = 'http://www.w3.org/2000/svg', calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
  const { ranks, rank, lines } = layout(data), colour = (id) => data.kinds[data.steps[id][0]][0];
  const panel = make('div', 'panel'), box = make('div', 'flow'), svg = document.createElementNS(SVG, 'svg'), el = {};
  svg.setAttribute('aria-hidden', 'true');
  box.append(svg);
  for (const ids of ranks) {
    const r = make('div', 'rank');
    for (const id of ids) {
      const e = el[id] = id[0] === '~' ? make('div', 'via') : make('div', `step ${colour(id)}`);
      if (id[0] !== '~') { e.append(make('b', '', data.steps[id][1])); if (data.steps[id][2]) e.append(make('span', '', data.steps[id][2])); }
      e.style.setProperty('--d', `${rank[id] * 260}ms`);
      r.append(e);
    }
    box.append(r);
  }
  panel.append(box);
  const kinds = make('ul', 'kinds');
  for (const k of new Set(Object.values(data.steps).map((s) => s[0]))) { const li = make('li', data.kinds[k][0]); li.append(make('i'), data.kinds[k][1]); kinds.append(li); }
  section.append(panel, kinds);

  const loops = lines.filter((l) => l.back), labels = lines.some((l) => l.label && !l.back);
  const gapWide = labels ? 104 : 52;
  let width = 0;
  function draw() {
    const room = box.clientWidth, down = room < ranks.length * 148 + (ranks.length - 1) * gapWide, lane = (i) => 30 + i * 30;
    box.classList.toggle('down', down);
    box.style.setProperty('--gap', `${down ? (labels ? 52 : 34) : gapWide}px`);
    box.style.paddingBottom = !down && loops.length ? `${lane(loops.length - 1) + 14}px` : '';
    box.style.paddingRight = down && loops.length ? `${lane(loops.length - 1) + 12}px` : '';
    svg.replaceChildren();
    box.querySelectorAll('.tag').forEach((t) => t.remove());
    const R = {};
    for (const id in el) { // offsets, not getBoundingClientRect: the steps may be moving
      const e = el[id], t = e.offsetTop + e.parentNode.offsetTop, l = e.offsetLeft + e.parentNode.offsetLeft, w = e.offsetWidth, h = e.offsetHeight;
      R[id] = { l, r: l + w, t, b: t + h, x: l + w / 2, y: t + h / 2 };
    }
    const real = Object.keys(data.steps).map((id) => R[id]), low = Math.max(...real.map((r) => r.b)), far = Math.max(...real.map((r) => r.r));
    // several lines at one side of a step share it evenly
    const share = (id, key, l) => {
      const along = down ? 'x' : 'y', size = down ? R[id].r - R[id].l : R[id].b - R[id].t;
      const mine = lines.filter((o) => !o.back && o[key] === id), next = (o) => R[key === 'from' ? o.via[0] || o.to : o.via[o.via.length - 1] || o.from][along];
      mine.sort((a, b) => next(a) - next(b));
      return R[id][along] + (mine.indexOf(l) - (mine.length - 1) / 2) * Math.min(18, (size - 24) / mine.length);
    };
    const shape = (cls, d, delay) => { const p = document.createElementNS(SVG, 'path'); p.setAttribute('class', cls); p.setAttribute('d', d); p.style.setProperty('--d', `${delay}ms`); svg.append(p); return p; };
    for (const l of lines) {
      const c = colour(l.from), delay = l.back ? ranks.length * 260 + 100 : rank[l.from] * 260 + 180, A = R[l.from], B = R[l.to];
      let d, tip, mid;
      if (l.back) {
        const i = loops.indexOf(l), q = 14;
        if (down) {
          const x = far + lane(i) - 4, y1 = A.y, y2 = B.y + (l.from === l.to ? 16 : 0);
          d = `M${A.r + 4},${y1}H${x - q}Q${x},${y1} ${x},${y1 - q}V${y2 + q}Q${x},${y2} ${x - q},${y2}H${B.r + 10}`;
          tip = [B.r + 3, y2, 'left']; mid = [x, (y1 + y2) / 2];
        } else {
          const y = low + lane(i), x1 = A.x, x2 = B.x - (l.from === l.to ? 30 : 0);
          d = `M${x1},${A.b + 4}V${y - q}Q${x1},${y} ${x1 - q},${y}H${x2 + q}Q${x2},${y} ${x2},${y - q}V${B.b + 10}`;
          tip = [x2, B.b + 3, 'up']; mid = [(x1 + x2) / 2, y];
        }
      } else {
        const p = [down ? [share(l.from, 'from', l), A.b + 4] : [A.r + 4, share(l.from, 'from', l)]];
        for (const v of l.via) p.push(...(down ? [[R[v].x, R[v].t], [R[v].x, R[v].b]] : [[R[v].l, R[v].y], [R[v].r, R[v].y]]));
        p.push(down ? [share(l.to, 'to', l), B.t - 10] : [B.l - 10, share(l.to, 'to', l)]);
        d = `M${p[0]}`;
        for (let k = 1; k < p.length; k++) {
          const [x1, y1] = p[k - 1], [x2, y2] = p[k];
          d += down ? `C${x1},${(y1 + y2) / 2} ${x2},${(y1 + y2) / 2} ${x2},${y2}` : `C${(x1 + x2) / 2},${y1} ${(x1 + x2) / 2},${y2} ${x2},${y2}`;
        }
        const e = p[p.length - 1];
        tip = down ? [e[0], e[1] + 7, 'down'] : [e[0] + 7, e[1], 'right'];
        mid = [(p[0][0] + p[1][0]) / 2, (p[0][1] + p[1][1]) / 2];
      }
      const edge = shape(`edge ${c}${l.back ? ' back' : ''}`, d, delay);
      if (!l.back) edge.setAttribute('pathLength', 1);
      const [x, y, dir] = tip, [ux, uy] = { right: [1, 0], left: [-1, 0], down: [0, 1], up: [0, -1] }[dir];
      shape(`tip ${c}`, `M${x},${y}L${x - ux * 10 - uy * 6},${y - uy * 10 - ux * 6}L${x - ux * 10 + uy * 6},${y - uy * 10 + ux * 6}Z`, delay + 320);
      if (l.label) {
        const t = make('span', `tag ${c}${l.back && down ? ' up' : ''}`, l.label);
        t.style.cssText = `left:${mid[0]}px;top:${mid[1]}px;--d:${delay + 250}ms`;
        box.append(t);
      }
      if (!calm) { // a dot travels along each line: which way, and that it keeps going
        const dot = document.createElementNS(SVG, 'circle'), go = document.createElementNS(SVG, 'animateMotion');
        dot.setAttribute('class', `dot ${c}`); dot.setAttribute('r', 4); dot.style.setProperty('--d', `${ranks.length * 260 + 500}ms`);
        go.setAttribute('path', d); go.setAttribute('dur', `${Math.max(1.6, edge.getTotalLength() / 70).toFixed(2)}s`); go.setAttribute('repeatCount', 'indefinite');
        dot.append(go); svg.append(dot);
      }
    }
  }
  const play = () => { box.classList.remove('play'); box.classList.add('ready'); void box.offsetWidth; box.classList.add('play'); };
  draw();
  if (!calm) {
    const again = make('button', '', page.lang === 'de' ? 'Noch einmal' : 'Play again');
    again.type = 'button';
    again.onclick = play;
    head.append(again);
    play();
  }
    new ResizeObserver(() => { if (panel.clientWidth && panel.clientWidth !== width) { width = panel.clientWidth; draw(); } }).observe(panel);
  }

  return { check, layout, mount };
})();
