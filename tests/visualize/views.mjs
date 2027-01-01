// The views without a browser: data checks, the impact simulation, the flow layout, the builder.
import { readFileSync, readdirSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const skill = join(dirname(fileURLToPath(import.meta.url)), '../../skills/visualize');
const { build, load, problemsOf } = await import(join(skill, 'scripts/build.mjs'));
const VIEWS = load();
const example = (name) => JSON.parse(readFileSync(join(skill, 'examples', `${name}.json`), 'utf8'));

const check = (name, got, want) => {
  const [g, w] = [got, want].map((x) => JSON.stringify(x));
  console.log(g === w ? `PASS ${name}` : `${name}: got ${g}, want ${w}`);
};
const graph = (parts) => ({ ...VIEWS.impact.model({ parts }), problems: VIEWS.impact.check({ columns: ['things', 'base', 'more'], parts }) });
const states = (g, off) => Object.fromEntries(Object.entries(g.simulate(new Set(off))).map(([id, r]) => [id, r.state]));

const g = graph({
  hard: { col: 0, needs: ['a'] },
  either: { col: 0, oneOf: ['a', ['b', 'c']] },
  feature: { col: 0, uses: { b: ['sharing', 'c'] } },
  chain: { col: 0, needs: ['hard'] },
  a: { col: 1 }, b: { col: 1 }, c: { col: 2 },
});
check('nothing off', Object.values(states(g, [])).every((s) => s === 'ok'), true);
check('needs, chain and one option gone', states(g, ['a']), { hard: 'stops', either: 'partly', feature: 'ok', chain: 'stops', a: 'off', b: 'ok', c: 'ok' });
check('a group of options needs all its parts', states(g, ['c']).either, 'partly');
check('no option left', states(g, ['a', 'c']).either, 'stops');
check('a feature also needs its extra parts', g.simulate(new Set(['c'])).feature, { state: 'partly', why: ['loses sharing'] });
check('ranking: worst first, harmless left out', g.ranking().map((r) => [r.id, r.stops, r.partly]), [['a', 2, 1], ['b', 0, 2], ['c', 0, 2]]);

const circle = graph({ x: { col: 0, needs: ['y'] }, y: { col: 0, needs: ['x', 'base'] }, base: { col: 1 } });
check('a circle runs while its base does', states(circle, []), { x: 'ok', y: 'ok', base: 'ok' });
check('a circle stops with its base', states(circle, ['base']), { x: 'stops', y: 'stops', base: 'off' });

check('unknown parts and columns are named', graph({ x: { col: 7, needs: ['typo'] } }).problems, ['part x: no column 7', 'part x: unknown part "typo"']);

const skills = VIEWS.impact.model(example('impact').blocks[0]);
const top = skills.ranking()[0];
check('example headline is true (uv stops six)', [top.id, top.stops], ['uv', 6]);
const order = () => JSON.stringify(skills.arrange(skills.edgesOf()));
check('same data, same layout', order() === order(), true);

const step = ['k', 'x'];
const flow = (ids, lines) => VIEWS.flow.layout({ steps: Object.fromEntries(ids.map((id) => [id, step])), lines });
const loop = flow(['a', 'b', 'c'], [['a', 'b'], ['b', 'c'], ['c', 'a']]);
check('flow: a line that leads back is a loop', [loop.ranks, loop.lines.map((l) => l.back)], [[['a'], ['b'], ['c']], [false, false, true]]);
const skip = flow(['a', 'b', 'c'], [['a', 'b'], ['b', 'c'], ['a', 'c']]);
check('flow: a line that skips a rank gets its own lane', [skip.ranks[1].length, skip.lines[2].via.length], [2, 1]);
check('flow: a step can lead to itself', flow(['a'], [['a', 'a']]).lines[0].back, true);

const org = (people) => ({ kinds: { a: ['blue', 'A'], b: ['green', 'B'] }, people });
const chart = VIEWS.orgchart.tree(org({ x: { name: 'X', kind: 'a' }, s: { name: 'S', under: 'x', staff: true }, y: { name: 'Y', under: 'x', kind: 'b' }, z: { name: 'Z', under: 'y' } }));
check('orgchart: staff beside the line, team below', [chart.staff.map((n) => n.id), chart.team.map((n) => n.id), chart.below], [['s'], ['y'], 3]);
check('orgchart: colour comes from the boss', [chart.staff[0].kind, chart.team[0].kids[0].kind], ['a', 'b']);
check('orgchart: two at the top are refused', VIEWS.orgchart.check(org({ x: { name: 'X' }, y: { name: 'Y' } })), ['exactly one person may have no "under", found 2: x, y']);
check('orgchart: a circle is found', VIEWS.orgchart.check(org({ t: { name: 'T' }, x: { name: 'X', under: 'y' }, y: { name: 'Y', under: 'x' } })), ['person x: reports to themselves (x → y → x)', 'person y: reports to themselves (y → x → y)']);
check('orgchart: unknown boss and missing name', VIEWS.orgchart.check(org({ t: { name: 'T' }, x: { under: 'nope', also: ['gone'] } })), ['person x: no name (an open position needs "role" and "open")', 'person x: unknown boss "nope"', 'person x: unknown boss "gone"']);
check('orgchart: an open position needs no name', VIEWS.orgchart.check(org({ t: { name: 'T' }, x: { role: 'Tester', open: true, under: 't' } })), []);

for (const name of readdirSync(join(skill, 'views'), { withFileTypes: true }).filter((d) => d.isDirectory()).map((d) => d.name)) {
  check(`${name}: has check and mount`, [typeof VIEWS[name]?.check, typeof VIEWS[name]?.mount], ['function', 'function']);
  check(`${name}: empty data is refused`, VIEWS[name].check({}).length > 0, true);
  const css = readFileSync(join(skill, 'views', name, 'view.css'), 'utf8').replace(/\/\*[\s\S]*?\*\//g, '').replace(/@media[^{]*\{/g, '');
  const loose = [...css.matchAll(/([^{}]+)\{/g)].flatMap((m) => m[1].split(/,(?![^(]*\))/)).map((s) => s.trim()).filter((s) => s && !s.startsWith(`.v-${name}`));
  check(`${name}: css touches only its own blocks`, loose, []);
}

const page = { title: 'A <b> & "c"', lead: '[site](https://example.com) </script>', source: 's', blocks: [{ view: 'html', html: '<p>x</p></script>' }] };
const html = build(page);
check('build: only the views in use are included', [html.includes('VIEWS.html ='), html.includes('VIEWS.flow =')], [true, false]);
check('build: text cannot break out of the page', [html.includes('<h1>A &lt;b&gt;'), (html.match(/<\/script>/g) || []).length], [true, 2]);
check('build: links in the lead work', html.includes('<a href="https://example.com">site</a>'), true);
check('build: dark and auto', [build({ ...page, theme: 'dark' }).includes('color-scheme:dark'), build({ ...page, theme: 'auto' }).includes('prefers-color-scheme:dark'), html.includes('color-scheme:dark')], [true, true, false]);
check('build: all mistakes at once', problemsOf({ title: 'x', theme: 'neon', blocks: [{ view: 'pie' }] }).length, 4);
