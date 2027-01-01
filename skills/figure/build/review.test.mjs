// Unit tests for reviewSpec (lint) and composeSVG's escaping + stroke stability.
// Run:  node --test build/review.test.mjs

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { composeSVG } from './compose.mjs';
import { reviewSpec } from './review_figure.mjs';

const A = { id: 'a', x: 60, y: 110, label: 'A' };
const M = { id: 'm', x: 400, y: 110, label: 'M' };
const B = { id: 'b', x: 740, y: 110, label: 'B' };
const found = (spec) => reviewSpec(spec).issues.map((i) => `${i.type}/${i.severity}`);

test('a sound spec has no findings', () => {
  assert.deepEqual(found({ nodes: [A, M, B], edges: [{ from: 'a', to: 'm', badge: 1 }] }), []);
});

for (const [what, spec, expected] of [
  ['duplicate id', { nodes: [A, { ...B, id: 'a' }] }, 'BAD-NODE/error'],
  ['missing coordinate', { nodes: [{ id: 'a', y: 10 }] }, 'BAD-NODE/error'],
  ['unknown icon', { nodes: [{ ...A, icon: 'nope' }] }, 'BAD-ICON/error'],
  ['edge without target', { nodes: [A], edges: [{ from: 'a' }] }, 'BAD-EDGE/error'],
  ['unknown edge target', { nodes: [A], edges: [{ from: 'a', to: 'zz' }] }, 'BAD-EDGE/error'],
  ['misspelt side', { nodes: [A, B], edges: [{ from: 'a', to: 'b', fromSide: 'botom' }] }, 'BAD-EDGE/error'],
  ['edge through a node', { nodes: [A, M, B], edges: [{ from: 'a', to: 'b', route: 'straight' }] }, 'CROSSING/warning'],
  ['label wider than its box', { nodes: [{ ...A, label: 'Donaudampfschifffahrtsgesellschaft' }] }, 'LABEL-FIT/warning'],
  ['edge label over a node', { nodes: [A, B], edges: [{ from: 'a', to: 'b', label: 'hi', labelAt: [90, 160] }] }, 'COVERS/warning'],
  ['path stopping short', { nodes: [A, M], edges: [{ from: 'a', to: 'm', path: [[210, 185], [340, 185]] }] }, 'DETACHED/warning'],
]) test(`flags: ${what}`, () => assert.deepEqual(found(spec), [expected]));

test('a frame around nodes is not an overlap, a covering node is', () => {
  const box = { id: 'f', x: 40, y: 90, w: 300, h: 300 };
  assert.deepEqual(found({ nodes: [{ ...box, fill: 'none', color: 'red' }, A] }), []);
  assert.deepEqual(found({ nodes: [{ ...box, label: 'big' }, A] }).filter((f) => f.startsWith('OVERLAP')), ['OVERLAP/warning']);
});

test('quotes and markup in the title are escaped', () => {
  const svg = composeSVG({ title: 'The "best" <flow> & more', nodes: [A] });
  assert.ok(svg.includes('aria-label="The &quot;best&quot; &lt;flow&gt; &amp; more"'));
});

test('strokes are repeatable, and moving one node leaves the others alone', () => {
  const spec = { nodes: [A, B] };
  assert.equal(composeSVG(spec), composeSVG(spec));
  const paths = (s) => composeSVG(s).split('\n').filter((l) => l.startsWith('<path'));
  const before = paths(spec), after = paths({ nodes: [A, { ...B, y: 300 }] });
  assert.deepEqual(before.slice(0, 4), after.slice(0, 4));    // frame + node a
  assert.notDeepEqual(before.slice(4), after.slice(4));
});

test('the frame is light blue unless frameColor is set', () => {
  assert.ok(composeSVG({ nodes: [] }).includes('stroke="#AFC7E8"'));
  assert.ok(composeSVG({ nodes: [], frameColor: 'red' }).includes('stroke="#E8443A"'));
});
