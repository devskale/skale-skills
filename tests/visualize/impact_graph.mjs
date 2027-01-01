// Runs the engine shipped in templates/impact-graph.html on small graphs (no browser).
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath } from 'node:url';

const skill = join(dirname(fileURLToPath(import.meta.url)), '../../skills/visualize');
const scripts = (file) => [...readFileSync(join(skill, file), 'utf8').matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]);
const [dataBlock, engine] = scripts('templates/impact-graph.html');
const wording = dataBlock.slice(dataBlock.indexOf('const TEXT'));
const RETURN = '\nreturn { simulate, checkData, ranking, arrange, edgesOf };';
const load = (data) => new Function('DATA', wording + engine + RETURN)(data);
const graph = (parts) => load({ columns: ['things', 'base', 'more'], parts });

const check = (name, got, want) => {
  const [g, w] = [got, want].map((x) => JSON.stringify(x));
  console.log(g === w ? `PASS ${name}` : `${name}: got ${g}, want ${w}`);
};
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

check('unknown parts and columns are named', graph({ x: { col: 7, needs: ['typo'] } }).checkData(), ['x: no column 7', 'x: unknown part "typo"']);

const [exampleData, exampleEngine] = scripts('examples/impact-graph.html');
const example = new Function(exampleData + exampleEngine + RETURN)();
check('example data is valid', example.checkData(), []);
const top = example.ranking()[0];
check('example headline is true (uv stops six)', [top.id, top.stops], ['uv', 6]);
const order = () => JSON.stringify(example.arrange(example.edgesOf()));
check('same data, same layout', order() === order(), true);
