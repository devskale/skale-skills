#!/usr/bin/env node
/* visualize look: open a page in a hidden Chrome, press its buttons, report what a reader would
 * stumble over, and save pictures for the agent to judge.
 *
 * The other gates read the markup; this one sees the rendered page. Each run starts its own
 * headless Chrome with a throwaway profile, talks to it over a pipe (no port, no dependency)
 * and closes only that process. Browsers that are already open are never touched.
 *
 * Exit: 0 nothing found · 1 problems · 2 usage · 3 could not look (no Chrome, Chrome failed)
 */
import { spawn } from 'node:child_process';
import { accessSync, constants, existsSync, mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { homedir, tmpdir } from 'node:os';
import { basename, delimiter, join, resolve } from 'node:path';
import { pathToFileURL } from 'node:url';

const SIZES = [
  { name: 'desktop', width: 1280, height: 900, scale: 1, mobile: false, tallest: 5000 },
  { name: 'phone', width: 390, height: 844, scale: 1.5, mobile: true, tallest: 3000 },
];
const MAX_CLICKS = 25;
// Some Chrome builds on macOS end a headless run by themselves after about 30 s, so each size gets
// its own Chrome and stays well below that: stop pressing at PRESS_MS, stop waiting at WAIT_MS.
const PRESS_MS = 15_000, WAIT_MS = 22_000, DEADLINE_MS = 27_000;

function findChrome() {
  const wanted = process.env.VISUALIZE_CHROME;
  if (wanted) return existsSync(wanted) ? wanted : null;
  const fixed = [
    '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    '/Applications/Chromium.app/Contents/MacOS/Chromium',
    '/Applications/Brave Browser.app/Contents/MacOS/Brave Browser',
    join(process.env.PROGRAMFILES || 'C:\\Program Files', 'Google\\Chrome\\Application\\chrome.exe'),
  ];
  const names = ['google-chrome', 'google-chrome-stable', 'chromium', 'chromium-browser'];
  const onPath = (process.env.PATH || '').split(delimiter).flatMap((dir) => names.map((n) => join(dir, n)));
  return [...fixed, ...onPath].find((p) => { try { accessSync(p, constants.X_OK); return true; } catch { return false; } }) || null;
}

/** One headless Chrome over --remote-debugging-pipe: JSON messages separated by NUL. */
function launch(chrome) {
  const profile = mkdtempSync(join(tmpdir(), 'visualize-look-'));
  const args = ['--headless=new', '--remote-debugging-pipe', `--user-data-dir=${profile}`, '--no-first-run', '--no-default-browser-check',
    '--disable-extensions', '--disable-background-networking', '--disable-sync', '--mute-audio', '--hide-scrollbars', 'about:blank'];
  if (process.getuid?.() === 0) args.unshift('--no-sandbox'); // Chrome refuses to start as root otherwise
  const child = spawn(chrome, args, { stdio: ['ignore', 'ignore', 'ignore', 'pipe', 'pipe'] });
  const waiting = new Map(), listeners = [];
  let id = 0, rest = Buffer.alloc(0), gone = null;
  const fail = (why) => { gone = new Error(why); for (const w of waiting.values()) w.reject(gone); waiting.clear(); };
  child.on('error', (e) => fail(`Chrome did not start: ${e.message}`));
  const exited = new Promise((done) => child.on('exit', (code) => { fail(`Chrome ended (exit ${code})`); done(); }));
  child.stdio[3].on('error', () => {}); // the exit handler reports a closed pipe
  child.stdio[4].on('data', (chunk) => {
    rest = Buffer.concat([rest, chunk]);
    for (let end = rest.indexOf(0); end >= 0; end = rest.indexOf(0)) {
      const msg = JSON.parse(rest.subarray(0, end).toString('utf8'));
      rest = rest.subarray(end + 1);
      const w = waiting.get(msg.id);
      if (!w) { for (const l of listeners) l(msg); continue; }
      waiting.delete(msg.id);
      if (msg.error) w.reject(new Error(`${w.method}: ${msg.error.message}`)); else w.resolve(msg.result);
    }
  });
  const send = (method, params = {}, sessionId) => new Promise((ok, reject) => {
    if (gone) { reject(gone); return; }
    waiting.set(++id, { resolve: ok, reject, method });
    child.stdio[3].write(JSON.stringify({ id, method, params, sessionId }) + '\0');
  });
  const close = async () => {
    send('Browser.close').catch(() => {});
    const timer = setTimeout(() => child.kill('SIGKILL'), 3000);
    await exited;
    clearTimeout(timer);
    rmSync(profile, { recursive: true, force: true, maxRetries: 5, retryDelay: 100 });
  };
  return { send, on: (f) => listeners.push(f), close };
}

/* ── the functions below run inside the page ─────────────────────────────── */

/** Before any page code: a page under test must not open windows or print. */
function guard() {
  window.open = () => null;
  window.print = () => {};
}

/** Wait until fonts are in, animations are over and the page stops changing, `most` ms at most. */
async function settle(most) {
  await document.fonts?.ready;
  let changed = performance.now();
  const seen = new MutationObserver(() => { changed = performance.now(); });
  seen.observe(document.documentElement, { subtree: true, childList: true, attributes: true, characterData: true });
  const start = performance.now();
  const moving = () => document.getAnimations().some((a) => a.playState === 'running' && a.effect?.getComputedTiming().endTime !== Infinity);
  while (performance.now() - start < most && (performance.now() - changed < 600 || moving())) await new Promise((r) => setTimeout(r, 100));
  seen.disconnect();
}

function measure() {
  const W = document.documentElement.clientWidth, problems = [], notes = [];
  const short = (s) => { const t = s.replace(/\s+/g, ' ').trim(); return t.length > 40 ? `${t.slice(0, 39)}…` : t; };
  const nameOf = (el) => {
    const cls = typeof el.className === 'string' ? el.className : el.className?.baseVal || '';
    const first = cls.trim().split(/\s+/)[0];
    return el.tagName.toLowerCase() + (el.id ? `#${el.id}` : first ? `.${first}` : '');
  };
  const list = (items) => items.slice(0, 4).join(' · ') + (items.length > 4 ? ` · and ${items.length - 4} more` : '');
  const shown = (el) => el.checkVisibility({ opacityProperty: true, visibilityProperty: true });
  const styles = new Map();
  const style = (el) => { if (!styles.has(el)) styles.set(el, getComputedStyle(el)); return styles.get(el); };

  // every visible piece of text, one entry per line box
  const texts = [], cut = new Map(), tiny = new Map(), outside = new Set();
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode(); node; node = walker.nextNode()) {
    const el = node.parentElement;
    if (!node.data.trim() || !el || el.closest('script,style,noscript,template,title,desc,option') || !shown(el)) continue;
    const range = document.createRange();
    range.selectNodeContents(node);
    const ctm = el instanceof SVGElement && el.getScreenCTM ? el.getScreenCTM() : null;
    const turned = ctm && (Math.abs(ctm.b) > 0.01 || Math.abs(ctm.c) > 0.01); // the box of slanted text says little
    const label = short(node.data);
    let floats = false;
    for (const r of range.getClientRects()) {
      if (r.width < 2 || r.height < 2) continue;
      const box = { l: r.left, r: r.right, t: r.top, b: r.bottom };
      let hidden = false, lost = 0;
      for (let p = el; p; p = p.parentElement) {
        const s = style(p);
        if (s.position === 'fixed' || s.position === 'sticky') floats = true;
        if (p === document.body || p === document.documentElement || (s.overflowX === 'visible' && s.overflowY === 'visible')) continue;
        if (s.display === 'inline') continue;
        const c = p.getBoundingClientRect();
        if (c.width < 3 || c.height < 3) { hidden = true; break; } // text for screen readers only
        const scrolls = /auto|scroll/.test(s.overflowX + s.overflowY), meant = s.textOverflow === 'ellipsis' || s.webkitLineClamp !== 'none';
        if (!scrolls && !meant) lost = Math.max(lost, c.left - box.l, box.r - c.right, (c.top - box.t) - r.height * 0.2, (box.b - c.bottom) - r.height * 0.2);
        box.l = Math.max(box.l, c.left); box.r = Math.min(box.r, c.right); box.t = Math.max(box.t, c.top); box.b = Math.min(box.b, c.bottom);
        if (box.r - box.l < 2 || box.b - box.t < 2) { hidden = true; if (p instanceof SVGElement) outside.add(label); break; }
      }
      if (hidden) continue;
      if (box.l < -2 && box.r > 2) lost = Math.max(lost, -box.l);
      if (/hidden|clip/.test(style(document.body).overflowX + style(document.documentElement).overflowX) && box.r > W + 2 && box.l < W) lost = Math.max(lost, box.r - W);
      if (lost > 2 && !turned) cut.set(label, el);
      const size = parseFloat(style(el).fontSize) * (ctm ? Math.hypot(ctm.a, ctm.b) : 1);
      if (size < 8.5) tiny.set(label, size);
      if (!turned) texts.push({ node, label, floats, ...box });
    }
  }
  if (!texts.length && !document.querySelector('canvas,img,svg,video')) problems.push('the page is empty');
  if (outside.size) problems.push(`outside the drawing, nobody can see it: ${list([...outside].map((t) => `“${t}”`))}`);
  if (cut.size) problems.push(`text cut off: ${list([...cut].map(([t, el]) => `“${t}” in ${nameOf(el)}`))}`);

  texts.sort((a, b) => a.t - b.t);
  const clash = new Set();
  for (let i = 0; i < texts.length; i++) {
    for (let j = i + 1; j < texts.length && texts[j].t < texts[i].b; j++) {
      const a = texts[i], b = texts[j];
      if (a.node === b.node || a.floats !== b.floats) continue;
      const wide = Math.min(a.r, b.r) - Math.max(a.l, b.l), high = Math.min(a.b, b.b) - Math.max(a.t, b.t);
      if (wide > 3 && high > 0.4 * Math.min(a.b - a.t, b.b - b.t)) clash.add(`“${a.label}” and “${b.label}”`);
    }
  }
  if (clash.size) problems.push(`text on top of text: ${list([...clash])}`);

  const wider = document.documentElement.scrollWidth - W;
  if (wider > 1) {
    const inScroller = (el) => { for (let p = el.parentElement; p && p !== document.body; p = p.parentElement) if (style(p).overflowX !== 'visible') return true; return false; };
    const out = [...document.body.querySelectorAll('*')].filter((el) => shown(el) && el.getBoundingClientRect().right + scrollX > W + 1 && !inScroller(el));
    const deepest = out.filter((el) => !out.some((o) => o !== el && el.contains(o)));
    problems.push(`scrolls sideways by ${wider}px: ${list([...new Set(deepest.map(nameOf))]) || 'cause not found'}`);
  }
  const broken = [...document.images].filter((i) => i.complete && !i.naturalWidth && i.getAttribute('src'));
  if (broken.length) problems.push(`picture missing: ${list(broken.map((i) => i.alt || short(i.getAttribute('src'))))}`);
  if (tiny.size) notes.push(`very small text (under 8.5px): ${list([...tiny].map(([t, s]) => `“${t}” ${s.toFixed(1)}px`))}`);
  return { problems, notes, height: Math.ceil(document.documentElement.scrollHeight) };
}

/** Press the n-th button that was there at the start. Links and form submits are left alone. */
async function press(n) {
  const all = (window.__lookButtons ||= [...document.querySelectorAll('button,summary,[role=button],[role=tab],input[type=checkbox],input[type=radio]')]
    .filter((b) => !b.disabled && !b.closest('a[href]') && !(b.form && b.type === 'submit')));
  const b = all[n];
  if (!b) return null;
  const label = (b.getAttribute('aria-label') || b.innerText || b.labels?.[0]?.innerText || b.id || b.tagName).replace(/\s+/g, ' ').trim().slice(0, 40);
  if (!b.isConnected || !b.checkVisibility({ visibilityProperty: true })) return { label, total: all.length, effect: null };
  let effect = false;
  const scroll = scrollY, checked = b.checked, seen = new MutationObserver(() => { effect = true; });
  seen.observe(document.documentElement, { subtree: true, childList: true, attributes: true, characterData: true });
  b.click();
  await new Promise((r) => setTimeout(r, 120));
  seen.disconnect();
  return { label, total: all.length, effect: effect || scrollY !== scroll || b.checked !== checked || document.getAnimations().length > 0 };
}

/* ── one window size ─────────────────────────────────────────────────────── */

async function look(chrome, url, size, outDir) {
  const started = Date.now(), age = () => Date.now() - started;
  const { targetId } = await chrome.send('Target.createTarget', { url: 'about:blank' });
  const { sessionId } = await chrome.send('Target.attachToTarget', { targetId, flatten: true });
  const send = (method, params) => chrome.send(method, params, sessionId);
  const errors = new Set(), missing = new Set(), requests = new Map();
  let loaded;
  const load = new Promise((done) => { loaded = done; });
  chrome.on((m) => {
    if (m.sessionId !== sessionId) return;
    const p = m.params;
    if (m.method === 'Page.loadEventFired') loaded();
    else if (m.method === 'Page.javascriptDialogOpening') send('Page.handleJavaScriptDialog', { accept: false }).catch(() => {});
    else if (m.method === 'Runtime.exceptionThrown') errors.add((p.exceptionDetails.exception?.description || p.exceptionDetails.text).split('\n')[0]);
    else if (m.method === 'Runtime.consoleAPICalled' && p.type === 'error') errors.add(`console: ${p.args.map((a) => a.value ?? a.description ?? '').join(' ').split('\n')[0]}`);
    else if (m.method === 'Network.requestWillBeSent') requests.set(p.requestId, p.request.url);
    else if (m.method === 'Network.responseReceived' && p.response.status >= 400) missing.add(`${p.response.url.slice(0, 120)} (${p.response.status})`);
    else if (m.method === 'Network.loadingFailed' && !p.canceled) missing.add(`${(requests.get(p.requestId) || 'a file').slice(0, 120)} (${p.errorText})`);
  });
  const run = async (fn, ...args) => {
    const r = await send('Runtime.evaluate', { expression: `(${fn})(${args.map((a) => JSON.stringify(a)).join(',')})`, awaitPromise: true, returnByValue: true });
    if (r.exceptionDetails) throw new Error(`${fn.name}: ${r.exceptionDetails.exception?.description || r.exceptionDetails.text}`);
    return r.result.value;
  };
  const quiet = () => run(settle, Math.max(300, Math.min(8000, WAIT_MS - age())));
  const picture = async (label, height) => {
    const file = join(outDir, `${label}.png`), shown = Math.min(Math.max(height, size.height), size.tallest);
    const { data } = await send('Page.captureScreenshot', { format: 'png', captureBeyondViewport: true, clip: { x: 0, y: 0, width: size.width, height: shown, scale: 1 } });
    writeFileSync(file, Buffer.from(data, 'base64'));
    return shown < height ? `${file} (top ${shown} of ${height}px)` : file;
  };

  await Promise.all(['Page.enable', 'Runtime.enable', 'Network.enable'].map((m) => send(m)));
  await send('Emulation.setDeviceMetricsOverride', { width: size.width, height: size.height, deviceScaleFactor: size.scale, mobile: size.mobile });
  await send('Page.addScriptToEvaluateOnNewDocument', { source: `(${guard})()` });
  const { errorText } = await send('Page.navigate', { url });
  if (errorText) throw new Error(`the page did not open: ${errorText}`);
  await Promise.race([load, new Promise((done) => setTimeout(done, 8000))]);
  await quiet();

  const first = await run(measure), problems = [...first.problems], notes = [...first.notes];
  const pictures = [await picture(size.name, first.height)];
  const dead = [];
  let clicked = 0, total = 0;
  const again = async (when) => {
    const now = await run(measure);
    for (const p of now.problems) if (!problems.some((old) => old.replace(/ \(after .*/, '') === p)) problems.push(`${p} (after ${when})`);
    return now;
  };
  let n = 0;
  for (; n < MAX_CLICKS && age() < PRESS_MS; n++) {
    const before = errors.size, hit = await run(press, n);
    if (!hit) break;
    total = hit.total;
    if (hit.effect === null) continue;
    clicked++;
    if (!hit.effect) dead.push(`“${hit.label}”`);
    if (errors.size > before) problems.push(`pressing “${hit.label}” causes an error`);
    if (clicked === 1 && hit.effect) {
      await quiet();
      const now = await again(`pressing “${hit.label}”`);
      pictures.push(await picture(`${size.name}-pressed`, now.height));
    }
  }
  if (clicked > 1) { await quiet(); await again('pressing the buttons'); }
  if (dead.length) notes.push(`nothing visible happens on: ${dead.slice(0, 4).join(' · ')}${dead.length > 4 ? ` · and ${dead.length - 4} more` : ''}`);
  if (total > n) notes.push(`pressed only the first ${n} of ${total} buttons`);
  if (errors.size) problems.unshift(...[...errors].slice(0, 5).map((e) => `error: ${e}`));
  if (missing.size) problems.push(...[...missing].slice(0, 5).map((u) => `did not load: ${u}`));
  await chrome.send('Target.closeTarget', { targetId });
  return { size: size.name, width: size.width, height: size.height, clicked, problems, notes, pictures };
}

async function main() {
  const args = process.argv.slice(2), json = args[0] === '--json';
  if (json) args.shift();
  if (args.length !== 1 || !existsSync(args[0])) {
    console.error(args.length === 1 ? `visualize look: not a file: ${args[0]}` : 'visualize look: expected one file (usage: look [--json] <file.html>)');
    return 2;
  }
  const file = resolve(args[0]), chromePath = findChrome();
  if (!chromePath) {
    console.error('visualize look: no Chrome or Chromium found, so the page was NOT looked at (set VISUALIZE_CHROME to its path)');
    return 3;
  }
  const outDir = join(process.env.XDG_CACHE_HOME || join(homedir(), '.cache'), 'generated', 'look', basename(file).replace(/\.html?$/i, ''));
  mkdirSync(outDir, { recursive: true });
  for (const s of SIZES) for (const end of ['', '-pressed']) rmSync(join(outDir, `${s.name}${end}.png`), { force: true });
  const inOwnChrome = async (size) => {
    const chrome = launch(chromePath);
    let timer;
    const late = new Promise((_, reject) => { timer = setTimeout(() => reject(new Error(`gave up after ${DEADLINE_MS / 1000} s`)), DEADLINE_MS); });
    try { return await Promise.race([late, look(chrome, pathToFileURL(file).href, size, outDir)]); } finally {
      clearTimeout(timer);
      await chrome.close();
    }
  };
  const runs = await Promise.allSettled(SIZES.map(inOwnChrome)); // all of them: every Chrome must be closed before we leave
  const failed = runs.find((r) => r.status === 'rejected');
  if (failed) {
    console.error(`visualize look: ${failed.reason.message}; the page was NOT fully looked at`);
    return 3;
  }
  const results = runs.map((r) => r.value);
  const count = results.reduce((n, r) => n + r.problems.length, 0);
  if (json) { console.log(JSON.stringify({ ok: count === 0, file, sizes: results }, null, 2)); return count ? 1 : 0; }
  for (const r of results) {
    console.log(`look ${r.size} ${r.width}×${r.height}: ${r.problems.length ? `${r.problems.length} problem(s)` : 'OK'}${r.clicked ? `, ${r.clicked} button(s) pressed` : ''}`);
    for (const p of r.problems) console.log(`  problem  ${p}`);
    for (const n of r.notes) console.log(`  note     ${n}`);
  }
  console.log('Now view these pictures; only you can judge the layout:');
  for (const p of results.flatMap((r) => r.pictures)) console.log(`  ${p}`);
  return count ? 1 : 0;
}

process.exitCode = await main();
