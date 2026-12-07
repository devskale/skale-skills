/**
 * model-updater — pi-native model catalog with feature parity to pis/modelupdater.
 *
 * pi keeps the curated model list itself fresh instead of a generator rewriting
 * ~/.pi/agent/models.json: the extension registers the target provider with a
 * `refreshModels` hook, pi persists the result in models-store.json, and every
 * host syncs itself (`/model-sync` in a session, `pi -p "/model-sync apply"`
 * headless). Adopt rules, sources, probe, mirrors, classifiers — the whole
 * modelupdater policy — carry over in the same vocabulary.
 *
 * Opt-in: without <agent-dir>/model-updater.json nothing is registered, no
 * network is touched, nothing is written.
 *
 * This file is wiring only. Policy, filters, adapters, the refresh state machine
 * and the System-One dialect live in ./lib/model-updater-*.ts (import-free,
 * unit-tested against the Python engine's own output — tests/model-updater/).
 * Plan, findings and log: extensions/model-updater.md.
 *
 * Credentials are reused, never copied: the provider's key is read once from
 * pi's own auth.json (the `piAuth`/`existingApiKeyFrom` provider) and held in
 * memory for the registration — the same source pi itself and the unii chat
 * provider use. Nothing is written anywhere, nothing is logged.
 */
import { copyFileSync, readFileSync, readdirSync, writeFileSync, writeSync } from "node:fs";
import { homedir } from "node:os";
import { dirname, join, resolve } from "node:path";
import type { ExtensionAPI, ExtensionCommandContext, ProviderConfig, ProviderModelConfig } from "@earendil-works/pi-coding-agent";
import type { RefreshModelsContext } from "@earendil-works/pi-ai";
import { parseSyncArgs } from "./lib/model-updater-args";
import { createSystemOneClassifier, SystemOneHttpError } from "./lib/model-updater-classifier";
import {
	buildAdopted,
	buildMirrorBlocks,
	configPath,
	diffReport,
	explainModel,
	inertExcludes,
	latestExcludesProposal,
	loadConfig,
	mergeExcludes,
	parseExcludeProposal,
	preserveCurated,
	renderDropGroups,
	renderPlan,
	smokeprobeHint,
	staleWarnings,
	withOverrides,
	type Access,
	type AdoptConfig,
	type SourceConfig,
	type TargetProviderConfig,
	type UpdaterConfig,
} from "./lib/model-updater-core";
import { HttpStatusError, probeLiveness } from "./lib/model-updater-probe";
import { computeSelection, createRefreshModels, type PiModelLike, type RefreshContext, type RefreshDeps, type RefreshReport, type Selection } from "./lib/model-updater-refresh";
import { loadSource, refreshFleetAlias } from "./lib/model-updater-sources";

const HTTP_TIMEOUT_MS = 30_000;
const CLASSIFIER_API = "typesafe-system-one";
/** Fields pi adds to every live model — stripped before a live list serves as "previous". */
const PI_RUNTIME_FIELDS = ["api", "provider", "baseUrl", "headers"];
const ZERO_COST = { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 };
/** pi's hook types are stricter than the engine's free-form models — one cast per hook, at the registration. */
type PiHook = (context: RefreshModelsContext) => Promise<ProviderModelConfig[]>;

function agentDir(): string {
	return process.env.PI_CODING_AGENT_DIR || join(homedir(), ".pi", "agent");
}

class HttpError extends Error {
	readonly status: number;
	readonly body: string;

	constructor(status: number, body: string) {
		super(`HTTP ${status} ${body.slice(0, 200)}`);
		this.status = status;
		this.body = body;
	}
}

function authorize(apiKey: string | null): Record<string, string> {
	return apiKey ? { Authorization: `Bearer ${apiKey}` } : {};
}

/** Abort when either signal aborts (AbortSignal.any is too new for the repo's @types/node). */
function anySignal(first: AbortSignal, second: AbortSignal): AbortSignal {
	const controller = new AbortController();
	const abort = (): void => controller.abort((first.aborted ? first : second).reason);
	if (first.aborted || second.aborted) abort();
	else {
		first.addEventListener("abort", abort, { once: true });
		second.addEventListener("abort", abort, { once: true });
	}
	return controller.signal;
}

function withTimeout(signal: AbortSignal | undefined, ms = HTTP_TIMEOUT_MS): AbortSignal {
	const timeout = AbortSignal.timeout(ms);
	return signal ? anySignal(signal, timeout) : timeout;
}

/** GET → JSON, 2xx only; every other answer rejects with status + body. */
async function fetchJson(url: string, headers: Record<string, string>, signal: AbortSignal | undefined): Promise<unknown> {
	const response = await fetch(url, { headers: { "User-Agent": "modelupdater/1.0", ...headers }, signal: withTimeout(signal) });
	const text = await response.text();
	if (!response.ok) throw new HttpError(response.status, text);
	return JSON.parse(text);
}

/** POST → status + text, 2xx resolves; every other answer rejects with HttpStatusError (body included). */
async function postText(
	url: string,
	headers: Record<string, string>,
	body: string,
	timeoutMs: number,
	signal: AbortSignal | undefined,
): Promise<{ status: number; body: string }> {
	const response = await fetch(url, { method: "POST", headers, body, signal: withTimeout(signal, timeoutMs) });
	const text = await response.text();
	if (!response.ok) throw new HttpStatusError(response.status, text);
	return { status: response.status, body: text };
}

/** POST → parsed JSON for the classifier; non-2xx rejects with SystemOneHttpError (message as the pis extension). */
async function postJson(url: string, headers: Record<string, string>, body: string, signal: AbortSignal | undefined): Promise<unknown> {
	const response = await fetch(url, { method: "POST", headers, body, signal: withTimeout(signal) });
	const text = await response.text();
	const parsed = text ? JSON.parse(text) : {};
	if (!response.ok) throw new SystemOneHttpError(response.status, parsed);
	return parsed;
}

/** {provider id → key} from pi's auth.json — the one credential source everything reuses. */
function readAuthKeys(agent: string): Record<string, string> {
	try {
		const raw = JSON.parse(readFileSync(join(agent, "auth.json"), "utf8")) as Record<string, { key?: unknown }>;
		const keys: Record<string, string> = {};
		for (const [id, entry] of Object.entries(raw ?? {})) {
			if (entry && typeof entry === "object" && typeof entry.key === "string") keys[id] = entry.key;
		}
		return keys;
	} catch {
		// loud-ok: no (readable) auth.json simply means nothing to reuse — the provider is reported unconfigured below.
		return {};
	}
}

/** The static models.json block named by seedFrom — "previous" while the provider's own store is empty. */
function readSeedPrevious(agent: string, seedFrom: string | undefined): PiModelLike[] {
	if (!seedFrom) return [];
	try {
		const raw = JSON.parse(readFileSync(join(agent, "models.json"), "utf8")) as { providers?: Record<string, { models?: unknown }> };
		const models = raw.providers?.[seedFrom]?.models;
		return Array.isArray(models) ? (models as PiModelLike[]) : [];
	} catch {
		// loud-ok: no models.json or no such block — nothing to seed from, the first plan starts from zero.
		return [];
	}
}

/** modelupdater's resolve_api_key order: env → existingApiKeyFrom → piAuth; the live key covers a source sharing the target's credential. */
function resolveKey(
	scfg: SourceConfig | undefined,
	keys: Record<string, string>,
	liveKey: string | undefined,
	target: TargetProviderConfig,
): string | null {
	const fromEnv = scfg?.apiKeyEnv ? process.env[scfg.apiKeyEnv] : undefined;
	if (fromEnv) return fromEnv;
	if (scfg?.existingApiKeyFrom && keys[scfg.existingApiKeyFrom]) return keys[scfg.existingApiKeyFrom];
	if (scfg?.piAuth && keys[scfg.piAuth]) return keys[scfg.piAuth];
	const sharesCredential = scfg !== undefined
		&& ((scfg.piAuth !== undefined && scfg.piAuth === target.piAuth) || (scfg.existingApiKeyFrom !== undefined && scfg.existingApiKeyFrom === target.existingApiKeyFrom));
	if (liveKey && sharesCredential) return liveKey;
	return null;
}

const sleep = (ms: number): Promise<void> => new Promise((done) => setTimeout(done, ms));

/** A pi live model → the engine's "previous entry" shape (runtime fields stripped, curated fields kept). */
function toPrevious(model: Record<string, unknown>): PiModelLike {
	const out = { ...model } as PiModelLike;
	for (const field of PI_RUNTIME_FIELDS) delete out[field];
	return out;
}

/** modelupdater's plan: header, counts, +/−/~ lines, mirrors, drops, stale, inert, probe progress, smoke hint — or the --json form. */
function renderSelection(
	selection: { report: RefreshReport; proposedCount: number },
	currentCount: number,
	effective: UpdaterConfig,
	flags: { json: boolean; access?: Access },
	progress: string[],
	written: boolean,
): string[] {
	const { report } = selection;
	const sources = [...new Set(Object.values(effective.adopt).map((entry) => entry.source))].sort().join(", ");
	if (flags.json) {
		const drops: Record<string, string[]> = {};
		for (const record of report.trace) {
			const key = `${record.adopt_entry}/${record.filter}`;
			(drops[key] ??= []).push(record.model.includes("@") ? record.model.slice(record.model.indexOf("@") + 1) : record.model);
		}
		return [
			JSON.stringify({
				sources,
				provider: report.providerId,
				current: currentCount,
				proposed: selection.proposedCount,
				...report.plan,
				drops,
				stale_adopted: report.stale.map((line) => line.trim().split(" ")[2]),
				mirrors: report.mirrors?.lines ?? [],
				malformed: report.malformed,
				loaded: report.loaded,
				probe: report.probed ? { ok: report.probed.ok, flaky: report.probed.flaky, dead: [...report.probed.dead] } : undefined,
				written,
			}),
		];
	}
	// Probe progress comes first — it happens before the plan exists (the Python engine prints it the same way).
	const lines = [...progress];
	lines.push(...renderPlan({
		providerName: report.providerId,
		sourceNames: sources,
		accessDesc: flags.access ?? `per-entry, default ${effective.defaultAccess}`,
		currentCount,
		proposedCount: selection.proposedCount,
		plan: report.plan,
		probe: report.probed ? { ok: report.probed.ok, flaky: report.probed.flaky, dead: report.probed.dead } : undefined,
		mirrorLines: report.mirrors?.lines,
		trace: report.trace,
		staleLines: report.stale,
		inertLines: report.inert,
	}));
	lines.push(smokeprobeHint(report.plan.add));
	return lines;
}

export default function (pi: ExtensionAPI) {
	const configFile = configPath(agentDir());
	const loaded = loadConfig(configFile, (file) => readFileSync(file, "utf8"));
	if (loaded.status === "missing") return;
	if (loaded.status === "invalid") {
		console.error(`model-updater: ${loaded.error}\n  nothing registered — fix ${configFile}`);
		return;
	}
	const cfg = loaded.config;
	const configDir = dirname(configFile);
	const target = cfg.targetProvider;
	const keys = readAuthKeys(agentDir());
	const reusedKey = target.existingApiKeyFrom && keys[target.existingApiKeyFrom]
		? keys[target.existingApiKeyFrom]
		: target.piAuth && keys[target.piAuth]
			? keys[target.piAuth]
			: undefined;
	if (!target.apiKeyEnv && !reusedKey) {
		console.error(`model-updater: no credential for '${target.id}' — set piAuth/existingApiKeyFrom to a logged-in provider, or apiKeyEnv; the provider stays unconfigured`);
	}
	const targetApiKey = target.apiKeyEnv ? `$${target.apiKeyEnv}` : reusedKey;
	const seed = readSeedPrevious(agentDir(), target.seedFrom);

	const pipeline = { buildAdopted, buildMirrorBlocks, preserveCurated, diffReport, staleWarnings, inertExcludes, renderDropGroups };
	const state = {
		probe: false,
		aliasRefresh: false,
		notes: [] as string[],
		progress: [] as string[],
		lastReport: undefined as RefreshReport | undefined,
		inflight: undefined as Promise<Selection> | undefined,
		/** `--only`/`--access` hold for exactly one apply, like the CLI flags hold for one run. */
		override: undefined as UpdaterConfig | undefined,
	};
	/** Per provider id: the list restored from the store or published last — "previous" for keep pins, curated fields, mirrors. */
	const previous: Record<string, PiModelLike[]> = {};
	const mirrorCfg = cfg.mirrorBlocks;
	const mirrorIds = Object.keys(mirrorCfg);

	const previousBlocks = (): Record<string, Record<string, unknown>> =>
		Object.fromEntries(mirrorIds.map((name) => [name, { [mirrorCfg[name]?.key ?? "models"]: previous[name] ?? [] }]));

	const liveConfig = (): UpdaterConfig => state.override ?? cfg;

	const baseDeps = (): RefreshDeps => ({
		config: liveConfig(),
		pipeline,
		previousBlocks,
		now: () => Date.now(),
		loadCatalog: async (name, context) => {
			const scfg = liveConfig().sources[name];
			const key = resolveKey(scfg, keys, context.credential?.key, target);
			return loadSource(name, scfg ?? { type: "proxy", url: "" }, {
				fetchJson: (url, apiKey) => fetchJson(url, authorize(apiKey), context.signal),
				apiKey: key,
				catalogFile: cfg.catalogFile ? resolve(configDir, cfg.catalogFile) : undefined,
				readJsonFile: (file) => JSON.parse(readFileSync(file, "utf8")),
			});
		},
		get probe(): NonNullable<RefreshDeps["probe"]> | undefined {
			if (!state.probe) return undefined;
			return (proposed, adopt, context) =>
				probeLiveness(proposed, adopt, {
					post: postText,
					sleep,
					source: (name) => ({ baseUrl: liveConfig().sources[name]?.url ?? "", apiKey: resolveKey(liveConfig().sources[name], keys, context.credential?.key, target) }),
					onProgress: (step) => state.progress.push(`  [${step.index}/${step.total}] ${step.fid} → ${step.status}`),
				}, context.signal);
		},
		get refreshAlias(): NonNullable<RefreshDeps["refreshAlias"]> | undefined {
			if (!state.aliasRefresh) return undefined;
			return async (rule, context) => {
				const scfg = liveConfig().sources[rule.source];
				const note = await refreshFleetAlias(
					{
						baseUrl: scfg?.url ?? "",
						apiKey: resolveKey(scfg, keys, context.credential?.key, target),
						getJson: (url, apiKey) => fetchJson(url, authorize(apiKey), context.signal),
						sleep,
					},
					rule.catalogProvider,
				);
				state.notes.push(`[alias-refresh] ${note}`);
				return note;
			};
		},
	});

	/** One selection per refresh wave, shared by every provider of this config (pi refreshes them concurrently). */
	const sharedSelection = (context: RefreshContext): Promise<Selection> => {
		if (!state.inflight) {
			state.inflight = computeSelection(baseDeps(), {
				previousList: previous[target.id] ?? [],
				signal: context.signal,
				apiKey: context.credential?.key,
			}).finally(() => {
				state.inflight = undefined;
			});
		}
		return state.inflight;
	};

	/** The hook of one provider: remember its restored list, then restore / TTL / compute / publish. */
	const hookFor = (providerId: string, pick?: (selection: Selection) => PiModelLike[], report = false): PiHook => {
		const deps: RefreshDeps = {
			...baseDeps(),
			compute: (_deps, context) => sharedSelection(context),
			config: { ...liveConfig(), targetProvider: { id: providerId } },
		};
		if (report) deps.onReport = (latest) => void (state.lastReport = latest);
		const hook = createRefreshModels(deps, pick);
		return (async (context: RefreshModelsContext) => {
			const restored = (context.stored?.models ?? []) as unknown as PiModelLike[];
			// An empty store starts from the seed block (migration from the static block); a stored list — even an
			// empty selection once published with checkedAt — is the provider's own history and wins.
			previous[providerId] = restored.length > 0 || context.stored?.checkedAt !== undefined ? restored : providerId === target.id ? seed : restored;
			return hook(context as RefreshContext) as unknown as Promise<ProviderModelConfig[]>;
		}) as PiHook;
	};

	// ── the target provider ────────────────────────────────────────────────
	pi.registerProvider(target.id, {
		name: target.name ?? target.id,
		baseUrl: target.baseUrl,
		api: (target.api as ProviderConfig["api"]) ?? "openai-completions",
		authHeader: target.authHeader ?? false,
		apiKey: targetApiKey,
		models: [],
		refreshModels: hookFor(target.id, undefined, true),
	});

	// ── mirror providers: a models mirror is its own chat provider, a classifiers mirror its own decision provider ──
	for (const name of mirrorIds) {
		const mirror = mirrorCfg[name];
		const key = mirror.key ?? "models";
		const baseUrl = mirror.baseUrl ?? (key === "classifiers" ? target.baseUrl : undefined);
		if (!baseUrl) {
			console.error(`model-updater: mirrorBlocks '${name}': a models mirror needs its own baseUrl — not registered`);
			continue;
		}
		// A mirror with its own credential (piAuth/existingApiKeyFrom/apiKeyEnv) authenticates as that provider; else as the target.
		const mirrorKey = mirror.existingApiKeyFrom && keys[mirror.existingApiKeyFrom]
			? keys[mirror.existingApiKeyFrom]
			: mirror.piAuth && keys[mirror.piAuth]
				? keys[mirror.piAuth]
				: targetApiKey;
		const apiKey = mirror.apiKeyEnv ? `$${mirror.apiKeyEnv}` : mirrorKey;
		if (!mirror.apiKeyEnv && mirror.piAuth && !keys[mirror.piAuth]) {
			console.error(`model-updater: mirrorBlocks '${name}': no stored credential for '${mirror.piAuth}' — falling back to the target's key`);
		}
		const common = { name: mirror.name ?? name, baseUrl, authHeader: mirror.authHeader ?? false, apiKey, models: [] };
		if (key === "classifiers") {
			pi.registerProvider(name, {
				...common,
				classifiers: { [CLASSIFIER_API]: createSystemOneClassifier({ postJson }) as unknown as NonNullable<ProviderConfig["classifiers"]>[string] },
				refreshModels: hookFor(name, (selection) =>
					(selection.mirrors?.blocks[name]?.entries ?? []).map((entry) => ({
						type: "classifier",
						id: String(entry.id),
						name: typeof entry.name === "string" ? entry.name : String(entry.id),
						api: CLASSIFIER_API,
						baseUrl,
						input: Array.isArray(entry.input) ? (entry.input as ("text" | "image")[]) : ["text"],
						cost: typeof entry.cost === "object" && entry.cost !== null ? (entry.cost as ProviderModelConfig["cost"]) : ZERO_COST,
						contextWindow: typeof entry.contextWindow === "number" ? entry.contextWindow : 32768,
					})),
				),
			});
		} else {
			pi.registerProvider(name, {
				...common,
				api: "openai-completions",
				refreshModels: hookFor(name, (selection) => (selection.mirrors?.blocks[name]?.entries ?? []) as PiModelLike[]),
			});
		}
	}

	// ── output ─────────────────────────────────────────────────────────────
	// Headless (pi -p "/model-sync …"): pi routes everything an extension writes through
	// console/process.stdout to its own stderr — stdout stays the assistant's. Human text
	// therefore goes to fd 2 (visible in the terminal), and --json to the real fd 1 so
	// `pi -p "/model-sync plan --json" | jq` works. With a UI, the report is a session message.
	const emit = (ctx: ExtensionCommandContext, text: string, json = false): void => {
		if (ctx.hasUI) {
			pi.sendMessage({ customType: "model-updater", content: text, display: true }, { triggerTurn: false });
			ctx.ui.notify(`model-updater: ${text.split("\n")[0]}`, "info");
		} else {
			writeSync(json ? 1 : 2, `${text}\n`);
		}
	};
	const fail = (ctx: ExtensionCommandContext, message: string): void => {
		if (ctx.hasUI) ctx.ui.notify(`model-updater: ${message}`, "error");
		else {
			writeSync(2, `model-updater: ${message}\n`);
			process.exitCode = 1;
		}
	};

	pi.registerCommand("model-sync", {
		description: "Refresh the curated model catalog: /model-sync [plan|apply|explain <id>|import-excludes <path>] [--dry] [--only a,b] [--access free|paid|any] [--probe] [--refresh-alias] [--json] [--write]",
		handler: async (args, ctx) => {
			const { command, argument, flags } = parseSyncArgs(args);
			// --dry: an `apply` runs as the plan; an `import-excludes` never writes.
			if (flags.dry) flags.write = false;
			const effective = withOverrides(liveConfig(), { only: flags.only, access: flags.access });
			const registry = ctx.modelRegistry;
			const livePrevious = (): PiModelLike[] => {
				const live = registry.getAll().filter((m) => m.provider === target.id).map((m) => toPrevious(m as unknown as Record<string, unknown>));
				return live.length > 0 ? live : seed;
			};
			const reportError = (error: unknown): string => (error instanceof Error ? error.message : String(error));

			if (command === "import-excludes") {
				const resultsDir = cfg.resultsDir;
				const proposalPath = argument
					?? (resultsDir ? latestExcludesProposal((dir) => readdirSync(dir), resolve(configDir, resultsDir)) : undefined);
				if (!proposalPath) {
					fail(ctx, "no exclude proposal found — pass its path, or set resultsDir in model-updater.json next to the proposals");
					return;
				}
				try {
					const proposal = parseExcludeProposal(JSON.parse(readFileSync(proposalPath, "utf8")), proposalPath);
					const adopt = JSON.parse(JSON.stringify(effective.adopt)) as Record<string, AdoptConfig>;
					const scope = flags.only && flags.only.length > 0 ? new Set(flags.only) : null;
					const { notes, changed } = mergeExcludes(adopt, proposal, scope);
					emit(ctx, `proposal: ${proposalPath}\n${notes.length > 0 ? notes.join("\n") : "  (nothing to merge)"}`);
					if (changed.length === 0) {
						emit(ctx, "\nmodel-updater.json unchanged — nothing to write");
						return;
					}
					if (!flags.write) {
						emit(ctx, "\n[DRY-RUN] model-updater.json NOT written — apply with: import-excludes <path> --write");
						return;
					}
					const current = JSON.parse(readFileSync(configFile, "utf8")) as { adopt?: Record<string, unknown> };
					const backup = `${configFile}.bak`;
					copyFileSync(configFile, backup);
					writeFileSync(configFile, `${JSON.stringify({ ...current, adopt: { ...current.adopt, ...adopt } }, null, 2)}\n`);
					emit(
						ctx,
						`\n✅ excludes updated in ${changed.length} adopt entr${changed.length === 1 ? "y" : "ies"}: ${changed.join(", ")} (${configFile})`
							+ `\n   backup: ${backup}\n   next: /model-sync plan — new excludes drop on the next refresh`,
					);
				} catch (error) {
					fail(ctx, reportError(error));
				}
				return;
			}

			state.probe = flags.probe;
			state.aliasRefresh = flags.refreshAlias;

			if (command === "explain") {
				if (!argument) {
					fail(ctx, "usage: /model-sync explain <model-id>  (bare like 'qwen3.6-35b' or full 'hab@qwen3.6-35b')");
					return;
				}
				try {
					const selection = await computeSelection({ ...baseDeps(), config: effective }, { previousList: livePrevious(), signal: ctx.signal, apiKey: reusedKey });
					const current = Object.fromEntries(livePrevious().map((m) => [m.id, m]));
					emit(ctx, explainModel(argument, selection.catalogs, effective.adopt, current).join("\n"));
				} catch (error) {
					fail(ctx, reportError(error));
				}
				return;
			}

			if (command === "plan") {
				state.notes = [];
				state.progress = [];
				try {
					const selection = await computeSelection({ ...baseDeps(), config: effective }, { previousList: livePrevious(), signal: ctx.signal, apiKey: reusedKey });
					const body = renderSelection({ report: selection.report, proposedCount: selection.models.length }, livePrevious().length, effective, flags, state.progress, false).join("\n");
					emit(ctx, flags.dry && !flags.json ? `${body}\n\n[DRY-RUN] — nothing written (drop --dry to apply)` : body, flags.json);
				} catch (error) {
					fail(ctx, reportError(error));
				}
				return;
			}

			// apply — the only step that writes (pi persists each refreshed provider)
			state.override = effective;
			try {
				const providerIds = [target.id, ...mirrorIds].filter((id) => registry.getProvider(id) !== undefined);
				const result = await registry.refresh({ providers: providerIds, allowNetwork: true, force: true, signal: ctx.signal });
				for (const [provider, error] of result.errors) fail(ctx, `refresh failed for '${provider}': ${error.message}`);
				const report = state.lastReport;
				if (!report) {
					emit(ctx, "refresh finished without a report — the previous list is kept");
					return;
				}
				const models = registry.getAll().filter((m) => m.provider === target.id).length;
				// diff_report's "keep" already contains the changed ids: current = keep + remove.
				const lines = renderSelection({ report, proposedCount: models }, report.plan.keep.length + report.plan.remove.length, effective, flags, state.progress, true);
				lines.push(`\n✅ merged ${models} models into '${target.id}' — written by pi to models-store.json`);
				lines.push(...state.notes);
				emit(ctx, lines.join("\n"), flags.json);
			} catch (error) {
				fail(ctx, reportError(error));
			} finally {
				state.override = undefined;
			}
		},
	});
}
