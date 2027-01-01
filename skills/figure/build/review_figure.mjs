#!/usr/bin/env node
// review_figure.mjs — a figure reviewer: catches geometry issues in a spec.
//
// PURE MODEL-CHECKER. Calls layout(spec) and checks the RESOLVED MODEL.
// No SVG read, no renderer — runs pre-render, fully dep-free.
//
// Three severities:
//   ERROR   — a spec that cannot be drawn: missing/duplicate ids, non-numeric coordinates,
//             unknown icons, bad edge endpoints, sides or groups. Fails the build.
//   WARNING — out-of-bounds (node box or text rect past the frame), text-rect collisions,
//             node-box overlaps (with tolerance), edges running through nodes, text on
//             lines, strangers inside a group. Non-blocking:
//             the figure still renders; the agent reads these and iterates.
//   NOTE    — wide aspect ratio. A judgement call, never fails.
//
// Positions + dims come from layout()'s ONE model, so review checks the EXACT rects compose
// draws. Exits 1 on any ERROR, 0 on warnings-only; --strict also exits 1 on warnings.
//
// Usage:  node review_figure.mjs [--strict] path/to/figure.fig.mjs
//         Or import { reviewSpec } and consume the structured result (build_figures.mjs does
//         this to run the lint always-on after each build).

import { existsSync } from 'node:fs';
import { pathToFileURL } from 'node:url';
import { argv, exit } from 'node:process';
import { iconFile } from './compose.mjs';
import { isContainer, layout } from './layout.mjs';
import { segmentHitsBox, segments, SIDES } from './route.mjs';

const FRAME = 6;          // frame inset (matches the drawn frame)
const BLOAT_RATIO = 2.2;  // width:height above which a figure renders compressed
const OVERLAP_TOL = 8;    // px shrunk from each node box before overlap is flagged (touching ≠ overlap)
const contains = (a, b) => a.x <= b.x && a.y <= b.y && a.x + a.w >= b.x + b.w && a.y + a.h >= b.y + b.h;

// Review a spec → { issues: [{type, severity, id, detail, fix}], width, height }.
// errors abort; warnings are informational. Bad endpoints short-circuit (layout() would crash).
export function reviewSpec(spec) {
  const issues = [];
  const width = spec.width ?? 1200;
  const height = spec.height ?? 800;
  const nodes = spec.nodes ?? [];
  const nodeById = Object.fromEntries(nodes.map((n) => [n.id, n]));
  const nodeIds = new Set(nodes.map((n) => n.id));
  const groups = spec.groups ?? [];
  const endIds = new Set([...nodeIds, ...groups.map((g) => g.id).filter((id) => id != null)]);

  const error = (type, id, detail, fix) => issues.push({ type, severity: 'error', id, detail, fix });

  // ── ERRORS: nodes that cannot be placed or drawn ──
  const seen = new Set();
  nodes.forEach((n, i) => {
    const who = n.id == null ? `node #${i + 1}` : `node "${n.id}"`;
    if (n.id == null) error('BAD-NODE', who, 'has no id', 'give the node a unique id');
    else if (seen.has(n.id)) error('BAD-NODE', who, 'id is used by more than one node', 'give each node a unique id');
    seen.add(n.id);
    for (const k of ['x', 'y', 'w', 'h', 'col', 'row'])
      if (n[k] != null && !Number.isFinite(n[k])) error('BAD-NODE', who, `"${k}" must be a number, got ${JSON.stringify(n[k])}`, `set a numeric ${k}`);
    for (const [k, cell] of [['x', 'col'], ['y', 'row']]) {
      if (n[k] == null && n[cell] == null) error('BAD-NODE', who, `has neither "${cell}" nor "${k}"`, `set ${cell} (grid) or ${k} (pixels)`);
      if (n[cell] < 1) error('BAD-NODE', who, `${cell} ${n[cell]} is below 1`, 'grid positions start at 1');
    }
    if (n.icon && !existsSync(iconFile(n.icon)))
      error('BAD-ICON', who, `icon "${n.icon}" does not exist`, 'pick a name from assets/icons/ (see assets/README.md)');
  });

  // ── ERRORS: groups without valid members ──
  groups.forEach((g, i) => {
    const who = `group "${g.id ?? g.label ?? `#${i + 1}`}"`;
    if (!g.nodes?.length) error('BAD-GROUP', who, 'has no nodes', 'list member ids in "nodes"');
    for (const id of g.nodes ?? []) if (!nodeIds.has(id)) error('BAD-GROUP', who, `"${id}" is not a node id`, 'fix the id, or add the node');
    if (g.id != null && (nodeIds.has(g.id) || groups.findIndex((o) => o.id === g.id) !== i)) error('BAD-GROUP', who, 'id is already taken', 'give the group a unique id');
  });

  // ── ERRORS: edges that cannot be routed ── (an explicit path needs no endpoints)
  (spec.edges ?? []).forEach((e, i) => {
    for (const k of ['from', 'to']) {
      const who = `edge #${i + 1} ${k} "${e[k]}"`;
      if (e[k] == null) {
        if (!e.path) error('BAD-EDGE', `edge #${i + 1}`, `has no "${k}" and no path`, `set "${k}" to a node id`);
      } else if (!endIds.has(e[k])) {
        error('BAD-EDGE', who, `"${e[k]}" is not a node or group id`, `fix the edge "${k}", or add the node`);
      }
      const side = e[`${k}Side`];
      if (side != null && !SIDES.includes(side))
        error('BAD-EDGE', who, `${k}Side "${side}" is not a side`, `use ${SIDES.join(' / ')}`);
    }
  });
  if (issues.some((i) => i.severity === 'error')) return { issues, width, height };

  // Safe to resolve geometry — no dangling endpoints.
  const model = layout(spec);
  const { width: W, height: H } = model;
  const safe = { left: FRAME, right: W - FRAME, top: FRAME, bottom: H - FRAME };

  // ── NOTE: aspect-ratio bloat ──
  if (W / H > BLOAT_RATIO)
    issues.push({ type: 'BLOAT', severity: 'note', id: `aspect ${W}:${H}`,
      detail: `width:height ratio ${(W / H).toFixed(2)} > ${BLOAT_RATIO} — figure renders compressed in a normal viewport`,
      fix: 'trim labels, drop side branches, or raise the height' });

  // ── text rects (title, node labels, edge labels, badges, branches) ──
  const rects = [];
  if (model.title) rects.push({ kind: 'title', text: model.title.text, pos: model.title.pos, halfW: model.title.halfW, halfH: model.title.halfH, source: 'title' });
  for (const [id, b] of Object.entries(model.boxes)) {
    if (b.label) rects.push({ kind: 'node-label', text: b.label.text, pos: b.label.pos, halfW: b.label.halfW, halfH: b.label.halfH, source: `node "${id}"` });
  }
  for (const g of model.groups) if (g.label) rects.push({ kind: 'group-label', ...g.label, source: 'group' });
  for (const me of model.edges) {
    const src = `edge ${me.from}→${me.to}`;
    if (me.label) rects.push({ kind: 'label', text: me.label.text, pos: me.label.pos, halfW: me.label.halfW, halfH: me.label.halfH, source: src });
    if (me.badge != null) rects.push({ kind: 'badge', text: String(me.badge.n), pos: me.badge.pos, halfW: me.badge.halfW, halfH: me.badge.halfH, source: src });
    if (me.branch) rects.push({ kind: 'branch', text: me.branch.text, pos: me.branch.pos, halfW: me.branch.halfW, halfH: me.branch.halfH, source: src });
  }
  const bounds = (r) => ({ l: r.pos[0] - r.halfW, r: r.pos[0] + r.halfW, t: r.pos[1] - r.halfH, b: r.pos[1] + r.halfH });

  const boxList = Object.entries(model.boxes).filter(([id]) => !nodeById[id]?.plain);

  // ── WARNINGS: node-box out of bounds ──
  for (const [id, b] of Object.entries(model.boxes)) {
    if (nodeById[id]?.plain) continue;
    const br = b.x + b.w, bb = b.y + b.h;
    if (b.x < safe.left || br > safe.right || b.y < safe.top || bb > safe.bottom) {
      const over = [];
      if (b.x < safe.left) over.push(`left ${Math.ceil(safe.left - b.x)}px over`);
      if (br > safe.right) over.push(`right ${Math.ceil(br - safe.right)}px over`);
      if (b.y < safe.top) over.push(`top ${Math.ceil(safe.top - b.y)}px over`);
      if (bb > safe.bottom) over.push(`bottom ${Math.ceil(bb - safe.bottom)}px over`);
      const fix = [];
      if (bb > safe.bottom) fix.push(`move "${id}" up by ${Math.ceil(bb - safe.bottom)}px or raise height to ${H + Math.ceil(bb - safe.bottom)}`);
      if (br > safe.right) fix.push(`move "${id}" left by ${Math.ceil(br - safe.right)}px or widen to ${W + Math.ceil(br - safe.right)}`);
      if (b.x < safe.left) fix.push(`move "${id}" right by ${Math.ceil(safe.left - b.x)}px`);
      if (b.y < safe.top) fix.push(`move "${id}" down by ${Math.ceil(safe.top - b.y)}px`);
      issues.push({ type: 'OOB', severity: 'warning', id: `node "${id}"`,
        detail: `box [${b.x},${b.y} ${b.w}×${b.h}]; ${over.join(', ')}`, fix: fix.join('; ') });
    }
  }

  // ── WARNINGS: node label spills over its own box ──
  for (const [id, b] of boxList) {
    if (!b.label) continue;
    const { l, r, t, b: bottom } = bounds(b.label);
    const over = Math.max(b.x - l, r - (b.x + b.w), b.y - t, bottom - (b.y + b.h));
    if (over > 0)
      issues.push({ type: 'LABEL-FIT', severity: 'warning', id: `node "${id}"`,
        detail: `label touches or crosses the box edge (${Math.ceil(over)}px over)`,
        fix: 'shorten the label, enlarge the box (w/h), or drop labelSize so the text can shrink' });
  }

  // ── WARNINGS: text rect out of bounds ──
  for (const r of rects) {
    const b = bounds(r);
    if (b.l < safe.left || b.r > safe.right || b.t < safe.top || b.b > safe.bottom)
      issues.push({ type: 'OOB', severity: 'warning', id: `${r.kind} "${r.text}"`,
        detail: `at (${r.pos[0].toFixed(0)},${r.pos[1].toFixed(0)}) exceeds frame [${safe.left}..${safe.right}]×[${safe.top}..${safe.bottom}]`,
        fix: `move/route so "${r.text}" sits inside the frame` });
  }

  // ── WARNINGS: node-box overlap (tolerance; touching is fine) ──
  for (let i = 0; i < boxList.length; i++) {
    for (let j = i + 1; j < boxList.length; j++) {
      const [idA, a] = boxList[i], [idB, b] = boxList[j];
      if ((isContainer(nodeById[idA]) && contains(a, b)) || (isContainer(nodeById[idB]) && contains(b, a))) continue;
      const ix = Math.min(a.x + a.w, b.x + b.w) - Math.max(a.x, b.x) - 2 * OVERLAP_TOL;
      const iy = Math.min(a.y + a.h, b.y + b.h) - Math.max(a.y, b.y) - 2 * OVERLAP_TOL;
      if (ix > 0 && iy > 0)
        issues.push({ type: 'OVERLAP', severity: 'warning', id: `nodes "${idA}" ↔ "${idB}"`,
          detail: `boxes overlap ~${(ix * iy).toFixed(0)}px² (after ${OVERLAP_TOL}px tolerance)`,
          fix: 'move one node so its box clears the other' });
    }
  }

  // ── WARNINGS: edge runs through a node (nodes paint over edges, so the line disappears) ──
  // Includes the edge's own endpoints: a path that enters its target hides its arrowhead.
  for (const me of model.edges) {
    for (const [id, b] of boxList) {
      if (isContainer(nodeById[id])) continue;
      if (segments(me.pts).some(([p, q]) => segmentHitsBox(p, q, b, OVERLAP_TOL)))
        issues.push({ type: 'CROSSING', severity: 'warning', id: `edge ${me.from}→${me.to}`,
          detail: `runs through node "${id}", which hides that part of the line`,
          fix: 'route around it with path, or change fromSide/toSide' });
    }
  }

  // ── WARNINGS: edge text painted over a node box ── (its halo would erase the outline)
  for (const r of rects) {
    if (!['label', 'badge', 'branch'].includes(r.kind)) continue;
    const { l, r: right, t, b: bottom } = bounds(r);
    for (const [id, b] of boxList) {
      if (isContainer(nodeById[id])) continue;
      const ix = Math.min(right, b.x + b.w) - Math.max(l, b.x), iy = Math.min(bottom, b.y + b.h) - Math.max(t, b.y);
      if (ix > 2 && iy > 2)
        issues.push({ type: 'COVERS', severity: 'warning', id: `${r.kind} "${r.text}"`,
          detail: `${r.source}; covers ${Math.ceil(ix)}×${Math.ceil(iy)}px of node "${id}"`,
          fix: `move it along the edge (${r.kind}T) or set ${r.kind === 'badge' ? 'badgeAt' : `${r.kind}Offset`}` });
    }
  }

  // ── WARNINGS: text on a line ── (its halo would interrupt the arrow)
  for (const r of rects) {
    if (r.kind === 'badge' || r.kind === 'node-label') continue;
    const { l, r: right, t, b } = bounds(r);
    const box = { x: l, y: t, w: right - l, h: b - t };
    for (const me of model.edges) {
      if (segments(me.pts).some(([p, q]) => segmentHitsBox(p, q, box, 3)))
        issues.push({ type: 'ON-LINE', severity: 'warning', id: `${r.kind} "${r.text}"`,
          detail: `sits on the line of edge ${me.from}→${me.to}`,
          fix: 'drop manual label positions so it finds a free spot, or widen the gap' });
    }
  }

  // ── WARNINGS: groups that catch strangers or cut into each other ──
  model.groups.forEach((g, i) => {
    const name = groups[i].label ?? groups[i].id ?? `#${i + 1}`;
    for (const [id, b] of boxList) {
      if (groups[i].nodes.includes(id) || isContainer(nodeById[id])) continue;
      if (b.x < g.x + g.w && b.x + b.w > g.x && b.y < g.y + g.h && b.y + b.h > g.y)
        issues.push({ type: 'GROUP', severity: 'warning', id: `group "${name}"`, detail: `also covers node "${id}", which is not a member`,
          fix: `add "${id}" to the group or move it` });
    }
    model.groups.slice(i + 1).forEach((o, j) => {
      const apart = o.x >= g.x + g.w || o.x + o.w <= g.x || o.y >= g.y + g.h || o.y + o.h <= g.y;
      if (!apart && !contains(g, o) && !contains(o, g))
        issues.push({ type: 'GROUP', severity: 'warning', id: `group "${name}"`, detail: `overlaps group "${groups[i + 1 + j].label ?? groups[i + 1 + j].id}"`,
          fix: 'move the members apart' });
    });
  });

  // ── WARNINGS: an explicit path that stops short of its node ──
  for (const me of model.edges) {
    for (const [id, [px, py]] of [[me.from, me.pts[0]], [me.to, me.pts.at(-1)]]) {
      const b = model.boxes[id];
      if (!b || nodeById[id].plain) continue;            // groups are routed, never stop short
      const gap = Math.hypot(Math.max(b.x - px, 0, px - b.x - b.w), Math.max(b.y - py, 0, py - b.y - b.h));
      if (gap > OVERLAP_TOL)
        issues.push({ type: 'DETACHED', severity: 'warning', id: `edge ${me.from}→${me.to}`,
          detail: `ends ${Math.round(gap)}px away from node "${id}"`, fix: `end the path on the border of "${id}"` });
    }
  }

  // ── WARNINGS: text-rect collisions (pairwise) ──
  const overlap = (a, b) => {
    const ix = Math.max(0, Math.min(a.r, b.r) - Math.max(a.l, b.l));
    const iy = Math.max(0, Math.min(a.b, b.b) - Math.max(a.t, b.t));
    return ix * iy;
  };
  for (let i = 0; i < rects.length; i++) {
    for (let j = i + 1; j < rects.length; j++) {
      const ov = overlap(bounds(rects[i]), bounds(rects[j]));
      if (ov > 0)
        issues.push({ type: 'COLLISION', severity: 'warning', id: `"${rects[i].text}" ↔ "${rects[j].text}"`,
          detail: `${rects[i].source} ↔ ${rects[j].source}; overlap ${ov.toFixed(0)}px²`,
          fix: 'shorten a label, route to a clear channel, or offset with labelT' });
    }
  }

  return { issues, width: W, height: H };
}

export function formatReport(name, { issues, width, height }) {
  if (!issues.length) return `✓ ${name}: all nodes & labels inside frame; no collisions. (canvas ${width}×${height})`;
  const errs = issues.filter((i) => i.severity === 'error');
  const warns = issues.filter((i) => i.severity === 'warning');
  const notes = issues.length - errs.length - warns.length;
  const head = `${name}: ${errs.length} error(s), ${warns.length} warning(s), ${notes} note(s)  (canvas ${width}×${height})`;
  const lines = issues.map((i) => `[${i.type}/${i.severity}] ${i.id}\n   ${i.detail}\n   → fix: ${i.fix}`);
  return head + '\n' + lines.join('\n');
}

// ── CLI (only when run directly; build_figures.mjs imports reviewSpec instead) ──
const isMain = process.argv[1] && /review_figure\.mjs$/.test(process.argv[1]);
if (isMain) {
  const strict = argv.includes('--strict');
  const specPath = argv.slice(2).find((a) => a !== '--strict');
  if (!specPath) { console.error('usage: node review_figure.mjs [--strict] <figure.fig.mjs>'); exit(1); }
  const spec = (await import(pathToFileURL(specPath).href)).default;
  const result = reviewSpec(spec);
  console.log(formatReport(spec.name ?? specPath, result));
  exit(result.issues.some((i) => i.severity === 'error' || (strict && i.severity === 'warning')) ? 1 : 0);
}
