// model-updater unit tests — liveness probe (plan step S5).
// Run by tests/model-updater/test.sh via node's native type stripping.
//
// gold/probe.json holds the Python engine's own chat/decision probe status for
// scripted HTTP answers (_chat_probe_status / _decision_probe_status behind a
// fake urlopen) plus the exact request it sends. The loop around them — retry,
// probeSample, probeSource routing, degraded marking — is pinned by unit tests.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { chatProbeStatus, decisionProbeStatus, HttpStatusError, probeLiveness, type ProbeDeps } from "../../extensions/lib/model-updater-probe.ts";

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

const gold = (name: string): unknown => JSON.parse(readFileSync(new URL(`./gold/${name}`, import.meta.url), "utf8"));
const PROBE = gold("probe.json") as {
	chat: { script: ([number, string] | { error: string })[]; status: string }[];
	decision: { script: ([number, string] | { error: string })[]; status: string }[];
	requests: Record<string, { url: string; timeout: number; auth: string; ua: string; body: unknown }>;
};

type Step = { status: number; body: string } | { error: string };
type Call = { url: string; headers: Record<string, string>; body: string; timeoutMs: number };

/** A scripted HTTP layer: resolves for 2xx, rejects HttpStatusError otherwise, rejects Error for faults. */
function fakeDeps(script: Step[], options: { sleeps?: number[]; baseUrl?: string; key?: string | null } = {}): ProbeDeps & { calls: Call[] } {
	const calls: Call[] = [];
	const sleeps = options.sleeps ?? [];
	return {
		calls,
		post: async (url, headers, body, timeoutMs) => {
			calls.push({ url, headers, body, timeoutMs });
			const step = script.shift();
			if (!step) throw new Error("probe script exhausted");
			if ("error" in step) throw new Error(step.error);
			if (step.status >= 200 && step.status < 300) return { status: step.status, body: step.body };
			throw new HttpStatusError(step.status, step.body);
		},
		sleep: async (ms) => {
			sleeps.push(ms);
		},
		source: () => ({ baseUrl: options.baseUrl ?? "https://unii.example/v1", apiKey: options.key === undefined ? "k" : options.key }),
	};
}

const toSteps = (script: ([number, string] | { error: string })[]): Step[] => script.map((s) => (Array.isArray(s) ? { status: s[0], body: s[1] } : { error: s.error }));

// ── parity: status classification per scripted answer ───────────────────────
await run("parity: chat probe status for every scripted answer", async () => {
	for (const testCase of PROBE.chat) {
		const deps = fakeDeps(toSteps(testCase.script));
		const status = await chatProbeStatus(deps, "https://unii.example/v1", "k", "hab@LiquidAI/d1-2B", 7, undefined);
		assert.equal(status, testCase.status, JSON.stringify(testCase.script));
		assert.equal(deps.calls.length, 1, "one attempt per call — the retry lives in the loop");
	}
});

await run("parity: decision probe status — reroute is death, missing model in the answer is rerouted:None", async () => {
	for (const testCase of PROBE.decision) {
		const deps = fakeDeps(toSteps(testCase.script));
		const status = await decisionProbeStatus(deps, "https://unii.example/v1", "k", "hab@LiquidAI/d1-2B", 7, undefined);
		assert.equal(status, testCase.status, JSON.stringify(testCase.script));
	}
});

await run("parity: the requests themselves (url, timeout, headers, body)", async () => {
	const chat = fakeDeps([{ status: 200, body: "" }]);
	await chatProbeStatus(chat, "https://unii.example/v1", "k", "hab@LiquidAI/d1-2B", 7, undefined);
	assert.deepEqual(
		{ url: chat.calls[0].url, timeout: chat.calls[0].timeoutMs / 1000, auth: chat.calls[0].headers.Authorization, ua: chat.calls[0].headers["User-Agent"], body: JSON.parse(chat.calls[0].body) },
		PROBE.requests.chat,
	);
	const decision = fakeDeps([{ status: 200, body: "{}" }]);
	await decisionProbeStatus(decision, "https://unii.example/v1", "k", "hab@LiquidAI/d1-2B", 7, undefined);
	assert.deepEqual(
		{ url: decision.calls[0].url, timeout: decision.calls[0].timeoutMs / 1000, auth: decision.calls[0].headers.Authorization, ua: decision.calls[0].headers["User-Agent"], body: JSON.parse(decision.calls[0].body) },
		PROBE.requests.decision,
	);
	const anon = fakeDeps([{ status: 200, body: "" }], { key: null });
	await chatProbeStatus(anon, "https://unii.example/v1/", null, "x@y", 3, undefined);
	assert.equal(anon.calls[0].url, "https://unii.example/v1//chat/completions", "Python joins base_url + '/chat/completions' verbatim — the loop strips trailing slashes first");
	assert.equal(Object.hasOwn(anon.calls[0].headers, "Authorization"), false, "no key → no Authorization header");
});

// ── the loop: retry, sample, routing, degraded marking ─────────────────────
await run("loop: 404 drops, 429 twice is flaky + degraded, 500 then 200 is ok (one retry, 2 s apart)", async () => {
	const proposed = {
		"a@dead": { type: "chat" },
		"a@throttled": { type: "chat" },
		"a@flapping": { type: "chat" },
		"a@fine": { type: "chat" },
	};
	const sleeps: number[] = [];
	const deps = fakeDeps(
		[
			{ status: 200, body: "" }, // a@dead? no — sorted order: a@dead, a@fine, a@flapping, a@throttled
			{ status: 200, body: "" },
			{ status: 500, body: "" },
			{ status: 200, body: "" },
			{ status: 429, body: "" },
			{ status: 429, body: "" },
		],
		{ sleeps, key: "k" },
	);
	// scripted answers per model id, one per attempt
	const answers: Record<string, Step[]> = {
		"a@dead": [{ status: 404, body: "" }],
		"a@fine": [{ status: 200, body: "" }],
		"a@flapping": [{ status: 500, body: "" }, { status: 200, body: "" }],
		"a@throttled": [{ status: 429, body: "" }, { status: 429, body: "" }],
	};
	deps.post = async (url, headers, body, timeoutMs) => {
		deps.calls.push({ url, headers, body, timeoutMs });
		const id = JSON.parse(body).model as string;
		const step = answers[id]?.shift();
		if (!step) throw new Error(`unexpected probe of ${id}`);
		if ("error" in step) throw new Error(step.error);
		if (step.status >= 200 && step.status < 300) return { status: step.status, body: step.body };
		throw new HttpStatusError(step.status, step.body);
	};
	const outcome = await probeLiveness(proposed, { a: { source: "unii", keyPrefix: "a@", probe: true, probeDelay: 1.5 } }, deps);
	assert.deepEqual([...outcome.dead], ["a@dead"]);
	assert.deepEqual(outcome.flaky, ["a@throttled (HTTP 429)"]);
	assert.deepEqual(outcome.ok, ["a@fine", "a@flapping"]);
	assert.deepEqual([proposed["a@throttled"].degraded, proposed["a@throttled"].degradedReason], [true, "HTTP 429"]);
	assert.equal(proposed["a@fine"].degraded, undefined);
	// sorted order a@dead, a@fine, a@flapping, a@throttled — the delay follows every probe, the 2 s only the retry
	assert.deepEqual(sleeps, [1500, 1500, 2000, 1500, 2000, 1500], "delay after every probe; 2 s before the one retry");
	assert.ok(deps.calls.every((c) => c.url === "https://unii.example/v1/chat/completions"));
});

await run("loop: decision models probe /systemone and never /chat/completions; a reroute is death", async () => {
	const proposed = { "d@cls": { type: "decision" }, "d@chat": { type: "chat" } };
	const deps = fakeDeps([], { sleeps: [] });
	deps.post = async (url, headers, body) => {
		deps.calls.push({ url, headers, body, timeoutMs: 0 });
		if (url.endsWith("/systemone")) return { status: 200, body: JSON.stringify({ model: "other@backend" }) };
		return { status: 200, body: "" };
	};
	const outcome = await probeLiveness(proposed, { d: { source: "unii", keyPrefix: "d@", probe: true } }, deps);
	assert.deepEqual([...outcome.dead], ["d@cls"]);
	assert.deepEqual(outcome.ok, ["d@chat"]);
	// d@chat sorts before d@cls
	assert.deepEqual(deps.calls.map((c) => c.url.replace("https://unii.example/v1", "")), ["/chat/completions", "/systemone"]);
});

await run("loop: probeSource routes through another source's base URL and key; probeSample caps the sorted first N", async () => {
	const sleeps: number[] = [];
	const deps = fakeDeps([{ status: 200, body: "" }, { status: 200, body: "" }], { sleeps });
	deps.source = (name) => {
		assert.equal(name, "unii", "probeSource=unii although the rule reads the kilo catalog");
		return { baseUrl: "https://unii.example/v1", apiKey: "route-key" };
	};
	const outcome = await probeLiveness(
		{ "kilo@b": {}, "kilo@a": {}, "kilo@c": {}, "kilo@d": {} },
		{ kilo: { source: "kilo", keyPrefix: "kilo@", probe: true, probeSource: "unii", probeSample: 2, probeDelay: 0 } },
		deps,
	);
	assert.deepEqual(outcome.ok, ["kilo@a", "kilo@b"], "first two sorted ids only");
	assert.deepEqual(deps.calls.map((c) => c.headers.Authorization), ["Bearer route-key", "Bearer route-key"]);
	assert.deepEqual(deps.calls.map((c) => c.timeoutMs), [30000, 30000], "probeTimeout defaults to 30 s");
});

await run("loop: nothing probed without probe:true rules; an aborted signal propagates as an error from post", async () => {
	const deps = fakeDeps([]);
	assert.deepEqual(await probeLiveness({ "x@a": {} }, { x: { source: "unii", keyPrefix: "x@" } }, deps), { dead: new Set(), flaky: [], ok: [] });
	assert.equal(deps.calls.length, 0);
	const abort = new AbortController();
	abort.abort();
	const deps2 = fakeDeps([{ error: "AbortError" }], { sleeps: [] });
	deps2.post = async (url, headers, body, timeoutMs, signal) => {
		signal?.throwIfAborted();
		return { status: 200, body: "" };
	};
	await assert.rejects(() => probeLiveness({ "x@a": {} }, { x: { source: "unii", keyPrefix: "x@", probe: true } }, deps2, abort.signal), /AbortError/);
});

console.log(`CORE TESTS: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
