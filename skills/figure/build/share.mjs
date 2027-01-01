// Shared figures: one self-contained page, uploaded with the visualize skill's launcher.

import { spawnSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { existsSync, readFileSync, writeFileSync } from 'node:fs';
import { basename, dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { esc } from './compose.mjs';

const VISUALIZE = join(dirname(fileURLToPath(import.meta.url)), '..', '..', 'visualize', 'visualize');

// Names on the store are global, and sharing a taken name replaces that page. The hash of the
// spec paths keeps the link the same for the same specs and apart from everyone else's.
export function shareSlug(name, specPaths) {
  const clean = name.toLowerCase().replace(/[^a-z0-9]+/g, '-').slice(0, 18).replace(/^-+|-+$/g, '');
  const hash = createHash('sha256').update(specPaths.join('\n')).digest('hex').slice(0, 8);
  return ['fig', clean, hash].filter(Boolean).join('-');
}

const CSS = `body{margin:0;background:#faf8f4;color:#2f2f2f;font:17px/1.55 Georgia,serif}
main{max-width:1180px;margin:0 auto;padding:32px 20px 64px}
section+section{margin-top:56px} img{display:block;width:100%;height:auto} img[hidden]{display:none}
.bar{display:flex;align-items:center;gap:12px;margin:0 0 16px}
button{font:inherit;min-height:44px;padding:8px 20px;background:#fff;color:inherit;border:1px solid #8a867d;border-radius:6px;cursor:pointer}
button:disabled{color:#77736b;border-color:#e2ded5;cursor:default}`;

const SCRIPT = `for (const s of document.querySelectorAll('.steps')) {
  const imgs = [...s.querySelectorAll('img')], back = s.querySelector('.back'), next = s.querySelector('.next');
  let at = 0;
  const show = (i) => {
    at = i;
    imgs.forEach((img, k) => { img.hidden = k !== at; });
    s.querySelector('.pos').textContent = (at + 1) + ' / ' + imgs.length;
    back.disabled = at === 0;
    next.disabled = at === imgs.length - 1;
  };
  back.onclick = () => show(at - 1);
  next.onclick = () => show(at + 1);
  show(0);
}`;

// `figures`: [{ name, title, images: [png path, …] }]; more than one image = click through the steps.
export function sharePage(figures) {
  const sections = figures.map(({ name, title, images }) => {
    const steps = images.length > 1;
    const imgs = images.map((path, i) => `<img src="data:image/png;base64,${readFileSync(path).toString('base64')}" `
      + `alt="${esc(title)}${steps ? ` (${i + 1} / ${images.length})` : ''}"${i ? ' hidden' : ''}>`).join('\n');
    const bar = steps ? `<div class="bar"><button type="button" class="back">Back</button>`
      + `<button type="button" class="next">Next</button><span class="pos" aria-live="polite"></span></div>\n` : '';
    return `<section${steps ? ' class="steps"' : ''} data-cmt="${esc(name)}">\n${bar}${imgs}\n</section>`;
  });
  const script = figures.some((f) => f.images.length > 1) ? `<script>\n${SCRIPT}\n</script>` : '';
  return `<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>${esc(figures.map((f) => f.title).join(', '))}</title>
<style>${CSS}</style></head><body><main>
${sections.join('\n')}
</main>${script}</body></html>
`;
}

// Write the page next to the first figure and upload it. Returns false if there is no link.
export function share(figures, specPaths) {
  if (!existsSync(VISUALIZE)) {
    process.stderr.write(`✗ share needs the visualize skill next to this one (${VISUALIZE})\n`);
    return false;
  }
  const slug = shareSlug(figures[0].name, specPaths);
  const page = join(dirname(figures[0].images[0]), `${slug}.html`);
  writeFileSync(page, sharePage(figures));
  const run = spawnSync(VISUALIZE, ['share', '--update', '--comments', page], { encoding: 'utf8', stdio: ['ignore', 'pipe', 'pipe'] });
  const url = run.stdout?.trim();
  // A link together with a non-zero exit means: uploaded, but the page lint has remarks.
  if (run.error || run.status !== 0) process.stderr.write(run.error ? `${run.error.message}\n` : run.stderr);
  if (!url) { process.stderr.write('✗ share failed — nothing was uploaded\n'); return false; }
  console.log(`comments: visualize comments ${page}`);
  console.log(`${url}/${basename(page)}`);
  return true;
}
