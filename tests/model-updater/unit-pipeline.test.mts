// model-updater unit tests — pipeline parity (plan step S3).
// Run by tests/model-updater/test.sh via node's native type stripping.
//
// gold/pipeline.json is the Python engine's build_adopted()/preserve_curated()/
// diff_report()/stale_warnings()/inert_excludes()/render_drop_groups()/
// explain_model() output for the frozen catalogs (gold/sources.json), the live
// adopt rules (fixtures/modelupdater-config.json) and the live target block as
// "current" (fixtures/current-unii.json). The "alt" run opens the branches the
// live policy leaves closed: mirrorOf, requireListed, decision:"only".
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
	buildAdopted,
	buildMirrorBlocks,
	isFallbackName,
	deepEqual,
	diffReport,
	explainModel,
	inertExcludes,
	preserveCurated,
	renderDropGroups,
	staleWarnings,
	parseConfig,
	FatalConfigError,
	toPiModel,
} from "../../extensions/lib/model-updater-core.ts";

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

const SOURCES = gold("sources.json") as Record<string, { entries: Record<string, unknown>[] }>;
const PIPE = gold("pipeline.json") as {
	explain_ids: string[];
	default: { proposed: Record<string, unknown>; trace: unknown[]; stale: string[]; inert: string[]; plan: Record<string, string[]>; drops: string[]; explain: Record<string, string[]> };
	alt: { adopt_add: Record<string, unknown>; proposed: Record<string, unknown>; trace: unknown[]; explain: Record<string, string[]> };
};
const currentList = fixture("current-unii.json") as { id: string }[];
const sourceCatalogs = {
	unii: SOURCES.proxy.entries,
	kilo: SOURCES.kilo.entries,
	pollinations: SOURCES.pollinations.entries,
	openai_list: SOURCES.openai_list.entries,
};
const policy = fixture("modelupdater-config.json") as { sources: Record<string, { url: string }>; adopt: Record<string, unknown> };
const base = { ...policy, targetProvider: { id: "unii-live", baseUrl: policy.sources.unii.url } } as Record<string, unknown>;
delete base.$schema;
delete base.targetModelsJson;
delete base.targetPiProvider;
const adopt = () => {
	const parsed = parseConfig(base);
	assert.ok("config" in parsed, parsed.error);
	return parsed.config.adopt;
};

function freshCurrent(): Record<string, Record<string, unknown>> {
	return Object.fromEntries((json(currentList) as { id: string }[]).map((m) => [m.id, m as Record<string, unknown>]));
}

// ── parity: the live policy on the frozen catalogs ─────────────────────────
await run("parity: buildAdopted + preserveCurated === Python build_adopted (ids, fields, order-independent)", () => {
	const current = freshCurrent();
	const trace: unknown[] = [];
	const proposed = buildAdopted(sourceCatalogs, adopt(), current, null, trace as never);
	preserveCurated(proposed, current);
	assert.deepEqual(json(proposed), PIPE.default.proposed);
	assert.deepEqual(json(trace), PIPE.default.trace);
});

await run("parity: keep pins come from the previous list, curated fields survive", () => {
	const current = freshCurrent();
	const proposed = buildAdopted(sourceCatalogs, adopt(), current, null);
	preserveCurated(proposed, current);
	for (const id of ["tu@deepseek-v4-vision-exp-284b", "tu@glm-5.3-744b-experimental"]) {
		assert.ok(proposed[id], `${id} is a keep pin`);
		assert.ok(Object.hasOwn(proposed[id], "thinkingLevelMap") === Object.hasOwn(current[id], "thinkingLevelMap"), `${id} carries its curated thinkingLevelMap`);
	}
	assert.ok(proposed["hab@qwen3.6-35b"], "hab adopted");
	assert.deepEqual(proposed["hab@qwen3.6-35b"].input, ["text", "image"], "inputModalities override applied");
});

await run("parity: plan — diff, drop groups, stale, inert excludes", () => {
	const current = freshCurrent();
	const trace: never[] = [];
	const proposed = buildAdopted(sourceCatalogs, adopt(), current, null, trace);
	preserveCurated(proposed, current);
	const plan = diffReport(current, proposed);
	for (const key of ["add", "remove", "change", "keep"]) assert.deepEqual(plan[key], PIPE.default.plan[key], `plan.${key}`);
	assert.deepEqual(renderDropGroups(trace), PIPE.default.drops);
	assert.deepEqual(staleWarnings(proposed, sourceCatalogs), PIPE.default.stale);
	assert.deepEqual(inertExcludes(adopt(), sourceCatalogs), PIPE.default.inert);
});

await run("parity: explain — every filter ✓/✗ line, not-in-catalog context, unknown prefix", () => {
	for (const id of PIPE.explain_ids) {
		assert.deepEqual(explainModel(id, sourceCatalogs, adopt(), freshCurrent()), PIPE.default.explain[id], id);
	}
});

// ── parity: mirrorOf, requireListed, decision:"only" ───────────────────────
await run("parity: alt config — mirror copy, requireListed drop, decision-only entry", () => {
	const alt = parseConfig({
		...base,
		sources: { ...policy.sources, openai_list: { type: "openai-list", url: "https://zen.example/v1", idPrefix: "opencode" } },
		adopt: { ...policy.adopt, ...PIPE.alt.adopt_add },
	});
	assert.ok("config" in alt, alt.error);
	const listedIds = Object.fromEntries(
		Object.entries(sourceCatalogs).map(([name, entries]) => [name, new Set(entries.map((e) => String(e.id).split("@").pop()))]),
	);
	const trace: unknown[] = [];
	const proposed = buildAdopted(sourceCatalogs, alt.config.adopt, freshCurrent(), listedIds, trace as never);
	assert.deepEqual(json(proposed), PIPE.alt.proposed);
	assert.deepEqual(json(trace), PIPE.alt.trace);
	for (const [id, lines] of Object.entries(PIPE.alt.explain)) {
		assert.deepEqual(explainModel(id, sourceCatalogs, alt.config.adopt, freshCurrent()), lines, id);
	}
});

// ── unit: the corners that make the parity ─────────────────────────────────
await run("exclude: regex, invalid regex falls back to substring, evidence objects render their Beleg", () => {
	const catalog = { unii: [{ id: "x@a-b", type: "chat", access: "free" }, { id: "x@(c", type: "chat", access: "free" }] };
	const mk = (exclude: unknown[]) => parseConfig({ ...base, adopt: { x: { catalogProvider: "x", keyPrefix: "x@", exclude } } });
	const trace: never[] = [];
	buildAdopted(catalog, (mk(["^a-b$"]) as { config: { adopt: never } }).config.adopt, {}, null, trace);
	assert.deepEqual(trace, [{ model: "x@a-b", adopt_entry: "x", filter: "exclude", detail: "exclude pattern '^a-b$' matched" }]);
	const trace2: never[] = [];
	buildAdopted(catalog, (mk(["(c", "a["]) as { config: { adopt: never } }).config.adopt, {}, null, trace2);
	assert.deepEqual(trace2, [{ model: "x@(c", adopt_entry: "x", filter: "exclude", detail: "exclude pattern '(c' matched" }], "invalid regex → substring hit, and only where the substring really occurs");
	const trace3: never[] = [];
	buildAdopted(catalog, (mk([{ id: "a-b", reason: "L1 404", source: "recheck" }]) as { config: { adopt: never } }).config.adopt, {}, null, trace3);
	assert.equal(trace3[0]?.detail, "exclude pattern 'a-b' matched — L1 404 (recheck)");
});

await run("mirrorOf out of order is a fatal config error with the Python wording", () => {
	const parsed = parseConfig({ ...base, adopt: { late: { catalogProvider: "x", keyPrefix: "l@", mirrorOf: "early" }, early: { catalogProvider: "x", keyPrefix: "e@" } } });
	assert.ok("error" in parsed, "parseConfig already rejects it — mirrorOf must come before");
	assert.match(parsed.error, /adopt\.late\.mirrorOf: 'early' must be an adopt entry defined before 'late'/);
	const adoptRaw = { late: { catalogProvider: "x", keyPrefix: "l@", mirrorOf: "early", source: "unii", access: "free" }, early: { catalogProvider: "x", keyPrefix: "e@", source: "unii", access: "free" } };
	assert.throws(() => buildAdopted({}, adoptRaw, {}), (error: unknown) => error instanceof FatalConfigError && error.message === "config: adopt 'late': mirrorOf 'early' must come before 'late'");
});

await run("toPiModel: defaults, reasoning regex, structural capabilities, non-chat type rides along", () => {
	assert.deepEqual(toPiModel("p@", "qwen3-coder", {}), {
		id: "p@qwen3-coder", name: "qwen3-coder", reasoning: true, input: ["text"], contextWindow: 131072, maxTokens: 32768,
		cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 }, compat: { maxTokensField: "max_tokens" },
	});
	const m = toPiModel("p@", "vision", { name: "V", context_window: 0, max_output: null, capabilities: { vision: true, tool_call: false }, type: "decision" });
	assert.equal(m.contextWindow, 131072);
	assert.equal(m.maxTokens, 32768);
	assert.deepEqual(m.input, ["text", "image"]);
	assert.deepEqual(m.capabilities, { tool_call: false });
	assert.equal(m.type, "decision");
});

await run("pyRepr corners used in trace details", () => {
	const catalog = { unii: [
		{ id: "x@paid", type: "chat", access: "paid", cost: { input: 1.5e-7, output: 0, cache_read: 0, cache_write: 0 } },
		{ id: "x@tiny", type: "chat", access: "free", context_window: 1000 },
	] };
	const parsed = parseConfig({ ...base, adopt: { x: { catalogProvider: "x", keyPrefix: "x@", access: "free", minContext: 32768, onlyTypes: ["chat"] } } });
	assert.ok("config" in parsed);
	const trace: never[] = [];
	buildAdopted(catalog, parsed.config.adopt, {}, null, trace);
	assert.deepEqual(trace.map((r: { detail: string }) => r.detail), [
		`access free vs access='paid' cost={'input': 1.5e-07, 'output': 0, 'cache_read': 0, 'cache_write': 0}`,
		"minContext 1000 < 32768",
	]);
});

await run("deepEqual is order-insensitive like Python's ==", () => {
	assert.equal(deepEqual({ a: 1, b: [1, { c: 2 }] }, { b: [1, { c: 2 }], a: 1 }), true);
	assert.equal(deepEqual({ a: 1 }, { a: 1, b: undefined }), false);
	assert.equal(deepEqual(1, 1.0), true);
	assert.equal(deepEqual("1", 1), false);
});

// ── parity: mirror blocks (registry.build_mirror_blocks on the same proposed list) ──
await run("parity: buildMirrorBlocks === Python build_mirror_blocks — entries and lines", () => {
	const current = freshCurrent();
	const proposed = buildAdopted(sourceCatalogs, adopt(), current, null);
	preserveCurated(proposed, current);
	const parsed = parseConfig(base);
	assert.ok("config" in parsed);
	const previousBlocks = fixture("current-blocks.json") as Record<string, Record<string, unknown>>;
	const { blocks, lines } = buildMirrorBlocks(parsed.config.mirrorBlocks, proposed, previousBlocks);
	assert.deepEqual(json(lines), PIPE.default.mirrors.lines);
	assert.deepEqual(json(blocks), PIPE.default.mirrors.blocks);
	const tu = blocks.tu?.entries as { id: string }[];
	assert.ok(tu.every((m) => !m.id.includes("@")), "fromPrefix mirror strips the prefix");
	assert.ok(Object.hasOwn(blocks["unii-decision"]?.entries[0] ?? {}, "name") && blocks["unii-decision"]?.entries[0]?.name === "d1-2B (hab decision)", "classifier mirror keeps the curated name");
});

await run("buildMirrorBlocks: a bare name is a fatal config error with the Python wording", () => {
	assert.throws(
		() => buildMirrorBlocks({ bare: {} }, {}, undefined),
		(error: unknown) => error instanceof FatalConfigError && error.message === `config: mirrorBlocks 'bare': needs 'fromPrefix' or 'decision:'only' — a bare name would mirror everything`,
	);
});

// ── deliberate refinement over the Python engine (documented in the plan §6) ──
await run("curated name: a previous name equal to the bare id is a tool fallback, not curation", () => {
	assert.equal(isFallbackName("opencode@subq-savant-1.4-free", "subq-savant-1.4-free"), true);
	assert.equal(isFallbackName("opencode@x", "X Free"), false);
	assert.equal(isFallbackName("no-at-sign", "no-at-sign"), true);
	const catalogs = { unii: [
		{ id: "opencode@named-now", type: "chat", access: "free", name: "Named Now" },
		{ id: "opencode@still-nameless", type: "chat", access: "free" },
		{ id: "opencode@hand-labelled", type: "chat", access: "free", name: "Catalog Label" },
	] };
	const rules = { opencode: { source: "unii", catalogProvider: "opencode", keyPrefix: "opencode@", access: "free" } } as never;
	const previous = {
		"opencode@named-now": { id: "opencode@named-now", name: "named-now" },
		"opencode@still-nameless": { id: "opencode@still-nameless", name: "still-nameless" },
		"opencode@hand-labelled": { id: "opencode@hand-labelled", name: "My Label" },
	};
	const next = buildAdopted(catalogs, rules, previous, null);
	preserveCurated(next, previous);
	assert.equal(next["opencode@named-now"].name, "Named Now", "catalog name replaces the frozen fallback");
	assert.equal(next["opencode@still-nameless"].name, "still-nameless", "no catalog name → fallback again");
	assert.equal(next["opencode@hand-labelled"].name, "My Label", "a real label stays curated");
	const mirror = buildMirrorBlocks({ m: { fromPrefix: "opencode@" } }, next, { m: { models: [{ id: "hand-labelled", name: "hand-labelled" }] } });
	assert.equal(mirror.blocks.m.entries.find((e) => e.id === "hand-labelled")?.name, "My Label", "mirrors apply the same rule to their previous entries");
});

console.log(`CORE TESTS: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
