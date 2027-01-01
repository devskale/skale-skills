#!/usr/bin/env node
/* visualize build: a page description (JSON) + the views it uses → one self-contained HTML file.
 *
 *   views/theme.css        the shared look
 *   views/<name>/view.js   VIEWS.<name> = { check(data) → problems[], mount(block, data, page) }
 *   views/<name>/view.css  its own rules, each one scoped with .v-<name>
 *
 * A new view is a new folder; nothing here has to change for it.
 * Exit: 0 built · 1 the description has mistakes (all are listed) · 2 usage
 */
import { existsSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { basename, dirname, join, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const DIR = join(dirname(fileURLToPath(import.meta.url)), '..', 'views');
const source = (name) => readFileSync(join(DIR, name, 'view.js'), 'utf8');
const names = () => readdirSync(DIR, { withFileTypes: true }).filter((d) => d.isDirectory() && existsSync(join(DIR, d.name, 'view.js'))).map((d) => d.name).sort();
const intro = (name) => source(name).match(/\/\*([\s\S]*?)\*\//)[1].split('\n').map((l) => l.replace(/^ \* ?/, '').trimEnd()).join('\n').trim();

/** The view objects, loaded without a browser: view files touch the page only inside mount(). */
export function load(list = names()) {
  const VIEWS = {};
  for (const name of list) new Function('VIEWS', source(name))(VIEWS);
  return VIEWS;
}

export function problemsOf(page) {
  const bad = [], known = names();
  for (const key of ['title', 'lead', 'source']) if (typeof page[key] !== 'string' || !page[key].trim()) bad.push(`"${key}" is missing`);
  if (!['light', 'dark', 'auto', undefined].includes(page.theme)) bad.push(`theme "${page.theme}": use light, dark or auto`);
  if (!Array.isArray(page.blocks) || !page.blocks.length) return [...bad, '"blocks" is missing or empty'];
  const views = load();
  page.blocks.forEach((b, i) => {
    const where = `block ${i + 1}${b.view ? ` (${b.view})` : ''}`;
    if (!known.includes(b.view)) bad.push(`${where}: unknown view, use ${known.join(', ')}`);
    else for (const p of views[b.view].check(b)) bad.push(`${where}: ${p}`);
  });
  return bad;
}

const text = (s) => String(s).replaceAll('&', '&amp;').replaceAll('<', '&lt;').replaceAll('>', '&gt;').replaceAll('"', '&quot;');
// plain text, but [label](https://…) becomes a link
const linked = (s) => text(s).replace(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/g, '<a href="$2">$1</a>');

function themeCss(theme = 'light') {
  const css = readFileSync(join(DIR, 'theme.css'), 'utf8');
  const [, dark] = css.match(/\/\* @dark[\s\S]*?\*\/\s*\.dark-tokens(\{[\s\S]*?\})\s*\/\* @end \*\//);
  const rule = { light: '', dark: `:root${dark}`, auto: `@media (prefers-color-scheme:dark){ :root${dark} }` }[theme];
  return css.replace(/\/\* @dark[\s\S]*?\/\* @end \*\//, () => rule);
}

/* Runs in the page: one section per block. */
function show(PAGE, VIEWS) {
  const make = (tag, cls, words) => { const e = document.createElement(tag); if (cls) e.className = cls; if (words) e.textContent = words; return e; };
  const root = document.getElementById('blocks'), seen = {};
  for (const data of PAGE.blocks) {
    const section = make('section', `block v-${data.view}${data.half ? ' half' : ''}`), head = make('div', 'head');
    seen[data.view] = (seen[data.view] || 0) + 1;
    section.dataset.cmt = `${data.view}-${seen[data.view]}`; // stable anchor for comments
    if (data.title || data.text) {
      const words = make('div');
      if (data.title) words.append(make('h2', '', data.title));
      if (data.text) words.append(make('p', '', data.text));
      head.append(words);
    }
    section.append(head);
    root.append(section);
    VIEWS[data.view].mount({ section, head, make }, data, PAGE);
  }
}

export function build(page) {
  const used = [...new Set(page.blocks.map((b) => b.view))];
  const css = [themeCss(page.theme), ...used.map((n) => readFileSync(join(DIR, n, 'view.css'), 'utf8'))].join('\n');
  return `<!doctype html>
<html lang="${text(page.lang || 'en')}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>${text(page.title)}</title>
<style>
${css}</style>
</head>
<body>
<main>
<header data-cmt="intro"><h1>${text(page.title)}</h1><p class="lead">${linked(page.lead)}</p></header>
<div id="blocks"></div>
<footer>${linked(page.source)}</footer>
</main>
<script>
const PAGE = ${JSON.stringify(page, null, 1).replaceAll('<', '\\u003c')};
const VIEWS = {};
</script>
<script>
${used.map(source).join('\n').replaceAll('</script', '<\\/script')}
(${show})(PAGE, VIEWS);
</script>
</body>
</html>
`;
}

function main(args) {
  if (args[0] === '--views') {
    if (args[1] && !names().includes(args[1])) { console.error(`visualize views: no view "${args[1]}" (${names().join(', ')})`); return 2; }
    console.log(args[1] ? intro(args[1]) : names().map((n) => intro(n).split('\n')[0]).join('\n'));
    if (!args[1]) console.log('\nData format of one view: visualize views <name>');
    return 0;
  }
  const [file, out] = args;
  if (!file || args.length > 2) { console.error('visualize build: usage: build <page.json> [out.html]'); return 2; }
  if (!existsSync(file)) { console.error(`visualize build: not a file: ${file}`); return 2; }
  let page;
  try { page = JSON.parse(readFileSync(file, 'utf8')); } catch (e) { console.error(`visualize build: ${basename(file)} is not valid JSON: ${e.message}`); return 1; }
  const bad = problemsOf(page);
  if (bad.length) { console.error(`visualize build: nothing written, ${bad.length} mistake(s) in ${basename(file)}:\n${bad.map((b) => `  ${b}`).join('\n')}`); return 1; }
  const target = resolve(out || file.replace(/(\.json)?$/, '.html'));
  writeFileSync(target, build(page));
  console.log(target);
  return 0;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) process.exitCode = main(process.argv.slice(2));
