// model-updater unit tests — source adapters + seam contract (plan step S2).
// Run by tests/model-updater/test.sh via node's native type stripping.
//
// Parity per construction: gold/sources.json is the Python engine's own
// load_source() output for the frozen bodies in fixtures/sources-raw.json
// (regenerate with tests/model-updater/tools/gen_gold.py). The TypeScript
// loaders must reproduce it exactly — entries, order, malformed counts, and
// the error wording of the failure cases.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
	aliasNeedsRefresh,
	refreshFleetAlias,
	costOf,
	dictGet,
	extractOpenaiListBody,
	normalizeEntry,
	num,
	parseOpenaiList,
	pyOr,
	pyTruthy,
	loadSource,
	type SourceSpec,
} from "../../extensions/lib/model-updater-sources.ts";

let pass = 0;
let fail = 0;

function test(name: string, fn: () => void | Promise<void>): void {
	return void run(name, fn);
}

async function run(name: string, fn: () => void | Promise<void>): Promise<void> {
	try {
		await fn();
		pass += 1;
	} catch (error) {
		fail += 1;
		console.error(`FAIL: ${name} — ${error instanceof Error ? error.message : String(error)}`);
	}
}

const fixture = (name: string): unknown => JSON.parse(readFileSync(new URL(`./fixtures/${name}`, import.meta.url), "utf8"));
const gold = (name: string): unknown => JSON.parse(readFileSync(new URL(`./gold/${name}`, import.meta.url), "utf8"));

const RAW = fixture("sources-raw.json") as Record<string, unknown>;
const CFG = fixture("sources-config.json") as { sources: Record<string, SourceSpec>; nested_proxy_file: string };
const GOLD = gold("sources.json") as Record<string, { entries: unknown[]; malformed: number }>;
const ERRORS = gold("sources-errors.json") as Record<string, string | null>;

/** The frozen bodies behind the engine's http_get_json — url → body, fresh copy per call. */
function frozenDeps(overrides: Partial<{ fetchJson: (url: string, apiKey: string | null) => Promise<unknown> }> = {}) {
	const fetchJson = async (url: string): Promise<unknown> => {
		for (const [name, scfg] of Object.entries(CFG.sources)) {
			const base = scfg.url.replace(/\/+$/, "");
			if (url === base || url === `${base}/models`) return structuredClone(RAW[name]);
		}
		throw new Error(`frozen fetch: unexpected url ${url}`);
	};
	return {
		fetchJson: overrides.fetchJson ?? fetchJson,
		readJsonFile: (path: string): unknown => {
			if (path.endsWith(CFG.nested_proxy_file)) return structuredClone(RAW.nested_proxy_file);
			throw new Error(`frozen read: unexpected path ${path}`);
		},
		apiKey: "not-a-secret",
	};
}

// ── parity: every source, the engine's own output ──────────────────────────
for (const name of Object.keys(GOLD)) {
	if (name === "nested_proxy_file") continue;
	await run(`parity: loadSource('${name}') === Python load_source`, async () => {
		const result = await loadSource(name, CFG.sources[name], frozenDeps());
		assert.deepEqual(JSON.parse(JSON.stringify(result)), GOLD[name]);
	});
}

await run("parity: loadSource('proxy') with catalogFile === Python load_source(catalog_file=…)", async () => {
	const result = await loadSource("proxy", CFG.sources.proxy, { ...frozenDeps(), catalogFile: CFG.nested_proxy_file });
	assert.deepEqual(JSON.parse(JSON.stringify(result)), GOLD.nested_proxy_file);
});

await run("parity: error wording — models.dev without the provider, unknown source type", async () => {
	await assert.rejects(
		() => loadSource("modelsdev", { ...CFG.sources.modelsdev, provider: "nope" }, frozenDeps()),
		(error: Error) => error.message === ERRORS.modelsdev_unknown_provider,
	);
	await assert.rejects(
		() => loadSource("weird", { type: "nope", url: "https://x.example" }, frozenDeps({ fetchJson: async () => { throw new Error("boom"); } })),
		(error: Error) => error.message === ERRORS.unknown_source_type,
	);
});

await run("parity: the proxy fetch carries the key and hits <base>/models exactly", async () => {
	const calls: { url: string; key: string | null }[] = [];
	await loadSource("proxy", CFG.sources.proxy, {
		...frozenDeps(),
		fetchJson: async (url, key) => {
			calls.push({ url, key });
			return structuredClone(RAW.proxy);
		},
	});
	assert.deepEqual(calls, [{ url: `${CFG.sources.proxy.url.replace(/\/+$/, "")}/models`, key: "not-a-secret" }]);
});

// ── Python semantics the port leans on (each one is a parity corner) ───────
test("pyTruthy: empty dict/list are false, like Python — unlike JS objects", () => {
	assert.equal(pyTruthy({}), false);
	assert.equal(pyTruthy([]), false);
	assert.equal(pyTruthy({ input: 0 }), true);
	assert.equal(pyTruthy(0), false);
	assert.equal(pyTruthy("0"), true);
	assert.equal(pyTruthy(null), false);
});

test("pyOr / dictGet: fall through on every falsy value; a present null stays null", () => {
	assert.deepEqual(pyOr(0, "", { a: 1 }), { a: 1 });
	assert.equal(pyOr(null, undefined, 0), 0);
	assert.equal(dictGet({ data: null }, "data", "fallback"), null);
	assert.equal(dictGet({}, "data", "fallback"), "fallback");
	assert.equal(extractOpenaiListBody({ data: null }), null);
	assert.deepEqual(extractOpenaiListBody({ version: 1 }), { version: 1 });
	assert.deepEqual(extractOpenaiListBody([1, 2]), [1, 2]);
});

test("num / costOf: pricing strings, negatives, junk, bools", () => {
	assert.equal(num("-1"), 0);
	assert.equal(num("abc"), 0);
	assert.equal(num("0x10"), 0);
	assert.equal(num("0.000003"), 0.000003);
	assert.equal(num("1e-3"), 0.001);
	assert.equal(num(true), 1);
	assert.equal(num(null), 0);
	assert.deepEqual(costOf({ pricing: { prompt: "0.5" } }), { input: 0.5, output: 0, cache_read: 0, cache_write: 0 });
	assert.deepEqual(costOf({ cost: { cacheRead: "2" } }), { input: 0, output: 0, cache_read: 2, cache_write: 0 });
	assert.deepEqual(costOf({ cost: {}, pricing: { completion: 3 } }), { input: 0, output: 3, cache_read: 0, cache_write: 0 }, "an empty cost dict falls through to pricing");
	assert.deepEqual(costOf({ cost: { input: 1 }, pricing: { completion: 3 } }), { input: 1, output: 0, cache_read: 0, cache_write: 0 }, "a non-empty cost dict wins over pricing");
});

test("normalizeEntry: access from raw cost truthiness; type null is kept; missing type defaults", () => {
	assert.equal(normalizeEntry({ id: "a", cost: {} })?.access, "free");
	assert.equal(normalizeEntry({ id: "a", cost: { input: 0 } })?.access, "paid");
	assert.equal(normalizeEntry({ id: "a", pricing: { prompt: 1 } })?.access, "paid");
	assert.equal(normalizeEntry({ id: "a", access: "" })?.access, "free");
	assert.equal(normalizeEntry({ id: "a", type: null })?.type, null);
	assert.equal(normalizeEntry({ id: "a" })?.type, "chat");
	assert.equal(normalizeEntry({ id: "   " }), undefined);
	assert.equal(normalizeEntry({ id: 5 }), undefined);
	const input = { id: "a", cost: { input: 9 } };
	const out = normalizeEntry(input);
	assert.deepEqual(out?.cost, { input: 9, output: 0, cache_read: 0, cache_write: 0 });
	assert.deepEqual(input.cost, { input: 9 }, "the input is never mutated");
});

test("parseOpenaiList: dicts, bare strings and numbers; prefix only when given", () => {
	assert.deepEqual(parseOpenaiList({ data: [{ id: "a" }, { id: "b", name: "B" }, "bare", 5] }, "opencode"), [
		{ id: "opencode@a", name: "a" },
		{ id: "opencode@b", name: "B" },
		{ id: "opencode@bare", name: "bare" },
		{ id: "opencode@5", name: "5" },
	]);
	assert.deepEqual(parseOpenaiList(["x"], ""), [{ id: "x", name: "x" }]);
});

test("aliasNeedsRefresh: int days_since_seen > max, bool counts as int (Python), missing = fresh", () => {
	assert.equal(aliasNeedsRefresh([{ days_since_seen: 0 }]), false);
	assert.equal(aliasNeedsRefresh([{ days_since_seen: 1 }]), true);
	assert.equal(aliasNeedsRefresh([{ days_since_seen: true }]), true);
	assert.equal(aliasNeedsRefresh([{ days_since_seen: 2.5 }]), false);
	assert.equal(aliasNeedsRefresh([{ id: "x" }, "junk"]), false);
	assert.equal(aliasNeedsRefresh([{ days_since_seen: 3 }], 7), false);
});

// ── parity: fleet-alias refresh notes (gold/alias.json = Python refresh_fleet_alias behind a fake urlopen) ──
const ALIAS = gold("alias.json") as Record<string, { note: string; sleeps: number[]; urls: string[] }>;
const ALIAS_STEPS: Record<string, [number, string][]> = {
	fresh: [[200, JSON.stringify({ data: [{ id: "hab@a", days_since_seen: 0 }] })]],
	stale_then_fresh: [
		[200, JSON.stringify({ data: [{ id: "hab@a", days_since_seen: 11 }] })],
		[200, JSON.stringify({ data: [{ id: "hab@a", days_since_seen: 1 }] })],
		[200, JSON.stringify({ data: [{ id: "hab@a", days_since_seen: 0 }] })],
	],
	still_stale: Array.from({ length: 3 }, () => [200, JSON.stringify({ data: [{ id: "hab@a", days_since_seen: 11 }] })]),
	http_404: [[404, ""]],
	no_days_field: [[200, JSON.stringify({ data: [{ id: "hab@a" }] })]],
	bare_list: [[200, JSON.stringify([{ id: "hab@a", days_since_seen: 0 }])]],
};

await run("parity: fleet-alias refresh — notes, waits and urls for every scripted answer", async () => {
	for (const [label, steps] of Object.entries(ALIAS_STEPS)) {
		const queue = [...steps];
		const sleeps: number[] = [];
		const urls: string[] = [];
		const note = await refreshFleetAlias(
			{
				baseUrl: "https://unii.example/v1/",
				apiKey: null,
				getJson: async (url) => {
					urls.push(url);
					const step = queue.shift();
					if (!step) throw new Error("alias script exhausted");
					if (step[0] >= 200 && step[0] < 300) return JSON.parse(step[1]);
					throw Object.assign(new Error(`HTTP ${step[0]}`), { status: step[0] });
				},
				sleep: async (seconds) => {
					sleeps.push(seconds);
				},
			},
			"hab",
		);
		assert.deepEqual({ note, sleeps, urls }, ALIAS[label], label);
	}
});

await run("fleet-alias: a network failure degrades to a note naming the cause", async () => {
	const note = await refreshFleetAlias(
		{ baseUrl: "https://unii.example/v1", apiKey: "k", getJson: async () => { throw new Error("ECONNREFUSED"); }, sleep: async () => {} },
		"hab",
	);
	assert.equal(note, "alias 'hab': refresh skipped (ECONNREFUSED)");
});

console.log(`CORE TESTS: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
