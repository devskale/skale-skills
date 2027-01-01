// Unit tests for automatic label fitting and step-by-step views.
// Run:  node --test build/steps.test.mjs

import { test } from 'node:test';
import assert from 'node:assert/strict';
import { composeSVG } from './compose.mjs';
import { layout } from './layout.mjs';
import { reviewSpec } from './review_figure.mjs';
import { stepsOf } from './steps.mjs';

const labelOf = (more) => layout({ nodes: [{ id: 'a', col: 1, row: 1, ...more }] }).boxes.a.label;

test('a label that fits stays as it is', () => {
  const l = labelOf({ label: 'Query' });
  assert.deepEqual([l.text, l.size], ['Query', 20]);
});

test('a long label wraps evenly and keeps its size if there is room', () => {
  const l = labelOf({ icon: 'doc-lines', label: 'Rewrite the initial query' });
  assert.deepEqual([l.text, l.size], ['Rewrite the\ninitial query', 20]);
});

test('breaks set by hand stay', () => {
  assert.equal(labelOf({ label: 'A\nB' }).text, 'A\nB');
});

test('text shrinks until it fits, a fixed labelSize does not', () => {
  const label = 'Ask the retrieval tool for more passages';
  const fitted = labelOf({ icon: 'doc-lines', label });
  assert.ok(fitted.size < 20 && fitted.size >= 14);
  const spec = { nodes: [{ id: 'a', col: 1, row: 1, icon: 'doc-lines', label }] };
  assert.deepEqual(reviewSpec(spec).issues, []);
  assert.equal(labelOf({ icon: 'doc-lines', label, labelSize: 20 }).size, 20);
});

const n = (id, col, row = 1, more) => ({ id, col, row, label: id, ...more });
const ids = (s) => [...s.nodes].join('');

test('steps follow the badges; plain arrows join when both ends are there', () => {
  const steps = stepsOf({
    nodes: [n('a', 1), n('b', 2), n('c', 3), n('d', 3, 2), n('h', 1, 2)],
    edges: [{ from: 'b', to: 'c', badge: 2 }, { from: 'a', to: 'b', badge: 1 }, { from: 'a', to: 'c' }, { from: 'c', to: 'd' }],
  });
  assert.deepEqual(steps.map(ids), ['abh', 'abcdh']);          // h: no arrow, always there; d: never badged, last
  assert.deepEqual(steps.map((s) => [...s.edges]), [[1], [0, 1, 2, 3]]);
});

test('10 comes after 9, equal badges share a step, step overrides', () => {
  const nodes = [n('a', 1), n('b', 2), n('c', 3), n('d', 4)];
  const steps = stepsOf({ nodes, edges: [{ from: 'c', to: 'd', badge: 10 }, { from: 'a', to: 'b', badge: 9 }, { from: 'b', to: 'c', badge: 9 }] });
  assert.deepEqual(steps.map(ids), ['abc', 'abcd']);
  assert.deepEqual(stepsOf({ nodes: [n('a', 1), n('b', 2, 1, { step: 2 })], edges: [{ from: 'a', to: 'b', badge: 1 }] }).map(ids), ['a', 'ab']);
});

test('an arrow to a group brings its members along', () => {
  const steps = stepsOf({
    nodes: [n('a', 1), n('b', 2), n('c', 2, 2), n('d', 3)], groups: [{ id: 'g', nodes: ['b', 'c'] }],
    edges: [{ from: 'a', to: 'd', badge: 1 }, { from: 'd', to: 'g', badge: 2 }],
  });
  assert.deepEqual(steps.map(ids), ['ad', 'abcd']);
  assert.deepEqual(steps.map((s) => s.groups.size), [0, 1]);
});

test('the last step is the full figure, and nothing moves between steps', () => {
  const spec = { title: 'T', nodes: [n('a', 1), n('b', 2), n('c', 3)], edges: [{ from: 'a', to: 'b', badge: 1 }, { from: 'b', to: 'c', badge: 2, label: 'x' }] };
  const [first, last] = stepsOf(spec).map((s) => composeSVG(spec, s).split('\n'));
  assert.deepEqual(last, composeSVG(spec).split('\n'));
  assert.ok(first.every((line) => last.includes(line)));
});

test('no badges, no steps', () => assert.deepEqual(stepsOf({ nodes: [n('a', 1)] }), []));
