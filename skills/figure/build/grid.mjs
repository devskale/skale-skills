// Grid placement: nodes say `col` / `row`, this turns them into x / y.
//
// Columns are as wide as their widest node, rows as tall as their tallest; nodes sit centred
// in their cell. Counting starts at 1 and fractions work (row 1.5 = halfway between 1 and 2).
// An explicit x or y wins over col or row, per axis.

import { textWidth } from './font-metrics.mjs';

const SIZE = 150, GAP_X = 100, GAP_Y = 80;

export const usesGrid = (spec) => (spec.nodes ?? []).some((n) => n.col != null || n.row != null);

// centre coordinate for each position along one axis
function track(nodes, key, size, gapAfter, origin) {
  const at = nodes.filter((n) => n[key] != null);
  const count = Math.ceil(Math.max(0, ...at.map((n) => n[key])));
  const centres = [];
  let pos = origin;
  for (let i = 1; i <= count; i++) {
    const own = at.filter((n) => n[key] === i).map((n) => n[size] ?? SIZE);
    const extent = own.length ? Math.max(...own) : SIZE;
    centres[i] = pos + extent / 2;
    pos += extent + gapAfter(i);
  }
  return (p) => {
    const lo = Math.floor(p), f = p - lo;
    return f ? centres[lo] + (centres[lo + 1] - centres[lo]) * f : centres[lo];
  };
}

export function placeNodes(spec, [originX, originY]) {
  const nodes = spec.nodes ?? [];
  const byId = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const groupsOf = (id) => (spec.groups ?? []).filter((g) => g.nodes.includes(id)).length;
  // A gap between columns grows to fit the longest text on an arrow that spans just that gap,
  // plus the padding of groups that reach into it.
  const gapX = (i) => Math.max(spec.gapX ?? GAP_X, ...(spec.edges ?? []).map((e) => {
    const cols = [byId[e.from]?.col, byId[e.to]?.col].sort((a, b) => a - b);
    return e.label != null && cols[0] === i && cols[1] === i + 1 ? textWidth(e.label, 19) + 30 + 20 * (groupsOf(e.from) + groupsOf(e.to)) : 0;
  }));
  const cx = track(nodes, 'col', 'w', gapX, originX);
  // A labelled group that starts in the next row needs room for its heading.
  const headingBelow = (i) => (spec.groups ?? []).some((g) => g.label && Math.min(...g.nodes.map((id) => byId[id].row ?? Infinity)) === i + 1);
  const gapY = (i) => (spec.gapY ?? GAP_Y) + (headingBelow(i) ? 30 : 0);
  const cy = track(nodes, 'row', 'h', gapY, originY);
  return nodes.map((n) => ({
    ...n,
    x: n.x ?? Math.round(cx(n.col) - (n.w ?? SIZE) / 2),
    y: n.y ?? Math.round(cy(n.row) - (n.h ?? SIZE) / 2),
  }));
}
