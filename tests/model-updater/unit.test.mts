// model-updater unit tests — config layer (plan step S1).
// Run by tests/model-updater/test.sh via node's native type stripping.
//
// Parity fixture: fixtures/modelupdater-config.json is the live Python config
// (policy only, no secrets). The extension must load it unchanged except for
// the registry keys the pi-native path does not have (targetModelsJson,
// targetPiProvider, $schema) plus the targetProvider block.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import {
	CONFIG_FILENAME,
	configPath,
	latestExcludesProposal,
	loadConfig,
	mergeExcludes,
	parseConfig,
	parseExcludeProposal,
	withOverrides,
} from "../../extensions/lib/model-updater-core.ts";

let pass = 0;
let fail = 0;

function test(name: string, fn: () => void): void {
	try {
		fn();
		pass += 1;
	} catch (error) {
		fail += 1;
		console.error(`FAIL: ${name} — ${error instanceof Error ? error.message : String(error)}`);
	}
}

const python = JSON.parse(readFileSync(new URL("./fixtures/modelupdater-config.json", import.meta.url), "utf8"));

/** The migration the plan promises: drop registry keys, add the target provider. */
function toExtensionConfig(cfg: Record<string, unknown>): Record<string, unknown> {
	const { $schema, targetModelsJson, targetPiProvider, ...rest } = cfg as Record<string, unknown>;
	const unii = (cfg.sources as Record<string, { url: string }>).unii;
	return {
		...rest,
		targetProvider: { id: "unii-live", baseUrl: unii.url, authHeader: true, piAuth: "unii" },
	};
}

const MINIMAL = {
	targetProvider: { id: "t", baseUrl: "http://127.0.0.1:9/v1" },
	sources: { unii: { type: "proxy", url: "http://127.0.0.1:9/v1" } },
	adopt: { tu: { catalogProvider: "tu", keyPrefix: "tu@" } },
};

// ── parity: the Python config loads unchanged ───────────────────────────────
test("parity: modelupdater config loads, every adopt field carried over", () => {
	const result = parseConfig(toExtensionConfig(python));
	assert.ok("config" in result, result.error);
	const got = result.config;
	assert.deepEqual(Object.keys(got.adopt), Object.keys(python.adopt));
	const fields = [
		"source", "catalogProvider", "keyPrefix", "access", "decision", "onlyTypes", "match", "minContext",
		"maxCost", "requireToolCall", "exclude", "keep", "inputModalities", "requireListed", "refreshAlias",
		"probe", "probeSource", "probeTimeout", "probeDelay", "probeSample",
	];
	for (const [name, want] of Object.entries(python.adopt)) {
		for (const field of fields) {
			assert.deepEqual((got.adopt[name] as Record<string, unknown>)[field], (want as Record<string, unknown>)[field], `${name}.${field}`);
		}
	}
	assert.deepEqual(Object.keys(got.sources), Object.keys(python.sources));
	// Mirrors: compare field by field — the parser fills the Python defaults (key "models").
	assert.deepEqual(Object.keys(got.mirrorBlocks), Object.keys(python.mirrorBlocks));
	for (const [name, want] of Object.entries(python.mirrorBlocks as Record<string, Record<string, unknown>>)) {
		const have = got.mirrorBlocks[name] as Record<string, unknown>;
		assert.equal(have.fromPrefix, want.fromPrefix, `mirrorBlocks.${name}.fromPrefix`);
		assert.equal(have.decision, want.decision, `mirrorBlocks.${name}.decision`);
		assert.equal(have.key, want.key ?? "models", `mirrorBlocks.${name}.key`);
	}
	assert.equal(got.defaultAccess, python.defaultAccess);
});

test("parity: an adopt entry without access inherits defaultAccess (free)", () => {
	const result = parseConfig(toExtensionConfig(python));
	assert.ok("config" in result);
	assert.equal(result.config.adopt.groq.access, "free");
	assert.equal(result.config.adopt.tu.access, "granted");
});

// ── defaults ────────────────────────────────────────────────────────────────
test("defaults: source unii, access free, refresh 240, mirrors {}", () => {
	const result = parseConfig(MINIMAL);
	assert.ok("config" in result, result.error);
	const tu = result.config.adopt.tu;
	assert.equal(tu.source, "unii");
	assert.equal(tu.access, "free");
	assert.equal(result.config.refreshMinutes, 240);
	assert.deepEqual(result.config.mirrorBlocks, {});
});

test("configPath: <agent-dir>/model-updater.json, trailing slash tolerated", () => {
	assert.equal(configPath("/x/agent"), `/x/agent/${CONFIG_FILENAME}`);
	assert.equal(configPath("/x/agent/"), `/x/agent/${CONFIG_FILENAME}`);
});

// ── strictness: a typo must be an error, never a silently disabled filter ──
test("strict: unknown top-level, adopt, source, mirror and target fields are named", () => {
	const r1 = parseConfig({ ...MINIMAL, refreshMin: 5 });
	assert.match(("error" in r1 && r1.error) ?? "", /config\.refreshMin: unknown field/);
	const r2 = parseConfig({ ...MINIMAL, adopt: { tu: { catalogProvider: "tu", keyPrefix: "tu@", probe: true, prob: true } } });
	assert.match(("error" in r2 && r2.error) ?? "", /adopt\.tu\.prob: unknown field/);
	const r3 = parseConfig({ ...MINIMAL, sources: { unii: { type: "proxy", url: "http://x/", piAuthh: "unii" } } });
	assert.match(("error" in r3 && r3.error) ?? "", /sources\.unii\.piAuthh: unknown field/);
	const r4 = parseConfig({ ...MINIMAL, targetProvider: { id: "t", baseUrl: "http://x/", authheader: true } });
	assert.match(("error" in r4 && r4.error) ?? "", /targetProvider\.authheader: unknown field/);
});

test("strict: decision enum, mirrorOf order, requireListed/probeSource must exist", () => {
	const bad = parseConfig({ ...MINIMAL, adopt: { tu: { catalogProvider: "tu", keyPrefix: "tu@", decision: "exlude" } } });
	assert.match(("error" in bad && bad.error) ?? "", /adopt\.tu\.decision: expected one of any\|only\|exclude/);
	const order = parseConfig({
		...MINIMAL,
		adopt: { a: { catalogProvider: "tu", keyPrefix: "a@", mirrorOf: "b" }, b: { catalogProvider: "tu", keyPrefix: "b@" } },
	});
	assert.match(("error" in order && order.error) ?? "", /adopt\.a\.mirrorOf: 'b' must be an adopt entry defined before 'a'/);
	const listed = parseConfig({ ...MINIMAL, adopt: { tu: { catalogProvider: "tu", keyPrefix: "tu@", requireListed: ["nope"] } } });
	assert.match(("error" in listed && listed.error) ?? "", /adopt\.tu\.requireListed: unknown source 'nope'/);
	const probe = parseConfig({ ...MINIMAL, adopt: { tu: { catalogProvider: "tu", keyPrefix: "tu@", probe: true, probeSource: "kilo" } } });
	assert.match(("error" in probe && probe.error) ?? "", /adopt\.tu\.probeSource: unknown source 'kilo'/);
});

test("strict: mirrorBlocks needs fromPrefix or decision:only; adopt must be non-empty; source must exist", () => {
	const bare = parseConfig({ ...MINIMAL, mirrorBlocks: { tu: {} } });
	assert.match(("error" in bare && bare.error) ?? "", /mirrorBlocks\.tu: needs 'fromPrefix' or 'decision: "only"'/);
	const empty = parseConfig({ ...MINIMAL, adopt: {} });
	assert.match(("error" in empty && empty.error) ?? "", /adopt: expected a non-empty object/);
	const src = parseConfig({ ...MINIMAL, adopt: { tu: { catalogProvider: "tu", keyPrefix: "tu@", source: "kilo" } } });
	assert.match(("error" in src && src.error) ?? "", /adopt\.tu\.source: unknown source 'kilo'/);
	const noTarget = parseConfig({ sources: MINIMAL.sources, adopt: MINIMAL.adopt });
	assert.match(("error" in noTarget && noTarget.error) ?? "", /targetProvider: expected an object/);
});

test("strict: numbers, booleans, arrays and exclude items are type-checked", () => {
	const cfg = {
		...MINIMAL,
		adopt: { tu: { catalogProvider: "tu", keyPrefix: "tu@", minContext: -1, maxCost: "0", probeDelay: 1, probeSample: -2, exclude: ["ok", { id: "x", why: "z" }, 42] } },
	};
	const r = parseConfig(cfg);
	assert.match(("error" in r && r.error) ?? "", /adopt\.tu\.minContext: expected a number ≥ 0, got -1/);
	assert.match(("error" in r && r.error) ?? "", /adopt\.tu\.maxCost: expected a number ≥ 0, got "0"/);
	assert.match(("error" in r && r.error) ?? "", /adopt\.tu\.probeSample: expected a number ≥ 0, got -2/);
	assert.match(("error" in r && r.error) ?? "", /adopt\.tu\.exclude\[1\]: unknown field why/);
	assert.match(("error" in r && r.error) ?? "", /adopt\.tu\.exclude\[2\]: expected a pattern string or \{id, reason, date, source\}/);
});

test("strict: several problems are reported together, each with its path", () => {
	const r = parseConfig({ ...MINIMAL, nope: 1, refreshMinutes: 0 });
	assert.match(("error" in r && r.error) ?? "", /config\.nope: unknown field[\s\S]*config\.refreshMinutes: expected a number ≥ 1, got 0/);
});

// ── loadConfig: missing is opt-in, everything else is loud ──────────────────
test("loadConfig: ENOENT → missing; bad JSON → invalid; good file → ok", () => {
	const enoent = Object.assign(new Error("not found"), { code: "ENOENT" });
	assert.deepEqual(loadConfig("/nope/model-updater.json", () => { throw enoent; }), { status: "missing" });
	const denied = loadConfig("/x/model-updater.json", () => { throw new Error("EACCES: permission denied"); });
	assert.equal(denied.status, "invalid");
	assert.match((denied as { error: string }).error, /cannot read \/x\/model-updater\.json: EACCES/);
	const broken = loadConfig("/x/model-updater.json", () => "{ not json");
	assert.equal(broken.status, "invalid");
	assert.match((broken as { error: string }).error, /\/x\/model-updater\.json: invalid JSON/);
	const wrong = loadConfig("/x/model-updater.json", () => JSON.stringify({ adopt: "x" }));
	assert.equal(wrong.status, "invalid");
	assert.match((wrong as { error: string }).error, /\/x\/model-updater\.json:\n  - targetProvider: expected an object[\s\S]*adopt: expected a non-empty object/);
	const good = loadConfig("/x/model-updater.json", () => JSON.stringify(MINIMAL));
	assert.equal(good.status, "ok");
});

// ── exclude import: union-only merge (gold/excludes.json = Python merge_excludes) ──
const PROPOSALS = {
	mixed: [
		{ adopt_entry: "opencode", id: "beam-free", reason: "L1 auth-fail", date: "2026-10-21", source: "recheck-20261021" },
		{ adopt_entry: "opencode", id: "flint-40b-free", reason: "L1 403 still", date: "2026-12-01", source: "recheck-2" },
		{ adopt_entry: "opencode", id: "muse-spark-free", reason: "new" },
		{ adopt_entry: "nope", id: "orphan", reason: "unknown entry" },
		{ adopt_entry: "kilo", id: "xingchen-agi/xing4.0-29b-a4b:free", reason: "alt", source: "recheck-2" },
	],
	scoped_tu: [
		{ adopt_entry: "opencode", id: "beam-free", reason: "x", source: "r" },
		{ adopt_entry: "tu", id: "tu-gone", reason: "dead", source: "r" },
	],
} as const;

test("parity: mergeExcludes — notes and changed entries as Python merge_excludes prints them", () => {
	const goldFile = JSON.parse(readFileSync(new URL("./gold/excludes.json", import.meta.url), "utf8")) as Record<string, { notes: string[]; changed: string[]; adopt: Record<string, { exclude: unknown[] }>; adopt_after: unknown }>;
	for (const [label, proposal] of Object.entries(PROPOSALS)) {
		const adopt = JSON.parse(JSON.stringify(goldFile[label].adopt)) as Record<string, { exclude?: unknown[] }>;
		const scope = label === "scoped_tu" ? new Set(["tu"]) : null;
		const { notes, changed } = mergeExcludes(adopt, [...proposal], scope);
		assert.deepEqual(notes, goldFile[label].notes, `${label}: notes`);
		assert.deepEqual(changed, goldFile[label].changed, `${label}: changed`);
		assert.deepEqual(JSON.parse(JSON.stringify(adopt)), goldFile[label].adopt_after, `${label}: resulting adopt`);
	}
	const tu = { tu: { exclude: ["old"] } };
	mergeExcludes(tu, [{ adopt_entry: "tu", id: "old", reason: "r" }]);
	assert.deepEqual(tu.tu.exclude, [{ id: "old", reason: "r", date: "", source: "" }], "a same-id string becomes an evidence object");
});

test("parseExcludeProposal: bare list, {_meta, entries}, malformed → fatal with the Python wording", () => {
	assert.deepEqual(parseExcludeProposal(PROPOSALS.mixed, "p.json"), PROPOSALS.mixed);
	assert.deepEqual(parseExcludeProposal({ _meta: { ts: 1 }, entries: [{ adopt_entry: "a", id: "x" }] }, "p.json"), [{ adopt_entry: "a", id: "x" }], "absent optional fields stay absent");
	assert.deepEqual(parseExcludeProposal([{ adopt_entry: "", id: "x" }, { adopt_entry: "a" }, "junk"], "p.json"), [], "entries without adopt_entry or id are dropped");
	assert.throws(() => parseExcludeProposal({ nope: 1 }, "p.json"), (error: Error) => error.message === "exclude proposal p.json: no 'entries' list");
});

test("latestExcludesProposal: newest excludes-proposal-*.json of the results dir", () => {
	const list = () => ["smoke-1.jsonl", "excludes-proposal-20261021120550.json", "excludes-proposal-20261001.json", "recheck-2.jsonl"];
	assert.equal(latestExcludesProposal(list, "/res/"), "/res/excludes-proposal-20261021120550.json");
	assert.equal(latestExcludesProposal(() => [], "/res"), undefined);
});

test("withOverrides: --only keeps the named entries, --access overrides every kept entry (copies, never the input)", () => {
	const parsed = parseConfig(toExtensionConfig(python));
	assert.ok("config" in parsed);
	const only = withOverrides(parsed.config, { only: ["tu", "kilo"] });
	assert.deepEqual(Object.keys(only.adopt), ["kilo", "tu"], "order of the original config");
	assert.equal(only.adopt.tu.access, "granted", "untouched without --access");
	const both = withOverrides(parsed.config, { only: ["tu", "kilo"], access: "any" });
	assert.equal(both.adopt.tu.access, "any");
	assert.equal(both.adopt.kilo.access, "any");
	assert.equal(parsed.config.adopt.tu.access, "granted", "the parsed config is not mutated");
	assert.ok(Object.keys(parsed.config.adopt).length > 2);
});

test("mirrorBlocks: a mirror may carry its own credential fields (env → existingApiKeyFrom → piAuth)", () => {
	const parsed = parseConfig({ ...MINIMAL, mirrorBlocks: { "tu-live": { fromPrefix: "tu@", baseUrl: "https://tu.example/v1", authHeader: true, piAuth: "tu" } } });
	assert.ok("config" in parsed, parsed.error);
	assert.deepEqual(parsed.config.mirrorBlocks["tu-live"], { fromPrefix: "tu@", decision: undefined, key: "models", name: undefined, baseUrl: "https://tu.example/v1", authHeader: true, apiKeyEnv: undefined, existingApiKeyFrom: undefined, piAuth: "tu" });
	const bad = parseConfig({ ...MINIMAL, mirrorBlocks: { x: { piAuthh: "tu" } } });
	assert.match(("error" in bad && bad.error) ?? "", /mirrorBlocks\.x\.piAuthh: unknown field/);
});

console.log(`CORE TESTS: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
