// Shared SVG -> PNG rasterizer for the figure toolchain.
// One code path for both the icon previews (assets/render_pngs.mjs) and composed
// diagrams (build_figures.mjs). Uses `rsvg-convert` (librsvg, Homebrew) — a lightweight
// native rasterizer — instead of a full headless Chromium. The
// bundled Patrick Hand is handed to it through a private fontconfig file: text renders
// in the house font without installing it.

import { execFileSync } from 'node:child_process';
import { existsSync, mkdtempSync, writeFileSync, readFileSync, rmSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const FONTS = join(dirname(fileURLToPath(import.meta.url)), '..', 'assets', 'fonts');

// The system config stays included: it supplies fallback glyphs Patrick Hand lacks.
function fontconfigXml() {
  const xml = (s) => s.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
  const system = [
    process.env.FONTCONFIG_FILE,
    '/opt/homebrew/etc/fonts/fonts.conf',
    '/usr/local/etc/fonts/fonts.conf',
    '/etc/fonts/fonts.conf',
  ].find((p) => p && existsSync(p));
  return `<?xml version="1.0"?>
<!DOCTYPE fontconfig SYSTEM "fonts.dtd">
<fontconfig>
  ${system ? `<include>${xml(system)}</include>` : ''}
  <dir>${xml(FONTS)}</dir>
</fontconfig>
`;
}

// Resolve the rsvg-convert binary across macOS (Homebrew) and Linux (apt/dnf/path).
// Returns an absolute path or the bare name if found on PATH; null if unavailable.
export function findRsvg() {
  const candidates = [
    // macOS Homebrew (Apple Silicon + Intel)
    '/opt/homebrew/bin/rsvg-convert',
    '/usr/local/bin/rsvg-convert',
    // Linux (librsvg2-bin / librsvg2-tools) + plain PATH fallback
    '/usr/bin/rsvg-convert',
    '/usr/local/bin/rsvg-convert',
    'rsvg-convert',
  ];
  for (const c of candidates) {
    try {
      execFileSync(c, ['--version'], { stdio: 'ignore' });
      return c;
    } catch { /* try next */ }
  }
  return null;
}

export function svgSize(svg) {
  const m = svg.match(/viewBox="([\d.\s-]+)"/);
  if (m) { const [, , w, h] = m[1].trim().split(/\s+/).map(Number); return { w, h }; }
  const w = Number((svg.match(/\bwidth="(\d+)/) || [])[1]) || 120;
  const h = Number((svg.match(/\bheight="(\d+)/) || [])[1]) || 120;
  return { w, h };
}

// Render one SVG string: `png` (transparent, at `scale`x) or `svg` with all text turned into
// shapes, which looks the same everywhere without the font but can't be edited as text.
// Returns a Buffer. rsvg-convert does not write PNG to stdout (-o - yields an empty
// file), so we round-trip through a temp dir. Throws if rsvg-convert is unavailable
// or the render fails.
export function renderSVG(svg, scale = 4, format = 'png') {
  const rsvg = findRsvg();
  if (!rsvg) {
    throw new Error(
      "rsvg-convert not found. Install it: brew install librsvg (macOS) or " +
      "apt install librsvg2-bin / dnf install librsvg2-tools (Linux). " +
      "This replaced the old Playwright/Chromium dependency."
    );
  }
  const dir = mkdtempSync(join(tmpdir(), 'figure-rsvg-'));
  const inSvg = join(dir, 'in.svg');
  const outFile = join(dir, `out.${format}`);
  const fontConf = join(dir, 'fonts.conf');
  try {
    writeFileSync(inSvg, svg);
    writeFileSync(fontConf, fontconfigXml());
    execFileSync(rsvg, ['-z', String(scale), '-f', format, '-o', outFile, inSvg], {
      stdio: 'pipe',
      // macOS pango defaults to CoreText, which only sees installed fonts.
      env: { ...process.env, FONTCONFIG_FILE: fontConf, PANGOCAIRO_BACKEND: 'fc' },
    });
    return readFileSync(outFile);
  } finally {
    rmSync(dir, { recursive: true, force: true });
  }
}
