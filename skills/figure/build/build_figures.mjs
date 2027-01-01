#!/usr/bin/env node
// Build every figure spec into a matching SVG + PNG, consistently.
//
//   node build/build_figures.mjs [--outline] [spec.fig.mjs ...]   (specs may live in any project)
//
// --outline also writes <name>.outlined.svg: text as shapes, so no font is needed to view it.
//
// With no args it builds every *.fig.mjs under diagrams/, RECURSIVELY — specs are
// organised in per-topic subfolders (e.g. diagrams/architectures/). Each spec module
// default-exports a spec object (see compose.mjs). Rendered images (.svg + .png) are
// written to a dedicated OUTPUT dir, NOT next to the spec, so the skill's diagrams/
// stays clean. Output dir is XDG-standard: $XDG_CACHE_HOME/generated (default
// ~/.cache/generated); override with FIGURE_OUT_DIR.

import { readdirSync, existsSync, writeFileSync, mkdirSync } from 'node:fs';
import { join, dirname, resolve, basename } from 'node:path';
import { homedir } from 'node:os';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { composeSVG } from './compose.mjs';
import { findRsvg, renderSVG } from './raster.mjs';
import { reviewSpec } from './review_figure.mjs';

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
const OUT_DIR = resolveOutDir();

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

const outline = process.argv.includes('--outline');
const args = process.argv.slice(2).filter((a) => a !== '--outline').map((a) => resolve(a));
const specs = args.length ? args : (existsSync(DIAGRAMS) ? findSpecs(DIAGRAMS) : []);

if (!specs.length) { console.log('no *.fig.mjs specs found under diagrams/'); process.exit(0); }

// Only a missing rasterizer makes the PNG optional; a render that fails is a build failure.
const canRaster = findRsvg() !== null;
if (!canRaster) process.stderr.write('⚠ rsvg-convert not found — building SVG only (brew install librsvg / apt install librsvg2-bin)\n');

if (!canRaster && outline) { process.stderr.write('✗ --outline needs rsvg-convert\n'); process.exit(1); }

let failed = 0;
for (const specPath of specs) {
  const mod = await import(pathToFileURL(specPath).href);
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
    failed++;
    continue;
  }

  const outDir = join(OUT_DIR, name);                        // -> <out>/<name>/
  mkdirSync(outDir, { recursive: true });
  const svg = composeSVG(spec);
  const svgPath = join(outDir, `${name}.svg`), pngPath = join(outDir, `${name}.png`);
  writeFileSync(svgPath, svg + '\n');
  if (!canRaster) { console.log('built', name, '->', svgPath); continue; }
  try {
    writeFileSync(pngPath, renderSVG(svg, SCALE));
    if (outline) writeFileSync(join(outDir, `${name}.outlined.svg`), renderSVG(svg, 1, 'svg'));
  } catch (e) {
    process.stderr.write(`✗ ${name} — render failed (SVG: ${svgPath}): ${e.message}\n`);
    failed++;
    continue;
  }
  console.log('built', name, '->', svgPath, '+', pngPath);
}
if (failed) process.exit(1);
