/**
 * model-updater baseline probe — a test harness fixture, NOT an extension of the package.
 *
 * tests/model-updater/test.sh copies this file into a throwaway agent dir
 * (PI_CODING_AGENT_DIR=$(mktemp -d)) and runs the real pi CLI against it. The probe
 * registers one dynamic provider whose refreshModels() logs every call together with
 * the phase flags pi hands in. That answers, hermetically and offline, which pi entry
 * points reach extension-registered providers at all:
 *
 *   pi.registerProvider()   → refresh({ allowNetwork: false })   (restore from the store)
 *   session start           → depends on the mode (measured: interactive/rpc yes, print no)
 *   pi update --models      → measured; the suite reports it as INFO, never as FAIL
 *   /probe-sync             → ctx.modelRegistry.refresh() from an extension command
 *
 * Facts pinned by the probe so far (pi 1.8.0): `pi.modelRegistry` is undefined while the
 * factory runs (the registry is bound when the AgentSession constructs its ExtensionRunner),
 * so a refresh cannot be awaited from the factory; commands and events receive it via ctx.
 *
 * The provider talks to 127.0.0.1:9 (nothing listens there) and fetches nothing: the
 * baseline needs no network. The key is a literal dummy on purpose — the temp agent dir
 * has no auth.json, and the probe must stay "configured" for pi to run its network phase.
 */
import { appendFileSync } from "node:fs";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";

const LOG = process.env.PROBE_LOG;

const PROBE_MODEL = {
	type: "chat" as const,
	id: "x@one",
	name: "Probe One",
	provider: "probe",
	api: "openai-completions" as const,
	baseUrl: "http://127.0.0.1:9/v1",
	reasoning: false,
	input: ["text" as const],
	cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
	contextWindow: 8192,
	maxTokens: 1024,
};

export default async function (pi: ExtensionAPI) {
	if (!LOG) return;
	const log = (entry: Record<string, unknown>) => appendFileSync(LOG, `${JSON.stringify(entry)}\n`);
	log({ event: "factory", registryInFactory: pi.modelRegistry !== undefined && pi.modelRegistry !== null });

	pi.registerProvider("probe", {
		name: "probe",
		baseUrl: "http://127.0.0.1:9/v1",
		api: "openai-completions",
		apiKey: "probe-not-a-secret",
		models: [],
		// The stored list is pi's own AnyModel[] shape; pi re-reads it as definitions.
		refreshModels: async (context) => {
			const restored = [...(context.stored?.models ?? [])];
			log({
				event: "refresh",
				allowNetwork: context.allowNetwork,
				force: context.force === true,
				stored: restored.length,
			});
			if (!context.allowNetwork || context.signal.aborted) return restored as never[];
			await context.publish({ persist: { models: [PROBE_MODEL], checkedAt: Date.now() } });
			return [PROBE_MODEL];
		},
	});

	pi.on("session_start", async (_event, ctx) => {
		const has = ctx.modelRegistry !== undefined && ctx.modelRegistry !== null;
		log({
			event: "session_start",
			registry: has,
			models: has ? ctx.modelRegistry.getAll().filter((m) => m.provider === "probe").length : null,
		});
	});

	pi.registerCommand("probe-sync", {
		description: "Baseline probe: force a network refresh of the probe provider.",
		handler: async (_args, ctx) => {
			const result = await ctx.modelRegistry.refresh({ providers: ["probe"], allowNetwork: true, force: true });
			log({
				event: "command",
				errors: [...result.errors.keys()],
				models: ctx.modelRegistry.getAll().filter((m) => m.provider === "probe").length,
			});
		},
	});
}
