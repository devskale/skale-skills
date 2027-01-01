// Edge routing: right-angled polylines that keep clear of boxes, of each other, and of text.
//
// Straight arrows win wherever two boxes face each other with nothing in between. All other
// edges run through a shortest-path search over a sparse grid of lanes (beside boxes and in
// the middle of gaps), where bends, crossings and shared lines cost extra. Deterministic:
// the same spec always gives the same routes.

const STUB = 26;        // px an arrow travels straight out of / into a box before it may turn
const CLEAR = 12;       // px kept between a line and boxes it does not belong to
const LANE = 18;        // spacing of parallel lanes in one gap
const PORT = 24;        // spacing of several arrows on one box side
const INSET = 16;       // ports stay this far from box corners
const EDGE = 16;        // no lanes closer to the top/left canvas edge
const BEND = 70, CROSS = 150, SHARED = 8, SIDE = 40;   // search costs, in px of detour

const NORMAL = { top: [0, -1], right: [1, 0], bottom: [0, 1], left: [-1, 0] };
export const SIDES = Object.keys(NORMAL);
const OPPOSITE = { top: 'bottom', bottom: 'top', left: 'right', right: 'left' };

// Does segment p→q pass through the interior of box b, shrunk by m? (Liang–Barsky clipping)
export function segmentHitsBox([px, py], [qx, qy], b, m) {
  let t0 = 0, t1 = 1;
  for (const [p, d, lo, hi] of [[px, qx - px, b.x + m, b.x + b.w - m], [py, qy - py, b.y + m, b.y + b.h - m]]) {
    if (d === 0) { if (p <= lo || p >= hi) return false; continue; }
    const a = (lo - p) / d, c = (hi - p) / d;
    t0 = Math.max(t0, Math.min(a, c)); t1 = Math.min(t1, Math.max(a, c));
  }
  return t0 < t1;
}

export const segments = (pts) => pts.slice(1).map((q, i) => [pts[i], q]);

export function anchor(b, side) {
  const [nx, ny] = NORMAL[side];
  return [b.cx + (nx * b.w) / 2, b.cy + (ny * b.h) / 2];
}

export function autoSides(a, b) {
  const dx = b.cx - a.cx, dy = b.cy - a.cy;
  if (Math.abs(dx) >= Math.abs(dy)) return dx >= 0 ? ['right', 'left'] : ['left', 'right'];
  return dy >= 0 ? ['bottom', 'top'] : ['top', 'bottom'];
}

// px over which two axis-parallel segments run on top of each other (closer than `near`)
function sharedLength([a, b], [c, d], near) {
  const v = a[0] === b[0];
  if (v !== (c[0] === d[0]) || (!v && c[1] !== d[1])) return 0;
  const across = v ? 0 : 1, along = 1 - across;
  if (Math.abs(a[across] - c[across]) >= near) return 0;
  return Math.max(0, Math.min(Math.max(a[along], b[along]), Math.max(c[along], d[along]))
    - Math.max(Math.min(a[along], b[along]), Math.min(c[along], d[along])));
}

// does move p→q cross segment c→d at right angles? (q counts, p does not: no double count)
function crosses(p, q, [c, d]) {
  const v = p[0] === q[0], i = v ? 0 : 1, j = 1 - i;
  if (v === (c[0] === d[0])) return false;
  const at = c[j];
  return p[i] > Math.min(c[i], d[i]) && p[i] < Math.max(c[i], d[i])
    && (q[j] > p[j] ? at > p[j] && at <= q[j] : at < p[j] && at >= q[j]);
}

// A straight arrow between facing sides, if there is one that is free.
function straight(e, A, B, obstacles, used) {
  const first = autoSides(A, B);
  const second = first[0] === 'left' || first[0] === 'right'
    ? (B.cy >= A.cy ? ['bottom', 'top'] : ['top', 'bottom'])
    : (B.cx >= A.cx ? ['right', 'left'] : ['left', 'right']);
  for (const [sa, sb] of [first, second]) {
    if ((e.fromSide && e.fromSide !== sa) || (e.toSide && e.toSide !== sb)) continue;
    const horizontal = NORMAL[sa][0] !== 0;
    const [k, size, c] = horizontal ? ['y', 'h', 'cy'] : ['x', 'w', 'cx'];
    const a = anchor(A, sa), b = anchor(B, sb);
    const facing = horizontal ? (b[0] - a[0]) * NORMAL[sa][0] : (b[1] - a[1]) * NORMAL[sa][1];
    const lo = Math.max(A[k], B[k]) + INSET, hi = Math.min(A[k] + A[size], B[k] + B[size]) - INSET;
    if (facing <= 0 || lo > hi) continue;
    const small = A[size] <= B[size] ? A[c] : B[c];
    const mid = small >= lo && small <= hi ? small : (lo + hi) / 2;
    for (const off of [0, PORT, -PORT, 2 * PORT, -2 * PORT]) {
      const at = mid + off;
      if (at < lo || at > hi) continue;
      const pts = horizontal ? [[a[0], at], [b[0], at]] : [[at, a[1]], [at, b[1]]];
      if (obstacles.some((o) => o !== A && o !== B && segmentHitsBox(...pts, o, -CLEAR))) continue;
      if (used.some((s) => sharedLength(pts, s, PORT - 4) > 0)) continue;
      return pts;
    }
  }
  return null;
}

// Ports on one side of a box: centre first, then outwards, plus the point level with `other`.
function ports(b, side, other) {
  const [nx] = NORMAL[side], horizontal = nx !== 0;
  const c = horizontal ? b.cy : b.cx, half = (horizontal ? b.h : b.w) / 2 - INSET;
  const [ax, ay] = anchor(b, side);
  const level = (horizontal ? other.cy : other.cx) - c;
  return [...new Set([0, PORT, -PORT, 2 * PORT, -2 * PORT, level])]
    .filter((o) => o === 0 || Math.abs(o) <= half)
    .map((o) => {
      const at = horizontal ? [ax, c + o] : [c + o, ay];
      return { side, at, stub: [at[0] + NORMAL[side][0] * STUB, at[1] + NORMAL[side][1] * STUB], cost: Math.abs(o) * 1.5 };
    });
}

// Lanes along one axis: beside every box and through the middle of every gap.
function lanes(obstacles, k, size) {
  const out = new Set();
  const spans = obstacles.map((o) => [o[k], o[k] + o[size]]).sort((p, q) => p[0] - q[0]);
  let end = -Infinity;
  for (const [lo, hi] of spans) {
    if (lo > end && end > -Infinity) for (const d of [0, LANE, -LANE]) out.add((lo + end) / 2 + d);
    end = Math.max(end, hi);
    for (const d of [STUB, STUB + LANE]) { out.add(lo - d); out.add(hi + d); }
  }
  return [...out].filter((v) => v >= EDGE);
}

// Minimal binary heap of [priority, value].
class Heap {
  #a = [];
  get size() { return this.#a.length; }
  push(item) {
    const a = this.#a; let i = a.push(item) - 1;
    while (i > 0) {
      const p = (i - 1) >> 1;
      if (a[p][0] <= a[i][0]) break;
      [a[p], a[i]] = [a[i], a[p]]; i = p;
    }
  }
  pop() {
    const a = this.#a, top = a[0], last = a.pop();
    if (a.length) {
      a[0] = last;
      for (let i = 0; ;) {
        let c = 2 * i + 1;
        if (c >= a.length) break;
        if (c + 1 < a.length && a[c + 1][0] < a[c][0]) c++;
        if (a[i][0] <= a[c][0]) break;
        [a[c], a[i]] = [a[i], a[c]]; i = c;
      }
    }
    return top;
  }
}

function search(e, A, B, obstacles, used, borders) {
  const auto = A === B ? ['right', 'top'] : autoSides(A, B);
  const pick = (given, preferred, b, other) => (given ? [given] : A === B ? [preferred] : SIDES)
    .flatMap((s) => ports(b, s, other).map((p) => ({ ...p, cost: p.cost + (s === preferred ? 0 : SIDE) })))
    .filter((p) => !obstacles.some((o) => o !== b && segmentHitsBox(p.at, p.stub, o, -CLEAR + 1)));
  const starts = pick(e.fromSide, auto[0], A, B), goals = pick(e.toSide, auto[1], B, A);

  const axis = (i, k, size) => [...new Set([...lanes(obstacles, k, size), ...[...starts, ...goals].map((p) => p.stub[i])])].sort((p, q) => p - q);
  const xs = axis(0, 'x', 'w'), ys = axis(1, 'y', 'h');
  const xi = new Map(xs.map((v, i) => [v, i])), yi = new Map(ys.map((v, i) => [v, i]));
  const DIRS = [[0, -1], [1, 0], [0, 1], [-1, 0]];                  // same order as SIDES
  const id = (i, j, d) => (i * ys.length + j) * 4 + d;

  const moveCost = (p, q) => {
    let c = Math.abs(q[0] - p[0]) + Math.abs(q[1] - p[1]);
    for (const s of used) {
      if (crosses(p, q, s)) c += CROSS;
      c += sharedLength([p, q], s, LANE - 4) * SHARED;
    }
    for (const s of borders) c += sharedLength([p, q], s, 8) * SHARED;
    return c;
  };
  const free = (p, q) => !obstacles.some((o) => segmentHitsBox(p, q, o, -CLEAR));

  const dist = new Map(), prev = new Map(), heap = new Heap(), startOf = new Map(), goalAt = new Map();
  for (const p of starts) {
    const s = id(xi.get(p.stub[0]), yi.get(p.stub[1]), SIDES.indexOf(p.side));
    const c = p.cost + moveCost(p.at, p.stub);
    if (c < (dist.get(s) ?? Infinity)) { dist.set(s, c); startOf.set(s, p); heap.push([c, s]); }
  }
  for (const p of goals) {
    const s = id(xi.get(p.stub[0]), yi.get(p.stub[1]), 0) >> 2;
    goalAt.set(s, [...(goalAt.get(s) ?? []), p]);
  }

  let best = null;
  while (heap.size) {
    const [c, s] = heap.pop();
    if (best && c >= best.cost) break;
    if (c > dist.get(s)) continue;
    const d = s & 3, cell = s >> 2, i = Math.floor(cell / ys.length), j = cell % ys.length;
    const here = [xs[i], ys[j]];
    for (const g of goalAt.get(cell) ?? []) {
      const inward = SIDES.indexOf(OPPOSITE[g.side]);
      if (((d + 2) & 3) === inward) continue;                        // no U-turn into the box
      const total = c + g.cost + moveCost(here, g.at) + (d === inward ? 0 : BEND);
      if (!best || total < best.cost) best = { cost: total, state: s, goal: g };
    }
    DIRS.forEach(([dx, dy], nd) => {
      if (((d + 2) & 3) === nd) return;
      const ni = i + dx, nj = j + dy;
      if (ni < 0 || nj < 0 || ni >= xs.length || nj >= ys.length) return;
      const there = [xs[ni], ys[nj]];
      if (!free(here, there)) return;
      const n = id(ni, nj, nd), nc = c + moveCost(here, there) + (nd === d ? 0 : BEND);
      if (nc < (dist.get(n) ?? Infinity)) { dist.set(n, nc); prev.set(n, s); startOf.delete(n); heap.push([nc, n]); }
    });
  }
  if (!best) return null;

  const pts = [best.goal.at];
  let s = best.state;
  for (; ; s = prev.get(s)) {
    const cell = s >> 2;
    pts.push([xs[Math.floor(cell / ys.length)], ys[cell % ys.length]]);
    if (startOf.has(s)) break;
  }
  pts.push(startOf.get(s).at);
  pts.reverse();
  return pts.filter((p, i) => i === 0 || i === pts.length - 1       // drop points on a straight run
    || !((pts[i - 1][0] === p[0] && p[0] === pts[i + 1][0]) || (pts[i - 1][1] === p[1] && p[1] === pts[i + 1][1])));
}

// Resolve every edge to a polyline.
//   ends      id → box, for nodes and groups
//   obstacles (edge) → boxes its line must keep clear of
//   borders   group outlines: may be crossed, should not be traced
export function routeEdges(edges, ends, obstacles, borders) {
  const routes = new Array(edges.length), used = [];
  const take = (i, pts) => { routes[i] = pts; used.push(...segments(pts)); };
  const direct = (e) => {
    const [a, b] = autoSides(ends[e.from], ends[e.to]);
    return [anchor(ends[e.from], e.fromSide ?? a), anchor(ends[e.to], e.toSide ?? b)];
  };
  edges.forEach((e, i) => {
    if (e.path) take(i, e.path.slice());
    else if (e.route === 'straight') take(i, direct(e));
  });
  edges.forEach((e, i) => {
    if (routes[i] || e.from === e.to) return;
    const pts = straight(e, ends[e.from], ends[e.to], obstacles(e), used);
    if (pts) take(i, pts);
  });
  edges.forEach((e, i) => {
    if (!routes[i]) take(i, search(e, ends[e.from], ends[e.to], obstacles(e), used, borders) ?? direct(e));
  });
  return routes;
}
