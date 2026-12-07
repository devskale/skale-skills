/**
 * model-updater refresh — pure and import-free.
 *
 * The state machine behind pi's `refreshModels` hook. It composes what the
 * other two lib modules provide (sources are loaded through an injected
 * loader, the selection runs through an injected pipeline) and adds the parts
 * of modelupdater's cli.main that happen around the selection: TTL and force,
 * keep pins and curated fields from the previous list, retaining unadopted
 * prefixes, dropping decision models from the chat list, sorted output, the
 * NaN/Infinity guard, and the plan report for `/model-sync`.
 *
 * No I/O, no clock, no network — `deps` carries all of it, so every branch is
 * unit-tested with a fake context (tests/model-updater/unit-refresh.test.mts).
 */

export interface StoredEntry {
	models?: readonly unknown[];
	checkedAt?: number;
	lastModified?: number;
	etag?: string;
}

/** The structural subset of pi's RefreshModelsContext the hook reads. */
export interface RefreshContext {
	stored?: StoredEntry | null;
	publish(publication: { persist?: unknown; update?: () => void }): Promise<boolean>;
	allowNetwork: boolean;
	force?: boolean;
	signal: AbortSignal;
	credential?: { type?: string; key?: string } | undefined;
}

export interface PiModelLike {
	id: string;
	[key: string]: unknown;
}

export type Entry = Record<string, unknown>;

export interface TraceRecord {
	model: string;
	adopt_entry: string;
	filter: string;
	detail: string;
}

export interface AdoptRule {
	source: string;
	catalogProvider: string;
	keyPrefix: string;
	access: string;
	exclude?: unknown[];
	requireListed?: string[];
	mirrorOf?: string;
	refreshAlias?: boolean;
	probe?: boolean;
	probeSource?: string;
}

export interface MirrorRule {
	fromPrefix?: string;
	decision?: "only";
	key?: "models" | "classifiers";
}

/** Structural view of the parsed config (model-updater-core.ts owns the real type). */
export interface RefreshConfig {
	targetProvider: { id: string };
	refreshMinutes: number;
	prune?: boolean;
	adopt: Record<string, AdoptRule>;
	mirrorBlocks?: Record<string, MirrorRule>;
}

export interface DiffReport {
	add: string[];
	remove: string[];
	change: string[];
	keep: string[];
}

export interface Pipeline {
	buildAdopted(
		sourceCatalogs: Record<string, Entry[]>,
		adopt: Record<string, AdoptRule>,
		current: Record<string, PiModelLike>,
		listedIds: Record<string, Set<string>> | null,
		trace?: TraceRecord[],
	): Record<string, PiModelLike>;
	preserveCurated(next: Record<string, PiModelLike>, current: Record<string, PiModelLike>): void;
	diffReport(current: Record<string, PiModelLike>, proposed: Record<string, PiModelLike>): DiffReport;
	staleWarnings(proposed: Record<string, PiModelLike>, sourceCatalogs: Record<string, Entry[]>): string[];
	inertExcludes(adopt: Record<string, AdoptRule>, sourceCatalogs: Record<string, Entry[]>): string[];
	renderDropGroups(trace: TraceRecord[] | undefined, maxIds?: number): string[];
	buildMirrorBlocks(
		mirrorCfg: Record<string, MirrorRule>,
		proposed: Record<string, PiModelLike>,
		previousBlocks: Record<string, Record<string, unknown> | undefined> | undefined,
	): { blocks: Record<string, { key: string; entries: PiModelLike[] }>; lines: string[] };
}

export interface ProbeOutcome {
	dead: Set<string>;
	flaky: string[];
	ok: string[];
}

/** What `/model-sync plan` prints — the same facts modelupdater's dry-run lists. */
export interface RefreshReport {
	providerId: string;
	mirrors?: { lines: string[] };
	loaded: string[];
	malformed: number;
	plan: DiffReport;
	trace: TraceRecord[];
	drops: string[];
	stale: string[];
	inert: string[];
	probed?: ProbeOutcome;
	durationMs: number;
}

export interface RefreshDeps {
	config: RefreshConfig;
	pipeline: Pipeline;
	now: () => number;
	/** One catalog per source name — the wiring binds sources.loadSource to a fetcher and key. */
	loadCatalog: (source: string, context: RefreshContext) => Promise<{ entries: Entry[]; malformed: number }>;
	/** Liveness probe for adopt entries with `probe: true` (plan step S5). */
	probe?: (proposed: Record<string, PiModelLike>, adopt: Record<string, AdoptRule>, context: RefreshContext) => Promise<ProbeOutcome>;
	/** Fleet-alias SWR trigger for entries with `refreshAlias` (plan step S6). */
	refreshAlias?: (rule: AdoptRule, context: RefreshContext) => Promise<string | undefined>;
	/** Receives the plan facts on every network refresh (commands render them; pi's own refresh ignores them). */
	onReport?: (report: RefreshReport) => void;
	/** Previous entries per mirror provider ({name: {[key]: entries}}) — captured by the wiring from each provider's store. */
	previousBlocks?: () => Record<string, Record<string, unknown>>;
	/** Register the mirror blocks as providers after a published refresh (plan step S7). */
	publishMirrors?: (blocks: Record<string, { key: string; entries: PiModelLike[] }>) => void;
	/** Shared selection across providers of one config (the wiring dedupes concurrent refreshes). */
	compute?: (deps: RefreshDeps, context: RefreshContext) => Promise<Selection>;
}

function isRecord(value: unknown): value is Record<string, unknown> {
	return typeof value === "object" && value !== null && !Array.isArray(value);
}

function bareId(id: string): string {
	return id.slice(id.indexOf("@") + 1);
}

/** A model without a usable id, or with a non-finite number anywhere, must never reach the store. */
export function validateModels(models: PiModelLike[]): void {
	const walk = (value: unknown, path: string, id: string): void => {
		if (typeof value === "number" && !Number.isFinite(value)) {
			throw new Error(`model-updater: refusing to publish '${id}': non-finite number at ${path}`);
		}
		if (Array.isArray(value)) {
			for (const [index, item] of value.entries()) walk(item, `${path}[${index}]`, id);
		} else if (isRecord(value)) {
			for (const [key, item] of Object.entries(value)) walk(item, `${path}.${key}`, id);
		}
	};
	for (const m of models) {
		if (typeof m?.id !== "string" || !m.id.trim()) throw new Error("model-updater: refusing to publish a model without an id");
		walk(m, "model", m.id);
	}
}

export type MirrorBlocks = { blocks: Record<string, { key: string; entries: PiModelLike[] }>; lines: string[] };

export interface Selection {
	models: PiModelLike[];
	report: RefreshReport;
	mirrors?: MirrorBlocks;
	/** The loaded, normalized catalogs per source name — what explainModel needs. */
	catalogs: Record<string, Entry[]>;
}

function wantedSources(adopt: Record<string, AdoptRule>): string[] {
	const names = new Set<string>();
	for (const cfg of Object.values(adopt)) {
		if (cfg.mirrorOf !== undefined) continue;
		names.add(cfg.source);
		for (const src of cfg.requireListed ?? []) names.add(src);
	}
	return [...names].sort();
}

/**
 * Steps 4–6 for a network refresh: load every referenced catalog, select,
 * carry curated fields, probe, derive the mirror blocks, retain unadopted
 * prefixes, drop decision models from the chat list, validate, sort — and
 * assemble the plan facts. Nothing is published here.
 */
async function computeSelectionWith(deps: RefreshDeps, context: RefreshContext): Promise<Selection> {
	const { config, pipeline } = deps;
	const adopt = config.adopt;
	const started = deps.now();
	const previousList = (context.stored?.models ?? []) as PiModelLike[];
	const previous: Record<string, PiModelLike> = {};
	for (const m of previousList) if (isRecord(m) && typeof m.id === "string") previous[m.id] = m as PiModelLike;

	// Load the referenced catalogs.
	const sourceCatalogs: Record<string, Entry[]> = {};
	const listedIds: Record<string, Set<string>> = {};
	const loaded: string[] = [];
	let malformed = 0;
	for (const name of wantedSources(adopt)) {
		if (deps.refreshAlias) {
			for (const cfg of Object.values(adopt)) {
				if (cfg.mirrorOf === undefined && cfg.refreshAlias && cfg.source === name) await deps.refreshAlias(cfg, context);
			}
		}
		const result = await deps.loadCatalog(name, context);
		sourceCatalogs[name] = result.entries;
		malformed += result.malformed;
		loaded.push(name);
		listedIds[name] = new Set(result.entries.filter((e) => isRecord(e)).map((e) => bareId(String(e.id))));
	}

	// Select, then everything cli.main does around the selection.
	const trace: TraceRecord[] = [];
	const proposed = pipeline.buildAdopted(sourceCatalogs, adopt, previous, listedIds, trace);
	pipeline.preserveCurated(proposed, previous);

	let probed: ProbeOutcome | undefined;
	if (deps.probe && Object.values(adopt).some((cfg) => cfg.probe)) {
		probed = await deps.probe(proposed, adopt, context);
		for (const id of probed.dead) delete proposed[id];
	}

	if (!config.prune) {
		const prefixes = [...new Set(Object.values(adopt).map((cfg) => cfg.keyPrefix))];
		for (const [fid, m] of Object.entries(previous)) {
			if (!prefixes.some((prefix) => fid.startsWith(prefix))) proposed[fid] = m;
		}
	}

	// Mirrors are derived from the full selection (decision models included).
	const mirrorCfg = config.mirrorBlocks;
	const mirrors = mirrorCfg && Object.keys(mirrorCfg).length > 0
		? pipeline.buildMirrorBlocks(mirrorCfg, proposed, deps.previousBlocks?.() ?? {})
		: undefined;

	// Decision models are classifiers, not chat models — the mirrors carry them; the chat list stays chat-only.
	for (const [fid, m] of Object.entries(proposed)) {
		if (m.type === "decision" || m.type === "classification") delete proposed[fid];
	}

	const models = Object.keys(proposed).sort().map((id) => proposed[id]);
	validateModels(models);

	const report: RefreshReport = {
		providerId: config.targetProvider.id,
		mirrors: mirrors ? { lines: mirrors.lines } : undefined,
		loaded,
		malformed,
		plan: pipeline.diffReport(previous, proposed),
		trace,
		drops: pipeline.renderDropGroups(trace),
		stale: pipeline.staleWarnings(proposed, sourceCatalogs),
		inert: pipeline.inertExcludes(adopt, sourceCatalogs),
		probed,
		durationMs: deps.now() - started,
	};
	return { models, report, catalogs: sourceCatalogs, ...(mirrors ? { mirrors } : {}) };
}

/**
 * The dry run behind `/model-sync plan`: everything a refresh computes — the
 * list it would publish, the plan facts, the mirror blocks — with nothing
 * written. `previousList` is the provider's stored list.
 */
export async function computeSelection(
	deps: RefreshDeps,
	options: { previousList?: PiModelLike[]; signal?: AbortSignal; apiKey?: string } = {},
): Promise<Selection> {
	return computeSelectionWith(deps, {
		stored: { models: options.previousList ?? [], checkedAt: undefined },
		allowNetwork: true,
		signal: options.signal ?? new AbortController().signal,
		publish: async () => false,
		...(options.apiKey ? { credential: { type: "api_key", key: options.apiKey } } : {}),
	});
}

/**
 * Build the `refreshModels(context)` hook for one provider.
 *
 * 1. previous list = context.stored.models (the "current block" of the Python engine)
 * 2. offline / aborted → previous, never throws
 * 3. not forced and checked less than refreshMinutes ago → previous
 * 4. compute the selection (catalogs, selection, curated, probe, mirrors, chat-only, sorted)
 * 5. publish — a failed load throws and leaves the store untouched;
 *    publish() === false means a newer refresh won and nothing is applied
 */
export function createRefreshModels(
	deps: RefreshDeps,
	pick: (selection: Selection) => PiModelLike[] = (selection) => selection.models,
): (context: RefreshContext) => Promise<PiModelLike[]> {
	const { config } = deps;
	const ttlMs = config.refreshMinutes * 60_000;

	return async (context) => {
		const previousList = (context.stored?.models ?? []) as PiModelLike[];

		// Offline initialization (pi calls this right after registerProvider and at every start).
		if (!context.allowNetwork || context.signal.aborted) return previousList;

		// Fresh enough — pi's own wrappers apply the same interval unless forced.
		const checkedAt = context.stored?.checkedAt;
		if (!context.force && typeof checkedAt === "number" && deps.now() - checkedAt < ttlMs) return previousList;

		const selection = await (deps.compute ?? computeSelectionWith)(deps, context);
		const { report, mirrors } = selection;
		const models = pick(selection);

		const published = await context.publish({ persist: { models, checkedAt: deps.now() } });
		if (!published) return previousList;
		if (mirrors) deps.publishMirrors?.(mirrors.blocks);
		deps.onReport?.(report);
		return models;
	};
}
