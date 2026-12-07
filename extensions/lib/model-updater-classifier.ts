/**
 * model-updater classifier — pure and import-free.
 *
 * The System-One dialect behind the `unii-decision` classifier provider, ported
 * from pis/extensions/decision-classifier.ts: decision models (catalog type
 * "decision"/"classification") answer typed questions about JSON state with a
 * probability per label instead of chatting. pi's classifier contract asks
 * `type: "bool"`; the uniinfer System-One endpoint expects `type: "noul"` and
 * answers `{type: "noul", noul: p}` — mapped in both directions here.
 *
 * HTTP is injected (`postJson`), so the request shape, the usage mapping and
 * every failure path are unit-tested without a network.
 */

export interface ClassifierQuestion {
	type?: string;
	[key: string]: unknown;
}

export interface ClassifierContext {
	state?: unknown;
	questions?: Record<string, ClassifierQuestion>;
	images?: unknown[];
}

export interface ClassifierModel {
	id: string;
	provider?: string;
	api?: string;
	baseUrl?: string;
}

export interface ClassifierOptions {
	apiKey?: string;
	signal?: AbortSignal;
}

export interface ClassifierResult {
	api: string | undefined;
	provider: string | undefined;
	model: string;
	answers: Record<string, unknown>;
	stopReason: "stop" | "error" | "aborted";
	timestamp: number;
	usage?: {
		input: number;
		output: number;
		cacheRead: number;
		cacheWrite: number;
		totalTokens: number;
		cost: { input: number; output: number; cacheRead: number; cacheWrite: number; total: number };
	};
	errorMessage?: string;
}

/** pi question → upstream: `bool` becomes `noul`, everything else passes unchanged. */
export function toUpstreamQuestions(questions: Record<string, ClassifierQuestion> | undefined): Record<string, ClassifierQuestion> {
	const out: Record<string, ClassifierQuestion> = {};
	for (const [id, question] of Object.entries(questions ?? {})) {
		out[id] = question?.type === "bool" ? { ...question, type: "noul" } : question;
	}
	return out;
}

/** upstream answer → pi: `noul` becomes `bool` with its probability, everything else passes unchanged. */
export function fromUpstreamAnswers(answers: Record<string, Record<string, unknown>> | undefined): Record<string, Record<string, unknown>> {
	const out: Record<string, Record<string, unknown>> = {};
	for (const [id, answer] of Object.entries(answers ?? {})) {
		out[id] = answer?.type === "noul" ? { ...answer, type: "bool", probability: answer.noul } : answer;
	}
	return out;
}

/** The request the endpoint receives: model id verbatim (prefix included), state, mapped questions. */
export function systemOneRequest(model: ClassifierModel, context: ClassifierContext): { url: string; body: string } {
	return {
		url: `${String(model.baseUrl ?? "").replace(/\/+$/, "")}/systemone`,
		body: JSON.stringify({ model: model.id, state: context.state, questions: toUpstreamQuestions(context.questions) }),
	};
}

function isRecord(value: unknown): value is Record<string, unknown> {
	return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** Map the endpoint's usage block onto pi's usage shape (zeros when absent). */
export function usageFrom(body: unknown): ClassifierResult["usage"] {
	const usage = isRecord(body) ? body.usage : undefined;
	if (!isRecord(usage)) return undefined;
	const input = Number(usage.input_tokens ?? 0);
	const output = Number(usage.output_tokens ?? 0);
	return {
		input,
		output,
		cacheRead: 0,
		cacheWrite: 0,
		totalTokens: input + output,
		cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0, total: 0 },
	};
}

export interface SystemOneDeps {
	/** POST with auth; resolves for 2xx with the parsed body, rejects with { status, body } otherwise. */
	postJson: (
		url: string,
		headers: Record<string, string>,
		body: string,
		signal: AbortSignal | undefined,
	) => Promise<unknown>;
	now?: () => number;
}

/** The `classifiers["typesafe-system-one"]` implementation of a registered decision provider. */
export function createSystemOneClassifier(deps: SystemOneDeps): {
	classify: (model: ClassifierModel, context: ClassifierContext, options?: ClassifierOptions) => Promise<ClassifierResult>;
} {
	return {
		classify: async (model, context, options) => {
			const out: ClassifierResult = {
				api: model.api,
				provider: model.provider,
				model: model.id,
				answers: {},
				stopReason: "stop",
				timestamp: (deps.now ?? Date.now)(),
			};
			try {
				if (!options?.apiKey) {
					throw new Error(`No proxy token for provider '${model.provider ?? "?"}' — the credential reuse found no key`);
				}
				if (context.images && context.images.length > 0) throw new Error("decision models do not support image input");
				const request = systemOneRequest(model, context);
				const body = await deps.postJson(
					request.url,
					{ "Content-Type": "application/json", Authorization: `Bearer ${options.apiKey}` },
					request.body,
					options.signal,
				);
				const usage = usageFrom(body);
				if (usage) out.usage = usage;
				out.answers = fromUpstreamAnswers((isRecord(body) ? body.answers : undefined) as Record<string, Record<string, unknown>> | undefined);
				return out;
			} catch (error) {
				out.stopReason = options?.signal?.aborted ? "aborted" : "error";
				out.errorMessage = error instanceof Error ? error.message : String(error);
				return out;
			}
		},
	};
}

/** An HTTP error as the wiring's postJson rejects with it — message identical to the pis extension. */
export class SystemOneHttpError extends Error {
	readonly status: number;

	constructor(status: number, body: unknown) {
		super(`HTTP ${status}: ${JSON.stringify(body).slice(0, 200)}`);
		this.status = status;
	}
}
