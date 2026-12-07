/**
 * model-updater probe — pure and import-free.
 *
 * Port of pis/modelupdater pipeline.py's liveness probe: one chat round trip
 * (max_tokens: 1) per model of adopt entries with `probe: true`, decision
 * models on /systemone. Only hard rejections drop a model — 404, or 400 whose
 * body says the model is invalid/unknown, or a decision model silently
 * rerouted to another backend. Throttling, 5xx and timeouts keep it, flagged
 * `degraded` so a reader can deprioritize it. One retry between attempts.
 *
 * HTTP is injected (`post`): it resolves for 2xx and rejects with
 * HttpStatusError (status + body) otherwise, and with any other error for
 * network/timeout. Parity gold: tests/model-updater/gold/probe.json — the
 * Python engine's own status strings for scripted answers.
 */

export const PROBE_DEAD = /invalid model|not found|unknown model|does not exist/i;
const USER_AGENT = "modelupdater/1.0";
const RETRY_SLEEP_MS = 2000;

/** A non-2xx HTTP answer, body included — the classification reads the body. */
export class HttpStatusError extends Error {
	readonly status: number;
	readonly body: string;

	constructor(status: number, body: string) {
		super(`HTTP ${status}`);
		this.status = status;
		this.body = body;
	}
}

export type ProbeStatus = "ok" | "dead" | "timeout/error" | `HTTP ${number}` | `rerouted:${string}`;

export interface ProbeDeps {
	post: (
		url: string,
		headers: Record<string, string>,
		body: string,
		timeoutMs: number,
		signal: AbortSignal | undefined,
	) => Promise<{ status: number; body: string }>;
	sleep: (ms: number) => Promise<void>;
	/** Base URL and resolved key of the source a rule probes through (probeSource, else its own source). */
	source: (name: string) => { baseUrl: string; apiKey: string | null };
	/** Progress per probe, for `/model-sync` (the Python engine prints the same steps). */
	onProgress?: (step: { index: number; total: number; fid: string; status: ProbeStatus }) => void;
}

export interface ProbeRule {
	source: string;
	keyPrefix: string;
	probe?: boolean;
	probeSource?: string;
	probeTimeout?: number;
	probeDelay?: number;
	probeSample?: number;
}

export interface ProbedModel {
	type?: unknown;
	[key: string]: unknown;
}

export interface ProbeOutcome {
	dead: Set<string>;
	flaky: string[];
	ok: string[];
}

/** Classify a failed attempt. An aborted signal is the caller's decision to stop — it propagates. */
function statusOf(error: unknown, signal: AbortSignal | undefined): ProbeStatus {
	if (signal?.aborted || (error as { name?: unknown } | null)?.name === "AbortError") throw error;
	if (error instanceof HttpStatusError) {
		if (error.status === 404 || (error.status === 400 && PROBE_DEAD.test(error.body))) return "dead";
		return `HTTP ${error.status}`;
	}
	return "timeout/error";
}

function authHeaders(apiKey: string | null): Record<string, string> {
	return { "Content-Type": "application/json", "User-Agent": USER_AGENT, ...(apiKey ? { Authorization: `Bearer ${apiKey}` } : {}) };
}

/** One chat liveness attempt (max_tokens: 1). */
export async function chatProbeStatus(
	deps: ProbeDeps,
	baseUrl: string,
	apiKey: string | null,
	fid: string,
	timeoutSec: number,
	signal: AbortSignal | undefined,
): Promise<ProbeStatus> {
	const body = JSON.stringify({ model: fid, max_tokens: 1, messages: [{ role: "user", content: "hi" }] });
	try {
		await deps.post(`${baseUrl}/chat/completions`, authHeaders(apiKey), body, timeoutSec * 1000, signal);
		return "ok";
	} catch (error) {
		return statusOf(error, signal);
	}
}

/** One System-One liveness attempt: the answer's model must be the requested one — a reroute is death. */
export async function decisionProbeStatus(
	deps: ProbeDeps,
	baseUrl: string,
	apiKey: string | null,
	fid: string,
	timeoutSec: number,
	signal: AbortSignal | undefined,
): Promise<ProbeStatus> {
	const bare = fid.slice(fid.indexOf("@") + 1);
	const body = JSON.stringify({
		model: fid,
		state: { note: "modelupdater decision probe" },
		questions: { ok: { type: "choice", instructions: "Is this a test?", criteria: { yes: "test", no: "not a test" } } },
	});
	try {
		const response = await deps.post(`${baseUrl}/systemone`, authHeaders(apiKey), body, timeoutSec * 1000, signal);
		let data: unknown;
		try {
			data = JSON.parse(response.body || "{}");
		} catch {
			return "timeout/error";
		}
		if (typeof data !== "object" || data === null || Array.isArray(data)) return "timeout/error";
		const responded = (data as Record<string, unknown>).model;
		if (responded === fid || responded === bare) return "ok";
		const shown = responded === undefined || responded === null ? "None" : typeof responded === "string" ? responded : String(responded);
		return `rerouted:${shown}`;
	} catch (error) {
		return statusOf(error, signal);
	}
}

/**
 * Probe every model of the `probe: true` rules (sorted by id, capped by
 * probeSample). Mutates `proposed`: flaky models get `degraded: true` and
 * `degradedReason`. Decision models never go through /chat/completions.
 */
export async function probeLiveness(
	proposed: Record<string, ProbedModel>,
	adopt: Record<string, ProbeRule>,
	deps: ProbeDeps,
	signal?: AbortSignal,
): Promise<ProbeOutcome> {
	const dead = new Set<string>();
	const flaky: string[] = [];
	const ok: string[] = [];
	const rules = Object.values(adopt).filter((cfg) => cfg.probe);
	if (rules.length === 0) return { dead, flaky, ok };

	for (const cfg of rules) {
		const source = deps.source(cfg.probeSource ?? cfg.source);
		const baseUrl = source.baseUrl.replace(/\/+$/, "");
		const timeoutSec = Math.trunc(Number(cfg.probeTimeout ?? 30));
		const delaySec = Number(cfg.probeDelay ?? 0.5);
		let ids = Object.keys(proposed)
			.filter((fid) => fid.startsWith(cfg.keyPrefix) && !dead.has(fid))
			.sort();
		if (cfg.probeSample) ids = ids.slice(0, Math.trunc(Number(cfg.probeSample)));

		for (const [index, fid] of ids.entries()) {
			const type = proposed[fid]?.type;
			const decision = type === "decision" || type === "classification";
			let status: ProbeStatus = "timeout/error";
			for (const attempt of [1, 2]) {
				status = decision
					? await decisionProbeStatus(deps, baseUrl, source.apiKey, fid, timeoutSec, signal)
					: await chatProbeStatus(deps, baseUrl, source.apiKey, fid, timeoutSec, signal);
				if (status === "ok" || status === "dead" || status.startsWith("rerouted:")) break;
				if (attempt === 1) await deps.sleep(RETRY_SLEEP_MS);
			}
			if (status === "ok") ok.push(fid);
			else if (status === "dead" || status.startsWith("rerouted:")) dead.add(fid);
			else {
				flaky.push(`${fid} (${status})`);
				proposed[fid].degraded = true;
				proposed[fid].degradedReason = status;
			}
			deps.onProgress?.({ index: index + 1, total: ids.length, fid, status });
			await deps.sleep(delaySec * 1000);
		}
	}
	return { dead, flaky, ok };
}
