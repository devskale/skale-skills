// model-updater unit tests — refresh state machine + registry semantics (plan step S4).
// Run by tests/model-updater/test.sh via node's native type stripping.
//
// Gold: gold/pipeline.json → default.final_models / default.final_plan is what the
// Python engine's cli.main writes for the frozen catalogs and the live policy
// (selection, curated fields, keep pins, unadopted retain, decision models out,
// sorted). The hook must publish exactly that — and nothing else may slip into
// the store: no NaN, no model without id, nothing when a source fails.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
	buildAdopted,
	buildMirrorBlocks,
	diffReport,
	inertExcludes,
	parseConfig,
	preserveCurated,
	renderDropGroups,
	staleWarnings,
} from "../../extensions/lib/model-updater-core.ts";
import {
	computeSelection,
	createRefreshModels,
	validateModels,
	type Entry,
	type RefreshContext,
	type RefreshReport,
	type StoredEntry,
} from "../../extensions/lib/model-updater-refresh.ts";

let pass = 0;
let fail = 0;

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
const json = (value: unknown): unknown => JSON.parse(JSON.stringify(value));

const SOURCES = gold("sources.json") as Record<string, { entries: Entry[]; malformed: number }>;
const PIPE = gold("pipeline.json") as {
	default: { final_models: Record<string, unknown>[]; final_plan: Record<string, string[]>; trace: unknown[]; mirrors: { lines: string[]; blocks: unknown } };
};
const currentList = fixture("current-unii.json") as Record<string, unknown>[];
const policy = fixture("modelupdater-config.json") as Record<string, unknown>;

const pipeline = { buildAdopted, buildMirrorBlocks, preserveCurated, diffReport, staleWarnings, inertExcludes, renderDropGroups };
const previousBlocks = () => fixture("current-blocks.json") as Record<string, Record<string, unknown>>;
/** Source names as the adopt rules reference them → the frozen gold catalogs (the proxy gold is "unii"). */
const CATALOGS: Record<string, { entries: Entry[]; malformed: number }> = { unii: SOURCES.proxy, kilo: SOURCES.kilo, pollinations: SOURCES.pollinations };
const NOW = 1_800_000_000_000;
const HOUR = 60 * 60 * 1000;

/** The migration: registry keys out, target provider in. */
const base: Record<string, unknown> = { ...policy, targetProvider: { id: "unii-live", baseUrl: "https://gateway.example/v1" } };
delete base.$schema;
delete base.targetModelsJson;
delete base.targetPiProvider;

function config(overrides: Record<string, unknown> = {}) {
	const parsed = parseConfig({ ...base, ...overrides });
	assert.ok("config" in parsed, parsed.error);
	return parsed.config;
}

function context(opts: { stored?: StoredEntry | null; allowNetwork?: boolean; force?: boolean; aborted?: boolean; publishResult?: boolean } = {}) {
	const abort = new AbortController();
	if (opts.aborted) abort.abort();
	const publishes: { persist?: unknown }[] = [];
	const ctx: RefreshContext = {
		stored: opts.stored === undefined ? null : opts.stored,
		allowNetwork: opts.allowNetwork ?? true,
		force: opts.force,
		signal: abort.signal,
		publish: async (publication) => {
			publishes.push(json(publication) as { persist?: unknown });
			return opts.publishResult ?? true;
		},
	};
	return { ctx, publishes };
}

function deps(overrides: { config?: ReturnType<typeof config>; fail?: string; catalogs?: Record<string, { entries: Entry[]; malformed: number }> } = {}) {
	const calls: string[] = [];
	const reports: RefreshReport[] = [];
	return {
		calls,
		reports,
		deps: {
			config: overrides.config ?? config(),
			pipeline,
			previousBlocks,
			now: () => NOW,
			loadCatalog: async (name: string) => {
				calls.push(name);
				if (overrides.fail === name) throw new Error(`source '${name}' (proxy) failed: boom`);
				const catalog = (overrides.catalogs ?? CATALOGS)[name];
				if (!catalog) throw new Error(`frozen loader: no catalog for ${name}`);
				return json(catalog) as { entries: Entry[]; malformed: number };
			},
			onReport: (report) => reports.push(report),
		},
	};
}

const stored = (models: unknown[], ageMs = 5 * HOUR): StoredEntry => ({ models, checkedAt: NOW - ageMs });

// ── the happy path is the parity claim ─────────────────────────────────────
await run("parity: a stale store refreshes to exactly what cli.main writes (final_models), sorted, chat-only", async () => {
	const { ctx, publishes } = context({ stored: stored(currentList) });
	const d = deps();
	const models = await createRefreshModels(d.deps)(ctx);
	assert.deepEqual(json(models), PIPE.default.final_models);
	const ids = (models as { id: string }[]).map((m) => m.id);
	assert.deepEqual(ids, [...ids].sort(), "sorted by id");
	assert.ok(!ids.includes("hab@LiquidAI/d1-2B"), "decision models leave the chat list");
	assert.ok(!ids.some((id) => id.startsWith("zz@")));
	assert.deepEqual(publishes, [{ persist: { models: json(PIPE.default.final_models), checkedAt: NOW } }]);
});

await run("parity: the report carries the Python plan, trace and notes", async () => {
	const { ctx } = context({ stored: stored(currentList) });
	const d = deps();
	await createRefreshModels(d.deps)(ctx);
	const report = d.reports[0];
	assert.ok(report, "onReport called");
	assert.deepEqual(report.plan, PIPE.default.final_plan);
	assert.deepEqual(json(report.trace), PIPE.default.trace);
	assert.equal(report.malformed, SOURCES.proxy.malformed + SOURCES.kilo.malformed + SOURCES.pollinations.malformed);
	assert.deepEqual(report.loaded, ["kilo", "pollinations", "unii"]);
	assert.equal(report.providerId, "unii-live");
	assert.equal(report.durationMs, 0);
	assert.deepEqual(report.mirrors?.lines, (PIPE.default as { mirrors: { lines: string[] } }).mirrors.lines, "mirror lines as the Python engine prints them");
	assert.ok(report.drops.length > 0 && report.inert.length > 0 && report.stale.length > 0);
	assert.equal(d.calls.length, 3, "only the referenced sources are loaded");
});

// ── when the hook must not touch anything ──────────────────────────────────
await run("offline (allowNetwork=false) returns the previous list, loads nothing, publishes nothing", async () => {
	const { ctx, publishes } = context({ stored: stored(currentList, 30 * 24 * HOUR), allowNetwork: false });
	const d = deps();
	const models = await createRefreshModels(d.deps)(ctx);
	assert.deepEqual(json(models), json(currentList));
	assert.deepEqual(d.calls, []);
	assert.deepEqual(publishes, []);
});

await run("an aborted signal returns the previous list", async () => {
	const { ctx, publishes } = context({ stored: stored(currentList, 30 * 24 * HOUR), aborted: true });
	const d = deps();
	assert.deepEqual(json(await createRefreshModels(d.deps)(ctx)), json(currentList));
	assert.deepEqual(d.calls, []);
	assert.deepEqual(publishes, []);
});

await run("an empty store offline returns [] without throwing", async () => {
	const { ctx } = context({ stored: null, allowNetwork: false });
	assert.deepEqual(await createRefreshModels(deps().deps)(ctx), []);
});

await run("fresh store (checkedAt within refreshMinutes) is left alone unless forced", async () => {
	const fresh = context({ stored: stored(currentList, 1 * HOUR) });
	const d1 = deps();
	assert.deepEqual(json(await createRefreshModels(d1.deps)(fresh.ctx)), json(currentList));
	assert.deepEqual(d1.calls, []);
	const forced = context({ stored: stored(currentList, 1 * HOUR), force: true });
	const d2 = deps();
	await createRefreshModels(d2.deps)(forced.ctx);
	assert.deepEqual(d2.calls, ["kilo", "pollinations", "unii"]);
	assert.equal(forced.publishes.length, 1);
});

await run("a custom refreshMinutes is honoured", async () => {
	const slow = context({ stored: stored(currentList, 2 * HOUR) });
	const d = deps({ config: config({ refreshMinutes: 60 }) });
	await createRefreshModels(d.deps)(slow.ctx);
	assert.deepEqual(d.calls, ["kilo", "pollinations", "unii"], "2h > 60min → refresh");
});

// ── failure paths keep the store untouched ─────────────────────────────────
await run("a failing source rejects with that error; nothing is published", async () => {
	const { ctx, publishes } = context({ stored: stored(currentList) });
	const d = deps({ fail: "kilo" });
	await assert.rejects(() => createRefreshModels(d.deps)(ctx), /source 'kilo' \(proxy\) failed: boom/);
	assert.deepEqual(publishes, []);
	assert.deepEqual(d.reports, []);
});

await run("publish() returning false (a newer refresh won) applies nothing and reports nothing", async () => {
	const { ctx } = context({ stored: stored(currentList), publishResult: false });
	const d = deps();
	assert.deepEqual(json(await createRefreshModels(d.deps)(ctx)), json(currentList));
	assert.deepEqual(d.reports, []);
});

await run("NaN/Infinity in a catalog never reaches the store — refused with the field path", async () => {
	const bad = { ...CATALOGS, unii: { entries: [{ id: "tu@inf", type: "chat", access: "free", cost: { input: Number.POSITIVE_INFINITY, output: 0, cache_read: 0, cache_write: 0 } }], malformed: 0 } };
	// JSON cannot carry Infinity — inject it after the (deep-cloning) loader.
	const d = deps({ catalogs: bad });
	d.deps.loadCatalog = async (name: string) => (name === "unii" ? bad.unii : json(CATALOGS[name]));
	const { ctx, publishes } = context({ stored: stored(currentList) });
	await assert.rejects(() => createRefreshModels(d.deps)(ctx), /refusing to publish 'tu@inf': non-finite number at model\.cost\.input/);
	assert.deepEqual(publishes, []);
	assert.throws(() => validateModels([{ id: "x", nested: [{ deep: Number.NaN }] }]), /non-finite number at model\.nested\[0\]\.deep/);
	assert.throws(() => validateModels([{ nope: 1 } as never]), /without an id/);
});

// ── registry semantics around the selection ────────────────────────────────
await run("unadopted previous models are retained; prune: true drops them", async () => {
	const legacy = [...currentList, { id: "zz@legacy", name: "Legacy" }];
	const keep = context({ stored: stored(legacy) });
	const d1 = deps();
	const kept = (await createRefreshModels(d1.deps)(keep.ctx)) as { id: string }[];
	assert.ok(kept.some((m) => m.id === "zz@legacy"), "retained by default");
	const prune = context({ stored: stored(legacy) });
	const d2 = deps({ config: config({ prune: true }) });
	const pruned = (await createRefreshModels(d2.deps)(prune.ctx)) as { id: string }[];
	assert.ok(!pruned.some((m) => m.id === "zz@legacy"), "dropped with prune");
	assert.deepEqual(json(pruned), PIPE.default.final_models);
});

await run("keep pins and curated fields come from the previous list", async () => {
	const { ctx } = context({ stored: stored(currentList) });
	const models = (await createRefreshModels(deps().deps)(ctx)) as Record<string, unknown>[];
	const pinned = models.find((m) => m.id === "tu@deepseek-v4-vision-exp-284b");
	assert.ok(pinned, "keep pin survives although the catalog lacks the entry");
	assert.deepEqual(pinned.thinkingLevelMap, currentList.find((m) => m.id === "tu@deepseek-v4-vision-exp-284b")?.thinkingLevelMap);
	assert.equal(pinned.contextWindow, 393216, "curated/context facts are not clobbered");
});

await run("the probe (S5) removes dead models and its outcome lands in the report", async () => {
	const { ctx } = context({ stored: stored(currentList) });
	const d = deps();
	const target = PIPE.default.final_models.find((m) => String(m.id).startsWith("kilo@")) as { id: string };
	d.deps.probe = async () => ({ dead: new Set([target.id]), flaky: [], ok: [] });
	const models = (await createRefreshModels(d.deps)(ctx)) as { id: string }[];
	assert.ok(!models.some((m) => m.id === target.id), `${target.id} dropped as dead`);
	assert.deepEqual([...(d.reports[0]?.probed?.dead ?? [])], [target.id]);
});

await run("published refresh hands the mirror blocks to publishMirrors; mirrors equal the Python blocks", async () => {
	const { ctx } = context({ stored: stored(currentList) });
	const d = deps();
	const publishedMirrors: unknown[] = [];
	d.deps.publishMirrors = (blocks) => publishedMirrors.push(json(blocks));
	await createRefreshModels(d.deps)(ctx);
	assert.deepEqual(publishedMirrors, [PIPE.default.mirrors.blocks]);
});

await run("computeSelection (dry run) returns the same list and plan without publishing", async () => {
	const d = deps();
	const { models, report, mirrors } = await computeSelection(d.deps, { previousList: currentList as never[] });
	assert.deepEqual(json(models), PIPE.default.final_models);
	assert.deepEqual(report.plan, PIPE.default.final_plan);
	assert.deepEqual(mirrors?.lines, PIPE.default.mirrors.lines);
	assert.equal(d.calls.length, 3);
});

console.log(`CORE TESTS: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
