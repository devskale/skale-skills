#!/usr/bin/env node
// Build every figure spec into a matching SVG + PNG, consistently.
//
//   node build/build_figures.mjs [options] [spec.fig.mjs ...]   (specs may live in any project)
//
// --outline also writes <name>.outlined.svg: text as shapes, so no font is needed to view it.
// --steps   also writes <name>.step-01.png, -02, …: the figure building up badge by badge.
// --share   also uploads the figures as one page and prints its link last.
// --watch   keeps running and rebuilds a spec whenever it is saved.
// --out DIR output folder (default: see below).
//
// With no args it builds every *.fig.mjs under diagrams/, RECURSIVELY — specs are
// organised in per-topic subfolders (e.g. diagrams/architectures/). Each spec module
// default-exports a spec object (see compose.mjs). Rendered images (.svg + .png) are
// written to a dedicated OUTPUT dir, NOT next to the spec, so the skill's diagrams/
// stays clean. Output dir is XDG-standard: $XDG_CACHE_HOME/generated (default
// ~/.cache/generated); override with FIGURE_OUT_DIR.

import { readdirSync, existsSync, writeFileSync, mkdirSync, rmSync, watch } from 'node:fs';
import { join, dirname, resolve, basename } from 'node:path';
import { homedir } from 'node:os';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { parseArgs } from 'node:util';
import { composeSVG } from './compose.mjs';
import { findRsvg, renderSVG } from './raster.mjs';
import { reviewSpec } from './review_figure.mjs';
import { share } from './share.mjs';
import { stepsOf } from './steps.mjs';

const HERE = dirname(fileURLToPath(import.meta.url));            // figure/build
const DIAGRAMS = join(HERE, '..', 'diagrams');
const SCALE = 2;                                                // figures are already large

// Resolve the output dir — XDG-standard cache home for regenerable generated output.
//   $XDG_CACHE_HOME/generated  (default ~/.cache/generated); FIGURE_OUT_DIR overrides.
function resolveOutDir() {
  const override = process.env.FIGURE_OUT_DIR?.trim();
  if (override) return resolve(override);
  const xdgCache = process.env.XDG_CACHE_HOME?.trim();
  const base = xdgCache ? resolve(xdgCache) : join(homedir(), '.cache');
  return join(base, 'generated');
}

// Walk a directory tree and collect every *.fig.mjs spec (any depth).
function findSpecs(dir) {
  const out = [];
  for (const e of readdirSync(dir, { withFileTypes: true })) {
    const p = join(dir, e.name);
    if (e.isDirectory()) out.push(...findSpecs(p));
    else if (e.name.endsWith('.fig.mjs')) out.push(p);
  }
  return out;
}

const { values: opt, positionals } = parseArgs({
  allowPositionals: true,
  options: { share: { type: 'boolean' }, outline: { type: 'boolean' }, steps: { type: 'boolean' }, watch: { type: 'boolean' }, out: { type: 'string' } },
});
const OUT_DIR = opt.out ? resolve(opt.out) : resolveOutDir();
const args = positionals.map((a) => resolve(a));
const specs = args.length ? args : (existsSync(DIAGRAMS) ? findSpecs(DIAGRAMS) : []);

if (!specs.length) { console.log('no *.fig.mjs specs found under diagrams/'); process.exit(0); }

// Only a missing rasterizer makes the PNG optional; a render that fails is a build failure.
const canRaster = findRsvg() !== null;
if (!canRaster) process.stderr.write('⚠ rsvg-convert not found — building SVG only (brew install librsvg / apt install librsvg2-bin)\n');
if (!canRaster && (opt.outline || opt.steps || opt.share)) { process.stderr.write('✗ --outline, --steps and sharing need rsvg-convert\n'); process.exit(1); }

const built = [];   // for --share: { name, title, images }

// Build one spec; returns false if it failed. `version` makes a changed file load afresh.
async function build(specPath, version = '') {
  const mod = await import(pathToFileURL(specPath).href + version);
  const spec = mod.default;
  const name = spec.name || basename(specPath).replace(/\.fig\.mjs$/, '');

  // Always-on lint (pre-render, dep-free): warnings → stderr (non-blocking);
  // errors (e.g. a dangling edge endpoint) → skip render and fail the build.
  const review = reviewSpec(spec);
  const errs = review.issues.filter((i) => i.severity === 'error');
  const warns = review.issues.filter((i) => i.severity !== 'error');
  if (warns.length) {
    process.stderr.write(`lint: ${name} — ${warns.length} finding(s)\n`);
    for (const w of warns) process.stderr.write(`  [${w.type}] ${w.id}: ${w.detail}\n`);
  }
  if (errs.length) {
    process.stderr.write(`✗ ${name} — ${errs.length} error(s); render skipped:\n`);
    for (const e of errs) process.stderr.write(`  [${e.type}] ${e.id}: ${e.detail}\n`);
    return false;
  }

  const outDir = join(OUT_DIR, name);                        // -> <out>/<name>/
  mkdirSync(outDir, { recursive: true });
  const svg = composeSVG(spec);
  const svgPath = join(outDir, `${name}.svg`), pngPath = join(outDir, `${name}.png`);
  writeFileSync(svgPath, svg + '\n');
  if (!canRaster) { console.log('built', name, '->', svgPath); return true; }
  try {
    writeFileSync(pngPath, renderSVG(svg, SCALE));
    if (opt.outline) writeFileSync(join(outDir, `${name}.outlined.svg`), renderSVG(svg, 1, 'svg'));
    const steps = opt.steps ? buildSteps(spec, name, outDir) : [];
    built.push({ name, title: spec.title ?? name, images: steps.length ? steps : [pngPath] });
  } catch (e) {
    process.stderr.write(`✗ ${name} — render failed (SVG: ${svgPath}): ${e.message}\n`);
    return false;
  }
  console.log('built', name, '->', svgPath, '+', pngPath);
  return true;
}

// One PNG per step, all the same size, the last one equal to the full figure.
function buildSteps(spec, name, outDir) {
  const steps = stepsOf(spec);
  if (!steps.length) { process.stderr.write(`⚠ ${name} — --steps: no badges, nothing to split\n`); return []; }
  const file = (i) => join(outDir, `${name}.step-${String(i).padStart(2, '0')}.png`);
  // a shorter figure must not leave images of an earlier build behind
  for (let i = steps.length + 1; existsSync(file(i)); i++) rmSync(file(i));
  steps.forEach((show, i) => writeFileSync(file(i + 1), renderSVG(composeSVG(spec, show), SCALE)));
  console.log(`      ${steps.length} steps -> ${file(1)} …`);
  return steps.map((_, i) => file(i + 1));
}

let failed = 0;
for (const specPath of specs) if (!(await build(specPath))) failed++;
// a page with a figure missing would be shared as if it were complete
if (opt.share && (failed || !share(built, specs))) { if (failed) process.stderr.write('✗ not shared\n'); process.exit(1); }
if (!opt.watch) process.exit(failed ? 1 : 0);

// --watch: rebuild a spec when it is saved. Watches folders, because editors replace files.
console.log('watching — Ctrl-C to stop');
const pending = new Map();
let queue = Promise.resolve(), version = 0;
const rebuild = (specPath) => {
  queue = queue.then(() => build(specPath, `?v=${++version}`))
    .catch((e) => process.stderr.write(`✗ ${basename(specPath)} — ${e.message}\n`));   // half-typed spec: wait for the next save
};
for (const dir of new Set(specs.map((p) => dirname(p)))) {
  watch(dir, (_event, file) => {
    const specPath = specs.find((p) => p === join(dir, String(file)));
    if (!specPath) return;
    clearTimeout(pending.get(specPath));
    pending.set(specPath, setTimeout(() => existsSync(specPath) && rebuild(specPath), 100));
  });
}
