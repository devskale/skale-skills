// model-updater unit tests — System-One classifier dialect (plan step S6).
// Run by tests/model-updater/test.sh via node's native type stripping.
//
// Port of pis/extensions/decision-classifier.ts: the request shape (id verbatim,
// bool→noul), the answer mapping (noul→bool + probability), the usage mapping
// and every failure path (no key, images, HTTP error, abort).
import assert from "node:assert/strict";
import {
	createSystemOneClassifier,
	fromUpstreamAnswers,
	SystemOneHttpError,
	systemOneRequest,
	toUpstreamQuestions,
	usageFrom,
} from "../../extensions/lib/model-updater-classifier.ts";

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

const MODEL = { id: "hab@LiquidAI/d1-2B", provider: "unii-decision", api: "typesafe-system-one", baseUrl: "https://unii.example/v1/" };
const QUESTIONS = {
	team: { type: "choice", instructions: "Which team?", criteria: { a: "A", b: "B" } },
	ok: { type: "bool", instructions: "Is this a test?" },
};

await run("dialect: bool → noul on the way up, other fields untouched", () => {
	const up = toUpstreamQuestions(QUESTIONS);
	assert.equal(up.ok?.type, "noul");
	assert.equal(up.ok?.instructions, "Is this a test?");
	assert.equal(up.team, QUESTIONS.team, "non-bool questions pass by reference, unchanged");
	assert.deepEqual(toUpstreamQuestions(undefined), {});
});

await run("dialect: noul → bool with probability on the way back", () => {
	const back = fromUpstreamAnswers({
		ok: { type: "noul", noul: 0.82, answers: ["yes"] },
		team: { type: "choice", choice: "a", probabilities: { a: 0.9, b: 0.1 } },
	});
	assert.deepEqual(back.ok, { type: "noul", noul: 0.82, answers: ["yes"], type: "bool", probability: 0.82 } as unknown);
	assert.equal(back.team.type, "choice");
	assert.deepEqual(fromUpstreamAnswers(undefined), {});
});

await run("request: id verbatim (prefix included), state as is, questions mapped, trailing slash of baseUrl trimmed", () => {
	const request = systemOneRequest(MODEL, { state: { note: "x" }, questions: QUESTIONS });
	assert.equal(request.url, "https://unii.example/v1/systemone");
	assert.deepEqual(JSON.parse(request.body), { model: "hab@LiquidAI/d1-2B", state: { note: "x" }, questions: toUpstreamQuestions(QUESTIONS) });
});

await run("usage: input/output tokens summed, cost zero, absent → undefined", () => {
	assert.deepEqual(usageFrom({ usage: { input_tokens: 12, output_tokens: 3 } }), {
		input: 12, output: 3, cacheRead: 0, cacheWrite: 0, totalTokens: 15,
		cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 },
	});
	assert.deepEqual(usageFrom({ usage: {} })?.totalTokens, 0);
	assert.equal(usageFrom({}), undefined);
	assert.equal(usageFrom("junk"), undefined);
});

await run("classify: ok — answers mapped, usage attached, identity fields set", async () => {
	const calls: { url: string; headers: Record<string, string>; body: unknown }[] = [];
	const classifier = createSystemOneClassifier({
		now: () => 42,
		postJson: async (url, headers, body) => {
			calls.push({ url, headers, body: JSON.parse(body) });
			return { model: "hab@LiquidAI/d1-2B", answers: { ok: { type: "noul", noul: 0.7 } }, usage: { input_tokens: 5, output_tokens: 1 } };
		},
	});
	const result = await classifier.classify(MODEL, { state: { s: 1 }, questions: QUESTIONS }, { apiKey: "secret" });
	assert.equal(result.stopReason, "stop");
	assert.equal(result.model, "hab@LiquidAI/d1-2B");
	assert.equal(result.provider, "unii-decision");
	assert.equal(result.api, "typesafe-system-one");
	assert.equal(result.timestamp, 42);
	assert.deepEqual(result.answers, { ok: { type: "noul", noul: 0.7, type: "bool", probability: 0.7 } });
	assert.equal(result.usage?.totalTokens, 6);
	assert.equal(calls[0]?.headers.Authorization, "Bearer secret");
	assert.equal(calls[0]?.url, "https://unii.example/v1/systemone");
	assert.equal((calls[0]?.body as { model: string }).model, "hab@LiquidAI/d1-2B");
});

await run("classify: no key, images, HTTP error, abort — each a terminal result, never a throw", async () => {
	const classifier = createSystemOneClassifier({ postJson: async () => ({}) });
	const noKey = await classifier.classify(MODEL, { state: {} });
	assert.equal(noKey.stopReason, "error");
	assert.match(noKey.errorMessage ?? "", /No proxy token for provider 'unii-decision'/);
	const images = await classifier.classify(MODEL, { state: {}, images: ["data:image/png;base64,x"] }, { apiKey: "k" });
	assert.equal(images.stopReason, "error");
	assert.equal(images.errorMessage, "decision models do not support image input");
	const failing = createSystemOneClassifier({ postJson: async () => { throw new SystemOneHttpError(503, { error: "upstream" }); } });
	const http = await failing.classify(MODEL, { state: {} }, { apiKey: "k" });
	assert.equal(http.stopReason, "error");
	assert.equal(http.errorMessage, 'HTTP 503: {"error":"upstream"}');
	const abort = new AbortController();
	abort.abort();
	const aborted = await failing.classify(MODEL, { state: {} }, { apiKey: "k", signal: abort.signal });
	assert.equal(aborted.stopReason, "aborted");
	assert.deepEqual(aborted.answers, {});
});

console.log(`CORE TESTS: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
