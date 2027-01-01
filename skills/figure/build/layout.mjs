// layout(spec) — the resolved-geometry seam.
//
// Turns a declarative figure spec into a pure-data model of WHERE everything is:
// resolved node boxes, edge polylines, and the positions + halo dims of every label /
// badge / branch. Both consumers of a figure — composeSVG (model → SVG) and review_figure
// (model → bounds/collisions) — read THIS, so geometry has one home and they can never
// disagree.
//
// The model is additive: a new overlay kind is a new optional field, not a rewrite.
//
// Text extents come from textBox: real Patrick Hand glyph widths, one home for both consumers.

import { textWidth } from './font-metrics.mjs';
import { placeNodes, usesGrid } from './grid.mjs';
import { routeEdges, segmentHitsBox, segments } from './route.mjs';

// resolved box: { x, y, w, h, cx, cy }
function boxOf(n) {
  const w = n.w ?? 150, h = n.h ?? 150;
  return { x: n.x, y: n.y, w, h, cx: n.x + w / 2, cy: n.y + h / 2 };
}

// A grouping frame drawn around other nodes: no content of its own, or explicitly unfilled.
export const isContainer = (n) => n.fill === 'none' || (!n.icon && !n.label);

// cumulative segment lengths of a polyline: { segs:[], total } — shared by pointAlong
// and segDirAt so the length walk lives in one place.
function segLengths(pts) {
  const segs = [];
  let total = 0;
  for (let i = 1; i < pts.length; i++) {
    const d = Math.hypot(pts[i][0] - pts[i - 1][0], pts[i][1] - pts[i - 1][1]);
    segs.push(d); total += d;
  }
  return { segs, total };
}

// point at fraction t along a polyline
function pointAlong(pts, t) {
  const { segs, total } = segLengths(pts);
  let target = t * total;
  for (let i = 0; i < segs.length; i++) {
    if (target <= segs[i] || i === segs.length - 1) {
      const f = segs[i] ? target / segs[i] : 0;
      return [pts[i][0] + (pts[i + 1][0] - pts[i][0]) * f,
              pts[i][1] + (pts[i + 1][1] - pts[i][1]) * f];
    }
    target -= segs[i];
  }
  return pts[pts.length - 1];
}

// unit direction of the path at fraction t
function segDirAt(pts, t) {
  const { segs, total } = segLengths(pts);
  if (!total) return [1, 0];
  let target = t * total;
  for (let i = 0; i < segs.length; i++) {
    if (target <= segs[i] || i === segs.length - 1) {
      const dx = pts[i + 1][0] - pts[i][0], dy = pts[i + 1][1] - pts[i][1];
      const L = Math.hypot(dx, dy) || 1;
      return [dx / L, dy / L];
    }
    target -= segs[i];
  }
  return [1, 0];
}

// upward-ish unit normal at t, so labels sit clear of the line
function normalAt(pts, t) {
  const [ux, uy] = segDirAt(pts, t);
  let nx = -uy, ny = ux;
  if (ny > 0) { nx = -nx; ny = -ny; }   // prefer pointing up
  return [nx, ny];
}

// SHARED halo dims for a label — the single width model both compose and review use.
// halfW/halfH are half-extents so a consumer forms the rect as pos ± half.
// Padding: 6px left/right, 3px top/bottom.
export function textBox(text, size) {
  const lines = String(text).split('\n');
  return {
    halfW: (textWidth(text, size) + 12) / 2,
    halfH: (lines.length * size * 1.05 + 6) / 2,
  };
}

// Break `text` into the fewest lines that fit `width`, as evenly as possible. Breaks the
// author made stay; a single word is never split.
function wrap(text, size, width) {
  const fill = (words, max) => words.reduce((lines, w) => {
    const joined = lines.length ? `${lines.at(-1)} ${w}` : w;
    if (lines.length && textWidth(joined, size) <= max) lines[lines.length - 1] = joined;
    else lines.push(w);
    return lines;
  }, []);
  return String(text).split('\n').map((line) => {
    if (textWidth(line, size) <= width) return line;
    const words = line.split(' ');
    let best = fill(words, width);
    for (let max = width - 4; max > 0; max -= 4) {
      const next = fill(words, max);
      if (next.length > best.length || next.some((l) => textWidth(l, size) > max)) break;
      best = next;
    }
    return best.join('\n');
  }).join('\n');
}

const LABEL_SIZE = 20, LABEL_MIN = 14;

// Wrap a node's label and, unless the spec fixes the size, shrink it until it fits the box.
function fitLabel(n, b) {
  const pos = [b.cx, n.icon ? b.y + b.h * 0.78 : b.cy];
  const halfMax = Math.min(pos[1] - b.y, b.y + b.h - pos[1]) - 3;
  let out;
  for (let size = n.labelSize ?? LABEL_SIZE; ; size--) {
    const text = n.plain ? String(n.label) : wrap(n.label, size, b.w - 24);
    out = { pos, text, size, ...textBox(text, size) };
    if (n.plain || n.labelSize || size <= LABEL_MIN || (out.halfH <= halfMax && 2 * out.halfW <= b.w)) return out;
  }
}

const BADGE_HALF = 16;

// Distance to push a text box off the line along the unit normal so its whole rect clears
// the line (and the edge's badge, if any). A box's reach along the normal depends on its
// width for vertical edges and its height for horizontal ones; `min` is the house default.
function clearGap([nx, ny], { halfW, halfH }, hasBadge, min) {
  const reach = halfW * Math.abs(nx) + halfH * Math.abs(ny);
  const obstacle = hasBadge ? BADGE_HALF * (Math.abs(nx) + Math.abs(ny)) + 1 : 6;
  return Math.max(min, reach + obstacle);
}

// Best spot for a text rect beside a line (or on it, for badges: gap 0). Starts at t0 on the
// upper side and moves only as far as needed to clear boxes, other text, lines and bends.
function findSpot(pts, t0, dims, gapFor, clear) {
  const { total } = segLengths(pts);
  let best = null;
  for (const t of [t0, ...Array.from({ length: 81 }, (_, i) => i / 80)]) {
    const [x, y] = pointAlong(pts, t), n = normalAt(pts, t), gap = gapFor(n);
    const atBend = pts.slice(1, -1).some(([bx, by]) => Math.hypot(bx - x, by - y) < 28) ? 60 : 0;
    for (const flip of gap ? [1, -1] : [1]) {
      const pos = [x + n[0] * gap * flip, y + n[1] * gap * flip];
      const cost = Math.abs(t - t0) * total + (flip < 0 ? 14 : 0) + atBend + clear({ pos, ...dims });
      if (!best || cost < best.cost) best = { cost, pos };
    }
  }
  return best.pos;
}

// Position of an edge's text: explicit overrides win, otherwise the best free spot.
function besideLine(pts, dims, { at, offset, t, t0, min, hasBadge }, clear) {
  const gapFor = (n) => clearGap(n, dims, hasBadge, min);
  if (at == null && offset == null && t == null) return findSpot(pts, t0, dims, gapFor, clear);
  const base = at ?? pointAlong(pts, t ?? t0);
  if (offset) return [base[0] + offset[0], base[1] + offset[1]];
  const n = normalAt(pts, t ?? t0), gap = gapFor(n);
  return [base[0] + n[0] * gap, base[1] + n[1] * gap];
}

const GROUP_PAD = 16, GROUP_HEAD = 34, GROUP_TEXT = 18;

// Outline of a group: its members plus padding, and headroom for the label.
function groupBox(g, boxes) {
  const m = g.nodes.map((id) => boxes[id]);
  const x = Math.min(...m.map((b) => b.x)) - GROUP_PAD;
  const y = Math.min(...m.map((b) => b.y)) - (g.label ? GROUP_HEAD : GROUP_PAD);
  const dims = g.label ? textBox(g.label, GROUP_TEXT) : null;
  const w = Math.max(Math.max(...m.map((b) => b.x + b.w)) + GROUP_PAD - x, dims ? 2 * dims.halfW + 16 : 0);
  const h = Math.max(...m.map((b) => b.y + b.h)) + GROUP_PAD - y;
  const box = { x, y, w, h, cx: x + w / 2, cy: y + h / 2 };
  if (dims) box.label = { pos: [x + 8 + dims.halfW, y + GROUP_HEAD / 2 + 1], text: g.label, size: GROUP_TEXT, ...dims };
  return box;
}

const rectOf = ({ pos, halfW, halfH }) => ({ x: pos[0] - halfW, y: pos[1] - halfH, w: 2 * halfW, h: 2 * halfH });
const touches = (a, b, m) => a.x < b.x + b.w - m && a.x + a.w > b.x + m && a.y < b.y + b.h - m && a.y + a.h > b.y + m;

export function layout(spec) {
  const title = (() => {
    if (spec.title == null) return undefined;
    const x = spec.titleX ?? 46, y = spec.titleY ?? 62, size = spec.titleSize ?? 40;
    const dims = textBox(spec.title, size);
    // compose emits the title LEFT-anchored at (x, y-baseline); review needs the visual
    // center, so pos = [x + halfW, y]. (Vertical y is the baseline; carried as an
    // approximate center — titles sit top-left with headroom, so this is plenty for bounds.)
    return { x, y, size, text: spec.title, ...dims, pos: [x + dims.halfW, y] };
  })();

  // boxes + groups; grid figures are pushed right/down until group outlines fit as well
  const resolve = (origin) => {
    const nodes = usesGrid(spec) ? placeNodes(spec, origin) : spec.nodes ?? [];
    const boxes = Object.fromEntries(nodes.map((n) => {
      const b = boxOf(n);
      // resolve the node's own label onto the box (pos + dims) — single source for both
      // compose's emission and review's collision check.
      if (n.label != null && n.label !== '') b.label = fitLabel(n, b);
      return [n.id, b];
    }));
    return { boxes, groups: (spec.groups ?? []).map((g) => groupBox(g, boxes)) };
  };
  const margin = 60, top = title ? title.y + 48 : margin;
  let { boxes, groups } = resolve([margin, top]);
  if (usesGrid(spec) && groups.length) {
    const push = (least, k) => Math.max(0, least - Math.min(...groups.map((g) => g[k])));
    ({ boxes, groups } = resolve([margin + push(44, 'x'), top + push(title ? title.y + 34 : 40, 'y')]));
  }

  // routes
  const nodeList = spec.nodes ?? [], specEdges = spec.edges ?? [];
  const ends = { ...boxes };
  (spec.groups ?? []).forEach((g, i) => { if (g.id != null) ends[g.id] = groups[i]; });
  const membersOf = (id) => (spec.groups ?? []).find((g) => g.id === id)?.nodes ?? [];
  const solid = nodeList.filter((n) => !isContainer(n)).map((n) => n.id);
  const texts = [title, ...groups.map((g) => g.label)].filter(Boolean);
  const obstacles = (e) => {
    const inside = new Set([...membersOf(e.from), ...membersOf(e.to)]);
    const own = [ends[e.from], ends[e.to]].filter((b) => groups.includes(b));
    return [...solid.filter((id) => !inside.has(id)).map((id) => boxes[id]), ...own,
      ...texts.filter((t) => !own.some((b) => b.label === t)).map(rectOf)];
  };
  const borders = groups.flatMap(({ x, y, w, h }) => segments([[x, y], [x + w, y], [x + w, y + h], [x, y + h], [x, y]]));
  const routes = routeEdges(specEdges, ends, obstacles, borders);

  // text on edges: badges first (they sit on the line), then branches, then labels
  const edges = specEdges.map((e, i) => ({ from: e.from, to: e.to, pts: routes[i], dashed: e.dashed !== false }));
  const lines = routes.map(segments);
  const taken = texts.map(rectOf);
  const nodeBoxes = solid.map((id) => boxes[id]);
  const penalty = (own) => (r) => {
    const box = rectOf(r);
    return 1000 * (nodeBoxes.filter((b) => touches(box, b, -1)).length + taken.filter((b) => touches(box, b, 0)).length
        + (box.x < 10 || box.y < 10 ? 1 : 0))
      + 600 * lines.filter((l, i) => i !== own && l.some(([p, q]) => segmentHitsBox(p, q, box, 1))).length
      + 100 * groups.filter((g) => touches(box, g, 0) && !(box.x > g.x && box.y > g.y && box.x + box.w < g.x + g.w && box.y + box.h < g.y + g.h)).length;
  };
  const put = (i, kind, value) => {
    const box = rectOf(value);
    // a halo is only needed where the text lies over something
    value.halo = lines.some((l) => l.some(([p, q]) => segmentHitsBox(p, q, box, 0))) || nodeBoxes.some((b) => touches(box, b, 0));
    edges[i][kind] = value; taken.push(box);
  };
  specEdges.forEach((e, i) => {
    if (e.badge == null) return;
    const dims = { halfW: BADGE_HALF, halfH: BADGE_HALF };
    put(i, 'badge', { pos: e.badgeAt ?? findSpot(routes[i], e.badgeT ?? 0.5, dims, () => 0, penalty(i)), n: e.badge, ...dims });
  });
  specEdges.forEach((e, i) => {
    if (e.branch == null) return;
    const text = String(e.branch).toUpperCase(), dims = textBox(text, 20);
    const how = { at: e.branchAt, offset: e.branchOffset, t: e.branchT, t0: 0.2, min: 24, hasBadge: e.badge != null };
    put(i, 'branch', { pos: besideLine(routes[i], dims, how, penalty(-1)), text, ...dims });
  });
  specEdges.forEach((e, i) => {
    if (e.label == null) return;
    const size = 19, dims = textBox(e.label, size), hasBadge = e.badge != null;
    const how = { at: e.labelAt, offset: e.labelOffset, t: e.labelT, t0: 0.5, min: hasBadge ? 30 : 22, hasBadge };
    put(i, 'label', { pos: besideLine(routes[i], dims, how, penalty(-1)), text: e.label, size, ...dims });
  });

  // canvas: grid figures size themselves around everything drawn
  const reach = (k, size, i) => Math.ceil(Math.max(
    ...Object.values(boxes).map((b) => b[k] + b[size] + margin), ...groups.map((g) => g[k] + g[size] + 44),
    ...routes.flat().map((p) => p[i] + 30), ...taken.map((r) => r[k] + r[size] + 24)));
  const auto = usesGrid(spec);
  return {
    width: spec.width ?? (auto ? reach('x', 'w', 0) : 1200),
    height: spec.height ?? (auto ? reach('y', 'h', 1) : 800),
    boxes, groups, title, edges,
  };
}
