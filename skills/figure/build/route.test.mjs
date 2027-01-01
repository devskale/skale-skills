// Unit tests for grid placement, edge routing and groups.
// Run:  node --test build/route.test.mjs

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { composeSVG } from './compose.mjs';
import { layout } from './layout.mjs';
import { reviewSpec } from './review_figure.mjs';
import { segmentHitsBox, segments } from './route.mjs';

const at = (id, col, row, more) => ({ id, col, row, label: id, ...more });
const xy = (b) => [b.x, b.y];

// ── grid ──
test('grid: 150px cells, gaps 100 across and 80 down', () => {
  const { boxes } = layout({ nodes: [at('a', 1, 1), at('b', 2, 1), at('c', 1, 2)] });
  assert.deepEqual([xy(boxes.a), xy(boxes.b), xy(boxes.c)], [[60, 60], [310, 60], [60, 290]]);
});

test('grid: a wide node widens its column, others are centred in it', () => {
  const { boxes } = layout({ nodes: [at('a', 1, 1), at('wide', 1, 2, { w: 250 }), at('b', 2, 1)] });
  assert.equal(boxes.wide.cx, boxes.a.cx);
  assert.equal(boxes.b.x, 60 + 250 + 100);
});

test('grid: fractional positions sit between cells; x/y override per axis', () => {
  const { boxes } = layout({ nodes: [at('a', 1, 1), at('b', 1, 2), at('mid', 2, 1.5), at('own', 2, 1, { y: 500 })] });
  assert.equal(boxes.mid.cy, (boxes.a.cy + boxes.b.cy) / 2);
  assert.deepEqual(xy(boxes.own), [310, 500]);
});

test('grid: a long arrow label widens its gap, the canvas fits the content', () => {
  const label = 'a rather long label here';
  const spec = { nodes: [at('a', 1, 1), at('b', 2, 1)], edges: [{ from: 'a', to: 'b', label }] };
  const m = layout(spec);
  assert.ok(m.boxes.b.x - m.boxes.a.x - 150 >= 2 * m.edges[0].label.halfW);
  assert.equal(m.width, m.boxes.b.x + 150 + 60);
  assert.deepEqual(reviewSpec(spec).issues.filter((i) => i.severity !== 'note'), []);
});

// ── routing ──
test('arrows in both directions between two nodes run side by side', () => {
  const [p, q] = layout({ nodes: [at('a', 1, 1), at('b', 2, 1)], edges: [{ from: 'a', to: 'b' }, { from: 'b', to: 'a' }] }).edges;
  assert.ok(Math.abs(p.pts[0][1] - q.pts[0][1]) >= 20);
});

test('an arrow goes around a node in its way', () => {
  const spec = { nodes: [at('a', 1, 1), at('m', 2, 1), at('b', 3, 1)], edges: [{ from: 'a', to: 'b' }] };
  assert.ok(layout(spec).edges[0].pts.length > 2);
  assert.deepEqual(reviewSpec(spec).issues.filter((i) => i.severity !== 'note'), []);
});

test('a node can point to itself', () => {
  const { pts } = layout({ nodes: [at('a', 1, 1)], edges: [{ from: 'a', to: 'a' }] }).edges[0];
  assert.ok(pts.length >= 4);
});

test('random figures: every route is right-angled, attached, clear of nodes, repeatable', () => {
  let seed = 7;
  const rnd = (n) => { seed = (seed * 1103515245 + 12345) % 2147483648; return Math.floor((seed / 2147483648) * n); };
  for (let run = 0; run < 40; run++) {
    const cells = new Set();
    while (cells.size < 4 + rnd(6)) cells.add(`${1 + rnd(4)},${1 + rnd(3)}`);
    const nodes = [...cells].map((c, i) => { const [col, row] = c.split(',').map(Number); return at(`n${i}`, col, row, { w: 120 + 10 * rnd(6) }); });
    const edges = Array.from({ length: nodes.length }, () => ({ from: `n${rnd(nodes.length)}`, to: `n${rnd(nodes.length)}` }));
    const spec = { nodes, edges }, m = layout(spec);
    assert.deepEqual(m, layout(spec));
    for (const { from, to, pts } of m.edges) {
      const where = `run ${run}: ${from}→${to} ${JSON.stringify(pts)}`;
      for (const [p, q] of segments(pts)) {
        assert.ok(p[0] === q[0] || p[1] === q[1], `diagonal, ${where}`);
        for (const b of Object.values(m.boxes)) assert.ok(!segmentHitsBox(p, q, b, 1), `hits a node, ${where}`);
      }
      for (const [[x, y], b] of [[pts[0], m.boxes[from]], [pts.at(-1), m.boxes[to]]])
        assert.ok(x >= b.x && x <= b.x + b.w && y >= b.y && y <= b.y + b.h, `detached, ${where}`);
    }
  }
});

// ── groups ──
const GROUPED = {
  title: 'T',
  nodes: [at('a', 1, 1), at('b', 2, 1), at('c', 2, 2), at('d', 3, 1)],
  groups: [{ id: 'g', label: 'Data sources', nodes: ['b', 'c'], color: 'blue' }],
  edges: [{ from: 'a', to: 'g' }, { from: 'b', to: 'c' }, { from: 'g', to: 'd' }],
};

test('a group encloses its members and can be an arrow end', () => {
  const m = layout(GROUPED), [g] = m.groups;
  for (const id of ['b', 'c']) {
    const b = m.boxes[id];
    assert.ok(g.x < b.x && g.y < b.y && g.x + g.w > b.x + b.w && g.y + g.h > b.y + b.h);
  }
  assert.equal(m.edges[0].pts.at(-1)[0], g.x);
  assert.deepEqual(reviewSpec(GROUPED).issues, []);
  assert.ok(composeSVG(GROUPED).includes('Data sources'));
});

test('a row gap grows for the heading of a group below it', () => {
  const nodes = [at('a', 1, 1), at('b', 1, 2)];
  const plain = layout({ nodes }), grouped = layout({ nodes, groups: [{ label: 'G', nodes: ['b'] }] });
  assert.equal(grouped.boxes.b.y - plain.boxes.b.y, 30);
});

const types = (spec) => reviewSpec(spec).issues.map((i) => `${i.type}/${i.severity}`);
test('group mistakes are reported', () => {
  const nodes = [at('a', 1, 1), at('m', 2, 1), at('b', 3, 1)];
  assert.deepEqual(types({ nodes, groups: [{ nodes: ['a', 'zz'] }] }), ['BAD-GROUP/error']);
  assert.deepEqual(types({ nodes, groups: [{ nodes: [] }] }), ['BAD-GROUP/error']);
  assert.deepEqual(types({ nodes, groups: [{ id: 'a', nodes: ['a'] }] }), ['BAD-GROUP/error']);
  assert.ok(types({ nodes, groups: [{ label: 'g', nodes: ['a', 'b'] }] }).includes('GROUP/warning'));   // catches m
});

// ── lint ──
test('text on an arrow line is reported, and avoided when placed automatically', () => {
  const nodes = [at('a', 1, 1), at('b', 2, 2)];
  const edge = { from: 'a', to: 'b', label: 'hello' };
  const [x, y] = layout({ nodes, edges: [edge] }).edges[0].pts[1];
  assert.ok(types({ nodes, edges: [{ ...edge, labelAt: [x, y], labelOffset: [0, 0] }] }).includes('ON-LINE/warning'));
  assert.deepEqual(types({ nodes, edges: [edge] }), []);
});

test('positions below 1 are an error', () => {
  assert.deepEqual(types({ nodes: [at('a', 0, 1)] }), ['BAD-NODE/error']);
});
