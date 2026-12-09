/**
 * model-updater core — pure and import-free.
 *
 * The policy half of the pi-native model catalog. Same vocabulary as
 * pis/modelupdater's config.json (sources, adopt rules, mirrorBlocks), the
 * adoption filter chain with its trace, the catalog→pi mapping and the plan
 * rendering. No imports, no I/O, no clock: the wiring (model-updater.ts) and
 * the tests compose it with the other lib modules by dependency injection, so
 * every function runs under node's type stripping (tests/model-updater/test.sh).
 *
 * Parity contract: for the same catalogs and the same config, the selection
 * returns what the Python engine's build_adopted() returns — ids and model
 * objects. The gold files in tests/model-updater/gold/ come from Python.
 *
 * Config lives in <agent-dir>/model-updater.json and is opt-in: without it the
 * extension registers nothing. See extensions/model-updater.md.
 */

// ── Config: types (modelupdater vocabulary) ────────────────────────────────

export type SourceType = "proxy" | "kilo" | "models-dev" | "pollinations" | "openai-list";
export type Access = "free" | "paid" | "any" | "granted";
export type Decision = "any" | "only" | "exclude";
/** A pattern string (regex, falling back to substring) or an evidence object. */
export type ExcludeItem = string | { id: string; reason?: string; date?: string; source?: string };

export interface SourceConfig {
	type: SourceType;
	url: string;
	description?: string;
	apiKeyEnv?: string;
	existingApiKeyFrom?: string;
	piAuth?: string;
	/** models-dev: which provider's models to read. */
	provider?: string;
	/** openai-list: id prefix for the metadata-free entries. */
	idPrefix?: string;
}

export interface AdoptConfig {
	/** Config key of the source this entry reads (default "unii", as in modelupdater). */
	source: string;
	/** Upstream provider inside that source's catalog (the part before "@"). */
	catalogProvider: string;
	/** Prefix of the resulting pi model id, e.g. "kilo@". */
	keyPrefix: string;
	access: Access;
	description?: string;
	decision?: Decision;
	onlyTypes?: string[];
	match?: string;
	minContext?: number;
	maxCost?: number;
	requireToolCall?: boolean;
	exclude?: ExcludeItem[];
	/** Bare ids absent from the catalog, carried over from the previous list. */
	keep?: string[];
	/** Bare id → input modalities, for catalogs that omit them. */
	inputModalities?: Record<string, string[]>;
	/** Keep only ids present in these sources' live lists. */
	requireListed?: string[];
	refreshAlias?: boolean;
	/** Copies an earlier entry's result under this entry's prefix. */
	mirrorOf?: string;
	probe?: boolean;
	probeSource?: string;
	probeTimeout?: number;
	probeDelay?: number;
	probeSample?: number;
}

export interface MirrorConfig {
	fromPrefix?: string;
	decision?: "only";
	key?: "models" | "classifiers";
	/** Registration (pi-native path): the mirror is its own provider. */
	name?: string;
	/** Where the mirror's requests go. Required for a models mirror; a classifiers mirror defaults to the target's. */
	baseUrl?: string;
	authHeader?: boolean;
	/** Credential of the mirror provider — same resolution as a source (env → existingApiKeyFrom → piAuth); default: the target's. */
	apiKeyEnv?: string;
	existingApiKeyFrom?: string;
	piAuth?: string;
}

/** The pi provider the selected models are registered under. */
export interface TargetProviderConfig {
	id: string;
	name?: string;
	baseUrl: string;
	api?: string;
	authHeader?: boolean;
	apiKeyEnv?: string;
	existingApiKeyFrom?: string;
	piAuth?: string;
	/**
	 * Migration aid: while the provider's store is empty, the models.json block of
	 * this provider id serves as "previous" — keep pins and curated fields of the
	 * static block carry over, so the first plan equals the Python engine's.
	 */
	seedFrom?: string;
}

export interface UpdaterConfig {
	targetProvider: TargetProviderConfig;
	defaultAccess: Access;
	refreshMinutes: number;
	catalogFile?: string;
	/** Drop previous models no adopt entry covers (modelupdater's --prune); default: keep them. */
	prune?: boolean;
	/** Where curation writes exclude proposals; `import-excludes` without a path takes the newest there. */
	resultsDir?: string;
	sources: Record<string, SourceConfig>;
	adopt: Record<string, AdoptConfig>;
	mirrorBlocks: Record<string, MirrorConfig>;
}

export const CONFIG_FILENAME = "model-updater.json";
export const DEFAULT_REFRESH_MINUTES = 240;

export type ConfigResult =
	| { status: "missing" }
	| { status: "invalid"; error: string }
	| { status: "ok"; config: UpdaterConfig };

// ── Config: parsing (strict — a typo in a policy key must not disable a filter) ──

const SOURCE_TYPES: readonly SourceType[] = ["proxy", "kilo", "models-dev", "pollinations", "openai-list"];
const ACCESSES: readonly Access[] = ["free", "paid", "any", "granted"];
const DECISIONS: readonly Decision[] = ["any", "only", "exclude"];
const TOP_KEYS = ["targetProvider", "defaultAccess", "refreshMinutes", "catalogFile", "prune", "resultsDir", "sources", "adopt", "mirrorBlocks"] as const;
const SOURCE_KEYS = ["type", "url", "description", "apiKeyEnv", "existingApiKeyFrom", "piAuth", "provider", "idPrefix"] as const;
const ADOPT_KEYS = [
	"source", "catalogProvider", "keyPrefix", "access", "description", "decision", "onlyTypes", "match",
	"minContext", "maxCost", "requireToolCall", "exclude", "keep", "inputModalities", "requireListed",
	"refreshAlias", "mirrorOf", "probe", "probeSource", "probeTimeout", "probeDelay", "probeSample",
] as const;
const MIRROR_KEYS = ["fromPrefix", "decision", "key", "name", "baseUrl", "authHeader", "apiKeyEnv", "existingApiKeyFrom", "piAuth"] as const;
const TARGET_KEYS = ["id", "name", "baseUrl", "api", "authHeader", "apiKeyEnv", "existingApiKeyFrom", "piAuth", "seedFrom"] as const;

type Errs = string[];

function isRecord(value: unknown): value is Record<string, unknown> {
	return typeof value === "object" && value !== null && !Array.isArray(value);
}

function rejectUnknown(obj: Record<string, unknown>, allowed: readonly string[], where: string, errs: Errs): void {
	for (const key of Object.keys(obj)) {
		if (!(allowed as readonly string[]).includes(key)) errs.push(`${where}.${key}: unknown field`);
	}
}

function requireString(obj: Record<string, unknown>, key: string, where: string, errs: Errs): string {
	const value = obj[key];
	if (typeof value !== "string" || !value.trim()) {
		errs.push(`${where}.${key}: expected a non-empty string, got ${JSON.stringify(value)}`);
		return "";
	}
	return value;
}

function optionalString(obj: Record<string, unknown>, key: string, where: string, errs: Errs): string | undefined {
	const value = obj[key];
	if (value === undefined) return undefined;
	if (typeof value !== "string" || !value.trim()) {
		errs.push(`${where}.${key}: expected a non-empty string, got ${JSON.stringify(value)}`);
		return undefined;
	}
	return value;
}

function optionalNumber(obj: Record<string, unknown>, key: string, where: string, errs: Errs, min: number): number | undefined {
	const value = obj[key];
	if (value === undefined) return undefined;
	if (typeof value !== "number" || !Number.isFinite(value) || value < min) {
		errs.push(`${where}.${key}: expected a number ≥ ${min}, got ${JSON.stringify(value)}`);
		return undefined;
	}
	return value;
}

function optionalBoolean(obj: Record<string, unknown>, key: string, where: string, errs: Errs): boolean | undefined {
	const value = obj[key];
	if (value === undefined) return undefined;
	if (typeof value !== "boolean") {
		errs.push(`${where}.${key}: expected a boolean, got ${JSON.stringify(value)}`);
		return undefined;
	}
	return value;
}

function optionalStringArray(obj: Record<string, unknown>, key: string, where: string, errs: Errs): string[] | undefined {
	const value = obj[key];
	if (value === undefined) return undefined;
	if (!Array.isArray(value) || value.some((item) => typeof item !== "string" || !item.trim())) {
		errs.push(`${where}.${key}: expected an array of non-empty strings`);
		return undefined;
	}
	return value as string[];
}

function optionalEnum<T extends string>(obj: Record<string, unknown>, key: string, where: string, errs: Errs, allowed: readonly T[]): T | undefined {
	const value = obj[key];
	if (value === undefined) return undefined;
	if (typeof value !== "string" || !(allowed as readonly string[]).includes(value)) {
		errs.push(`${where}.${key}: expected one of ${allowed.join("|")}, got ${JSON.stringify(value)}`);
		return undefined;
	}
	return value as T;
}

function parseSource(name: string, raw: unknown, errs: Errs): SourceConfig | undefined {
	const where = `sources.${name}`;
	if (!isRecord(raw)) {
		errs.push(`${where}: expected an object`);
		return undefined;
	}
	rejectUnknown(raw, SOURCE_KEYS, where, errs);
	const url = requireString(raw, "url", where, errs);
	const type = optionalEnum(raw, "type", where, errs, SOURCE_TYPES);
	if (!url || !type) return undefined;
	return {
		type,
		url,
		description: optionalString(raw, "description", where, errs),
		apiKeyEnv: optionalString(raw, "apiKeyEnv", where, errs),
		existingApiKeyFrom: optionalString(raw, "existingApiKeyFrom", where, errs),
		piAuth: optionalString(raw, "piAuth", where, errs),
		provider: optionalString(raw, "provider", where, errs),
		idPrefix: optionalString(raw, "idPrefix", where, errs),
	};
}

function parseExclude(items: unknown, where: string, errs: Errs): ExcludeItem[] | undefined {
	if (items === undefined) return undefined;
	if (!Array.isArray(items)) {
		errs.push(`${where}.exclude: expected an array`);
		return undefined;
	}
	const out: ExcludeItem[] = [];
	items.forEach((item, index) => {
		if (typeof item === "string" && item.trim()) {
			out.push(item);
			return;
		}
		if (isRecord(item) && typeof item.id === "string" && item.id.trim()) {
			const extra = Object.keys(item).filter((k) => !["id", "reason", "date", "source"].includes(k));
			if (extra.length) errs.push(`${where}.exclude[${index}]: unknown field ${extra.join(", ")}`);
			out.push({
				id: item.id,
				reason: optionalString(item, "reason", `${where}.exclude[${index}]`, errs),
				date: optionalString(item, "date", `${where}.exclude[${index}]`, errs),
				source: optionalString(item, "source", `${where}.exclude[${index}]`, errs),
			});
			return;
		}
		errs.push(`${where}.exclude[${index}]: expected a pattern string or {id, reason, date, source}`);
	});
	return out;
}

function parseAdopt(
	name: string,
	raw: unknown,
	defaultAccess: Access,
	sourceNames: readonly string[],
	earlier: readonly string[],
	errs: Errs,
): AdoptConfig | undefined {
	const where = `adopt.${name}`;
	if (!isRecord(raw)) {
		errs.push(`${where}: expected an object`);
		return undefined;
	}
	rejectUnknown(raw, ADOPT_KEYS, where, errs);
	const catalogProvider = requireString(raw, "catalogProvider", where, errs);
	const keyPrefix = requireString(raw, "keyPrefix", where, errs);
	const source = optionalString(raw, "source", where, errs) ?? "unii";
	if (sourceNames.length && !sourceNames.includes(source)) errs.push(`${where}.source: unknown source '${source}'`);
	const decision = optionalEnum(raw, "decision", where, errs, DECISIONS);
	const mirrorOf = optionalString(raw, "mirrorOf", where, errs);
	if (mirrorOf !== undefined && !earlier.includes(mirrorOf)) {
		errs.push(`${where}.mirrorOf: '${mirrorOf}' must be an adopt entry defined before '${name}'`);
	}
	const requireListed = optionalStringArray(raw, "requireListed", where, errs);
	if (requireListed) {
		for (const src of requireListed) if (!sourceNames.includes(src)) errs.push(`${where}.requireListed: unknown source '${src}'`);
	}
	const probeSource = optionalString(raw, "probeSource", where, errs);
	if (probeSource !== undefined && !sourceNames.includes(probeSource)) errs.push(`${where}.probeSource: unknown source '${probeSource}'`);
	const onlyTypes = optionalStringArray(raw, "onlyTypes", where, errs);
	const keep = optionalStringArray(raw, "keep", where, errs);
	const match = optionalString(raw, "match", where, errs);
	const inputModalitiesRaw = raw.inputModalities;
	let inputModalities: Record<string, string[]> | undefined;
	if (inputModalitiesRaw !== undefined) {
		if (!isRecord(inputModalitiesRaw)) {
			errs.push(`${where}.inputModalities: expected an object of bare id → [modalities]`);
		} else {
			inputModalities = {};
			for (const [bare, mods] of Object.entries(inputModalitiesRaw)) {
				const list = optionalStringArray({ mods }, "mods", `${where}.inputModalities.${bare}`, errs);
				if (list) inputModalities[bare] = list;
			}
		}
	}
	if (!catalogProvider || !keyPrefix) return undefined;
	return {
		source,
		catalogProvider,
		keyPrefix,
		access: optionalEnum(raw, "access", where, errs, ACCESSES) ?? defaultAccess,
		description: optionalString(raw, "description", where, errs),
		decision,
		onlyTypes,
		match,
		minContext: optionalNumber(raw, "minContext", where, errs, 0),
		maxCost: optionalNumber(raw, "maxCost", where, errs, 0),
		requireToolCall: optionalBoolean(raw, "requireToolCall", where, errs),
		exclude: parseExclude(raw.exclude, where, errs),
		keep,
		inputModalities,
		requireListed,
		refreshAlias: optionalBoolean(raw, "refreshAlias", where, errs),
		mirrorOf,
		probe: optionalBoolean(raw, "probe", where, errs),
		probeSource,
		probeTimeout: optionalNumber(raw, "probeTimeout", where, errs, 0),
		probeDelay: optionalNumber(raw, "probeDelay", where, errs, 0),
		probeSample: optionalNumber(raw, "probeSample", where, errs, 0),
	};
}

function parseTarget(raw: unknown, errs: Errs): TargetProviderConfig | undefined {
	const where = "targetProvider";
	if (!isRecord(raw)) {
		errs.push(`${where}: expected an object with id and baseUrl`);
		return undefined;
	}
	rejectUnknown(raw, TARGET_KEYS, where, errs);
	const id = requireString(raw, "id", where, errs);
	const baseUrl = requireString(raw, "baseUrl", where, errs);
	if (!id || !baseUrl) return undefined;
	return {
		id,
		baseUrl,
		name: optionalString(raw, "name", where, errs),
		api: optionalString(raw, "api", where, errs),
		authHeader: optionalBoolean(raw, "authHeader", where, errs),
		apiKeyEnv: optionalString(raw, "apiKeyEnv", where, errs),
		existingApiKeyFrom: optionalString(raw, "existingApiKeyFrom", where, errs),
		piAuth: optionalString(raw, "piAuth", where, errs),
		seedFrom: optionalString(raw, "seedFrom", where, errs),
	};
}

/**
 * Validate a parsed model-updater.json. Every problem is reported with its
 * config path; the first run with a typo shows all of them at once.
 */
export function parseConfig(raw: unknown): { config: UpdaterConfig } | { error: string } {
	if (!isRecord(raw)) return { error: "expected a JSON object" };
	const errs: Errs = [];
	rejectUnknown(raw, TOP_KEYS, "config", errs);
	const defaultAccess = optionalEnum(raw, "defaultAccess", "config", errs, ACCESSES) ?? "free";
	const refreshMinutes = optionalNumber(raw, "refreshMinutes", "config", errs, 1) ?? DEFAULT_REFRESH_MINUTES;
	const targetProvider = parseTarget(raw.targetProvider, errs);

	const sourcesRaw = raw.sources ?? {};
	if (!isRecord(sourcesRaw)) {
		errs.push("sources: expected an object");
	}
	const sources: Record<string, SourceConfig> = {};
	if (isRecord(sourcesRaw)) {
		for (const [name, value] of Object.entries(sourcesRaw)) {
			const parsed = parseSource(name, value, errs);
			if (parsed) sources[name] = parsed;
		}
	}
	const sourceNames = Object.keys(sources);

	const adoptRaw = raw.adopt;
	if (!isRecord(adoptRaw) || Object.keys(adoptRaw).length === 0) errs.push("adopt: expected a non-empty object");
	const adopt: Record<string, AdoptConfig> = {};
	if (isRecord(adoptRaw)) {
		for (const [name, value] of Object.entries(adoptRaw)) {
			const parsed = parseAdopt(name, value, defaultAccess, sourceNames, Object.keys(adopt), errs);
			if (parsed) adopt[name] = parsed;
		}
	}

	const mirrorsRaw = raw.mirrorBlocks ?? {};
	if (!isRecord(mirrorsRaw)) errs.push("mirrorBlocks: expected an object");
	const mirrorBlocks: Record<string, MirrorConfig> = {};
	if (isRecord(mirrorsRaw)) {
		for (const [name, value] of Object.entries(mirrorsRaw)) {
			const where = `mirrorBlocks.${name}`;
			if (!isRecord(value)) {
				errs.push(`${where}: expected an object`);
				continue;
			}
			rejectUnknown(value, MIRROR_KEYS, where, errs);
			const fromPrefix = optionalString(value, "fromPrefix", where, errs);
			const decision = optionalEnum(value, "decision", where, errs, ["only"] as const);
			if (!fromPrefix && decision !== "only") {
				errs.push(`${where}: needs 'fromPrefix' or 'decision: "only"' — a bare name would mirror everything`);
			}
			mirrorBlocks[name] = {
				fromPrefix,
				decision,
				key: optionalEnum(value, "key", where, errs, ["models", "classifiers"] as const) ?? "models",
				name: optionalString(value, "name", where, errs),
				baseUrl: optionalString(value, "baseUrl", where, errs),
				authHeader: optionalBoolean(value, "authHeader", where, errs),
				apiKeyEnv: optionalString(value, "apiKeyEnv", where, errs),
				existingApiKeyFrom: optionalString(value, "existingApiKeyFrom", where, errs),
				piAuth: optionalString(value, "piAuth", where, errs),
			};
		}
	}

	if (errs.length > 0) return { error: errs.join("\n  - ") };
	if (!targetProvider || !isRecord(adoptRaw)) {
		return { error: "config: incomplete (targetProvider or adopt missing)" };
	}
	return {
		config: {
			targetProvider,
			defaultAccess,
			refreshMinutes,
			catalogFile: optionalString(raw, "catalogFile", "config", errs),
			prune: optionalBoolean(raw, "prune", "config", errs),
			resultsDir: optionalString(raw, "resultsDir", "config", errs),
			sources,
			adopt,
			mirrorBlocks,
		},
	};
}

/** <agent-dir>/model-updater.json — the extension's opt-in config. */
export function configPath(agentDir: string): string {
	return `${agentDir.replace(/\/+$/, "")}/${CONFIG_FILENAME}`;
}

/**
 * Read and validate the config. A missing file is "missing" (opt-in: register
 * nothing); anything else — unreadable, invalid JSON, invalid content — is
 * "invalid" with the reason, so the wiring can report it loudly and stop.
 * `read` is injected (the wiring passes fs.readFileSync; tests a fake).
 */
export function loadConfig(path: string, read: (path: string) => string): ConfigResult {
	let text: string;
	try {
		text = read(path);
	} catch (error) {
		if ((error as { code?: unknown })?.code === "ENOENT") return { status: "missing" };
		return { status: "invalid", error: `cannot read ${path}: ${error instanceof Error ? error.message : String(error)}` };
	}
	let raw: unknown;
	try {
		raw = JSON.parse(text);
	} catch (error) {
		return { status: "invalid", error: `${path}: invalid JSON — ${error instanceof Error ? error.message : String(error)}` };
	}
	const parsed = parseConfig(raw);
	if ("error" in parsed) return { status: "invalid", error: `${path}:\n  - ${parsed.error}` };
	return { status: "ok", config: parsed.config };
}

// ── Python semantics (same definitions as model-updater-sources.ts — the libs stay
// import-free, and both copies are pinned by the unit tests; keep them in sync) ──

/** Python truthiness: None/False/0/""/empty dict/empty list are false. */
export function pyTruthy(value: unknown): boolean {
	if (value === null || value === undefined || value === false) return false;
	if (value === true) return true;
	if (typeof value === "number") return value !== 0;
	if (typeof value === "string") return value !== "";
	if (Array.isArray(value)) return value.length > 0;
	if (typeof value === "object") return Object.keys(value as object).length > 0;
	return Boolean(value);
}

/** Python `a or b or …`: the first truthy value, else the last one. */
export function pyOr<T>(...values: unknown[]): T {
	for (const value of values.slice(0, -1)) if (pyTruthy(value)) return value as T;
	return values[values.length - 1] as T;
}

/** Python `dict.get(key, default)`: a present null stays null. */
export function dictGet<T>(obj: Record<string, unknown>, key: string, fallback: T): unknown {
	return Object.hasOwn(obj, key) ? obj[key] : fallback;
}

/** A config error the Python engine raises as SystemExit — re-raised unwrapped. */
export class FatalConfigError extends Error {}

// ── Python repr — the trace, plan and explain lines carry Python-formatted values ──

/** Python str repr: single quotes unless the text has one and no double quote; backslashes doubled. */
export function pyStrRepr(text: string): string {
	const escaped = text.replace(/\\/g, "\\\\").replace(/\n/g, "\\n").replace(/\r/g, "\\r").replace(/\t/g, "\\t");
	if (!escaped.includes("'")) return `'${escaped}'`;
	if (!escaped.includes('"')) return `"${escaped}"`;
	return `'${escaped.replace(/'/g, "\\'")}'`;
}

function toExponent(value: number): string {
	const [mantissa, exp] = value.toExponential().split("e");
	const exponent = Number(exp);
	return `${mantissa}e${exponent < 0 ? "-" : "+"}${String(Math.abs(exponent)).padStart(2, "0")}`;
}

/** Python float repr: 0 is the int literal, integral floats keep ".0", exponent form below 1e-4 and from 1e16. */
export function pyFloatRepr(value: number): string {
	if (Number.isNaN(value)) return "nan";
	if (!Number.isFinite(value)) return value > 0 ? "inf" : "-inf";
	if (value === 0) return "0";
	const magnitude = Math.abs(value);
	if (magnitude >= 1e16 || magnitude < 1e-4) return toExponent(value);
	return Number.isInteger(value) ? `${value}.0` : String(value);
}

/**
 * repr of a JSON number as Python sees it after json.loads: ints plain, floats
 * with ".0". JS cannot tell 2 from 2.0 — integral values are read as ints.
 */
export function pyNumRepr(value: number): string {
	if (Number.isInteger(value) && Math.abs(value) < 1e16) return String(value);
	return pyFloatRepr(value);
}

/** repr of a normalized cost dict: its positives are Python floats, its zeros the int 0. */
function pyCostDictRepr(cost: Record<string, unknown>): string {
	const value = (v: unknown): string => (v === 0 ? "0" : pyFloatRepr(Number(v)));
	return `{${Object.entries(cost).map(([k, v]) => `${pyStrRepr(k)}: ${value(v)}`).join(", ")}}`;
}

/** repr() of a JSON-shaped value, as the Python engine prints it in its detail strings. */
export function pyRepr(value: unknown): string {
	if (value === null || value === undefined) return "None";
	if (typeof value === "boolean") return value ? "True" : "False";
	if (typeof value === "number") return pyNumRepr(value);
	if (typeof value === "string") return pyStrRepr(value);
	if (Array.isArray(value)) return `[${value.map(pyRepr).join(", ")}]`;
	if (isRecord(value)) return `{${Object.entries(value).map(([k, v]) => `${pyStrRepr(k)}: ${pyRepr(v)}`).join(", ")}}`;
	return String(value);
}

// ── Pipeline: filter chain, adoption trace, catalog→pi mapping (port of pipeline.py) ──

/** A pi model as the Python engine writes it (free-form: curated fields ride along). */
export interface PiModel {
	id: string;
	[key: string]: unknown;
}

export interface TraceRecord {
	model: string;
	adopt_entry: string;
	filter: string;
	detail: string;
}

export interface DiffReport {
	add: string[];
	remove: string[];
	change: string[];
	keep: string[];
}

type Entry = Record<string, unknown>;
type Cost = { input?: unknown; output?: unknown; cache_read?: unknown; cache_write?: unknown; cacheRead?: unknown; cacheWrite?: unknown };

const REASONING_RE = /(?:^|[-/_])(?:r1|o1|o3|thinking|reason|kimi-k|kimi-k2|kimi-k3|qwen3|glm-5|glm-4\.5-flash|glm-4\.7-flash|nemotron|deepseek-r|step-3\.7|reasoning)(?:$|[-/_0-9.])/i;
const DECISION_RE = /(?:^|[-/_@.:])(?:jev|clef|luna|moderation|guardrail|safeguard|content[-_]?safety|reranker|triage|classif)(?:$|[-/_@.:0-9])/i;

export const CURATED_FIELDS = ["name", "compat", "thinkingLevelMap", "description"] as const;
export const STALE_WARN_DAYS = 7;
const PI_MODALITIES = ["text", "image"];

export function isFree(m: Entry): boolean {
	const access = dictGet(m, "access", "") as string;
	const cost = pyOr<Entry>(m.cost, {});
	return access === "free" || (!pyTruthy(access) && !pyTruthy(cost));
}

export function isPaid(m: Entry): boolean {
	const access = dictGet(m, "access", "") as string;
	const cost = pyOr<Entry>(m.cost, {});
	return access === "paid" || (pyTruthy(access) && access !== "free") || (!pyTruthy(access) && pyTruthy(cost));
}

export function matchesAccess(m: Entry, access: string): boolean {
	if (access === "free") return isFree(m);
	if (access === "paid") return isPaid(m);
	return true;
}

export function isDecisionModel(m: Entry): boolean {
	if (m.type === "decision" || m.type === "classification") return true;
	const caps = m.capabilities;
	if (isRecord(caps) && ["classification", "moderation", "decision_api"].some((k) => pyTruthy(caps[k]))) return true;
	let mid = dictGet(m, "id", "") as string;
	const at = mid.indexOf("@");
	if (at >= 0) mid = mid.slice(at + 1);
	return DECISION_RE.test(mid);
}

export function partitionByProvider(catalog: Entry[]): Record<string, Entry[]> {
	const byProvider: Record<string, Entry[]> = {};
	for (const m of catalog) {
		const id = String(dictGet(m, "id", ""));
		const at = id.indexOf("@");
		if (at >= 0) (byProvider[id.slice(0, at)] ??= []).push(m);
	}
	return byProvider;
}

/** Regex (re.search) with a plain-substring fallback when the pattern is not valid regex. */
export function excludeHits(pattern: string, modelId: string): boolean {
	if (!pyTruthy(pattern)) return false;
	try {
		if (new RegExp(pattern).test(modelId)) return true;
	} catch {
		// not a regex — fall through to the substring test
	}
	return modelId.includes(pattern);
}

function modalitiesIn(model: Entry): string[] {
	let mods: unknown = pyOr<unknown>(model.modalities, ["text"]);
	if (isRecord(mods)) mods = pyOr<unknown>(mods.input, ["text"]);
	if (typeof mods === "string") mods = [mods];
	const caps = pyOr<Entry>(model.capabilities, {});
	if (Array.isArray(mods) && !mods.includes("image") && pyTruthy(caps.vision)) mods = [...mods, "image"];
	const kept = (Array.isArray(mods) ? mods : []).filter((m) => PI_MODALITIES.includes(m as string)) as string[];
	return kept.length > 0 ? kept : ["text"];
}

/** Catalog entry → pi model (id prefixed). Defaults: context 131072, maxTokens 32768, max_tokens field. */
export function toPiModel(keyPrefix: string, modelId: string, m: Entry): PiModel {
	const caps = pyOr<Entry>(m.capabilities, {});
	const ctx = pyOr<unknown>(m.context_window, m.contextWindow);
	const cost = pyOr<Partial<Cost>>(m.cost, {});
	const model: PiModel = {
		id: `${keyPrefix}${modelId}`,
		name: pyOr<unknown>(m.name, modelId) as string,
		reasoning: pyTruthy(caps.reasoning) || REASONING_RE.test(modelId),
		input: modalitiesIn(m),
		contextWindow: typeof ctx === "number" && Number.isInteger(ctx) && ctx > 0 ? ctx : 131072,
		maxTokens: pyOr<unknown>(m.max_output, 32768) as number,
		cost: {
			input: pyOr<unknown>(cost.input, 0),
			output: pyOr<unknown>(cost.output, 0),
			cacheRead: pyOr<unknown>(cost.cache_read, cost.cacheRead, 0),
			cacheWrite: pyOr<unknown>(cost.cache_write, cost.cacheWrite, 0),
		},
		// Every source speaks OpenAI-compatible chat/completions (max_tokens).
		compat: { maxTokensField: "max_tokens" },
	};
	if (pyTruthy(m.type) && m.type !== "chat") model.type = m.type;
	const structural: Record<string, boolean> = {};
	for (const key of ["tool_call", "structured_output", "classification", "moderation", "decision_api"]) {
		if (caps[key] !== undefined && caps[key] !== null) structural[key] = pyTruthy(caps[key]);
	}
	if (Object.keys(structural).length > 0) model.capabilities = structural;
	return model;
}

type Check = (m: Entry, modelId: string, cfg: AdoptConfig) => string | null;

const ckExclude: Check = (_m, modelId, cfg) => {
	for (const item of pyOr<ExcludeItem[]>(cfg.exclude, [])) {
		const pattern = typeof item === "string" ? item : (dictGet(item, "id", "") as string);
		if (!excludeHits(pattern, modelId)) continue;
		let detail = `exclude pattern ${pyStrRepr(pattern)} matched`;
		if (typeof item !== "string" && (pyTruthy(dictGet(item, "reason", "")) || pyTruthy(dictGet(item, "source", undefined)))) {
			let evidence = dictGet(item, "reason", "") as string;
			if (pyTruthy(dictGet(item, "source", undefined))) {
				const source = pyRepr(dictGet(item, "source", undefined)).slice(1, -1);
				evidence = pyTruthy(evidence) ? `${evidence} (${source})` : `(${source})`;
			}
			if (pyTruthy(evidence)) detail += ` — ${evidence}`;
		}
		return detail;
	}
	return null;
};

const ckMatch: Check = (_m, modelId, cfg) => {
	const match = cfg.match;
	if (pyTruthy(match) && !new RegExp(match as string).test(modelId)) return `match ${pyStrRepr(match as string)} not found`;
	return null;
};

const ckDecision: Check = (m, _modelId, cfg) => {
	const decision = cfg.decision ?? "any";
	if (decision === "only" && !isDecisionModel(m)) return "decision:only — not a decision model";
	if (decision === "exclude" && isDecisionModel(m)) return "decision:exclude — decision model";
	return null;
};

const ckOnlyTypes: Check = (m, _modelId, cfg) => {
	const only = cfg.onlyTypes;
	if (only && pyTruthy(m.type) && !only.includes(m.type as string)) {
		return `type ${pyStrRepr(String(m.type))} not in onlyTypes ${pyRepr([...only].sort())}`;
	}
	return null;
};

const ckMinContext: Check = (m, _modelId, cfg) => {
	const minContext = cfg.minContext;
	if (!pyTruthy(minContext)) return null;
	const ctx = pyOr<unknown>(m.context_window, m.contextWindow, 0);
	if (typeof ctx === "number" && Number.isInteger(ctx) && ctx > 0 && ctx < Math.trunc(minContext as number)) {
		return `minContext ${pyNumRepr(ctx)} < ${pyNumRepr(minContext as number)}`;
	}
	return null;
};

const ckMaxCost: Check = (m, _modelId, cfg) => {
	const maxCost = cfg.maxCost;
	if (maxCost === undefined) return null;
	const cost = pyOr<Partial<Cost>>(m.cost, {});
	const prices = [
		pyOr<unknown>(cost.input, 0),
		pyOr<unknown>(cost.output, 0),
		pyOr<unknown>(cost.cache_read, cost.cacheRead, 0),
		pyOr<unknown>(cost.cache_write, cost.cacheWrite, 0),
	];
	const hit = prices.find((price) => Number(price) > Number(maxCost));
	return hit === undefined ? null : `maxCost ${pyFloatRepr(Number(hit))} > ${pyNumRepr(maxCost)}`;
};

const ckRequireToolCall: Check = (m, _modelId, cfg) => {
	if (cfg.requireToolCall && !pyTruthy(dictGet(pyOr<Entry>(m.capabilities, {}), "tool_call", undefined))) {
		return "requireToolCall — no tool_call capability";
	}
	return null;
};

const ckAccess: Check = (m, _modelId, cfg) => {
	if (matchesAccess(m, cfg.access)) return null;
	const cost = pyOr<Entry>(m.cost, {});
	return `access ${cfg.access} vs access=${pyRepr(dictGet(m, "access", undefined))} cost=${pyCostDictRepr(cost)}`;
};

/** The ordered filter chain as data — short-circuits, so a drop means later filters never saw the candidate. */
export const FILTER_STEPS: readonly (readonly [string, Check])[] = [
	["exclude", ckExclude],
	["match", ckMatch],
	["decision", ckDecision],
	["onlyTypes", ckOnlyTypes],
	["minContext", ckMinContext],
	["maxCost", ckMaxCost],
	["requireToolCall", ckRequireToolCall],
	["access", ckAccess],
];

function applyInputOverride(model: PiModel, cfg: AdoptConfig): void {
	const overrides = cfg.inputModalities;
	if (!pyTruthy(overrides)) return;
	const id = String(model.id);
	const bare = id.slice(id.indexOf("@") + 1);
	if (overrides && Object.hasOwn(overrides, bare)) model.input = [...overrides[bare]];
}

/**
 * The selection: every adopt entry sees only its own source's catalog, mirrors
 * copy an earlier entry's result under their prefix, keep pins carry ids over
 * from `current` when the catalog lacks them, requireListed filters by live
 * availability. `trace` collects one drop record per rejected candidate.
 */
export function buildAdopted(
	sourceCatalogs: Record<string, Entry[]>,
	adopt: Record<string, AdoptConfig>,
	current: Record<string, PiModel>,
	listedIds: Record<string, Set<string>> | null = null,
	trace?: TraceRecord[],
): Record<string, PiModel> {
	const bySource: Record<string, Record<string, Entry[]>> = {};
	for (const [src, catalog] of Object.entries(sourceCatalogs)) bySource[src] = partitionByProvider(catalog);
	const resolved: Record<string, PiModel> = {};
	const resolvedModels: Record<string, Record<string, PiModel>> = {};

	const filterListed = (out: Record<string, PiModel>, cfg: AdoptConfig, entryName: string): Record<string, PiModel> => {
		const sources = cfg.requireListed;
		if (!sources || sources.length === 0 || !listedIds) return out;
		const allowed = new Set<string>();
		for (const src of sources) for (const id of listedIds[src] ?? []) allowed.add(id);
		const kept: Record<string, PiModel> = {};
		for (const [fid, m] of Object.entries(out)) {
			if (allowed.has(fid.slice(fid.indexOf("@") + 1))) kept[fid] = m;
			else if (trace) {
				trace.push({ model: fid, adopt_entry: entryName, filter: "requireListed", detail: `not in live list of ${sources.join(", ")}` });
			}
		}
		return kept;
	};

	for (const [name, cfg] of Object.entries(adopt)) {
		const prefix = cfg.keyPrefix;
		if (cfg.mirrorOf !== undefined) {
			const source = resolvedModels[cfg.mirrorOf];
			if (source === undefined) {
				throw new FatalConfigError(`config: adopt '${name}': mirrorOf '${cfg.mirrorOf}' must come before '${name}'`);
			}
			const out: Record<string, PiModel> = {};
			for (const [mid, v] of Object.entries(source)) {
				const fid = prefix + mid.slice(mid.indexOf("@") + 1);
				out[fid] = { ...v, id: fid };
			}
			resolvedModels[name] = filterListed(out, cfg, name);
			continue;
		}
		const entries = bySource[cfg.source]?.[cfg.catalogProvider] ?? [];
		const out: Record<string, PiModel> = {};
		for (const m of entries) {
			const fullId = String(m.id);
			const modelId = fullId.slice(fullId.indexOf("@") + 1);
			let drop: readonly [string, string] | undefined;
			for (const [filterName, check] of FILTER_STEPS) {
				const detail = check(m, modelId, cfg);
				if (detail !== null) {
					drop = [filterName, detail];
					break;
				}
			}
			if (drop) {
				if (trace) trace.push({ model: prefix + modelId, adopt_entry: name, filter: drop[0], detail: drop[1] });
				continue;
			}
			out[prefix + modelId] = toPiModel(prefix, modelId, m);
		}
		for (const raw of cfg.keep ?? []) {
			const fid = prefix + raw;
			if (!Object.hasOwn(out, fid) && Object.hasOwn(current, fid)) out[fid] = current[fid];
		}
		for (const m of Object.values(out)) applyInputOverride(m, cfg);
		resolvedModels[name] = filterListed(out, cfg, name);
	}

	for (const models of Object.values(resolvedModels)) Object.assign(resolved, models);
	return resolved;
}

/**
 * True when a model's `name` is just its bare id — what to_pi_model writes when the catalog
 * has no name. That is a tool fallback, not a curated label: preserving it would freeze the
 * id as display name forever even after the catalog grows a real name (seen live on
 * `opencode@subq-savant-1.4-free`, 2026-12-09).
 */
export function isFallbackName(id: string, name: unknown): boolean {
	return name === id.slice(id.indexOf("@") + 1);
}

/** Copy user-intent fields (labels, compat, thinking levels, description) from the previous entry. */
export function preserveCurated(next: Record<string, PiModel>, current: Record<string, PiModel>): void {
	for (const [fid, m] of Object.entries(next)) {
		const old = current[fid];
		if (!old) continue;
		for (const key of CURATED_FIELDS) {
			if (!Object.hasOwn(old, key)) continue;
			// pollinations names stay fresh from the catalog (the old ones were long marketing copy).
			if (key === "name" && fid.startsWith("pollinations@")) continue;
			// a fallback name (== bare id) is not curation — the catalog's name gets its chance.
			if (key === "name" && isFallbackName(fid, old.name)) continue;
			m[key] = old[key];
		}
	}
}

/** Order-insensitive structural equality (Python's `==` on dicts/lists). */
export function deepEqual(a: unknown, b: unknown): boolean {
	if (a === b) return true;
	if (typeof a !== typeof b || a === null || b === null) return false;
	if (Array.isArray(a) || Array.isArray(b)) {
		if (!Array.isArray(a) || !Array.isArray(b) || a.length !== b.length) return false;
		return a.every((item, index) => deepEqual(item, b[index]));
	}
	if (typeof a === "object") {
		const ka = Object.keys(a as object);
		const kb = Object.keys(b as object);
		if (ka.length !== kb.length) return false;
		return ka.every((key) => Object.hasOwn(b as object, key) && deepEqual((a as Record<string, unknown>)[key], (b as Record<string, unknown>)[key]));
	}
	return false;
}

export function diffReport(current: Record<string, PiModel>, proposed: Record<string, PiModel>): DiffReport {
	const cur = Object.keys(current);
	const next = Object.keys(proposed);
	const add = next.filter((i) => !Object.hasOwn(current, i)).sort();
	const remove = cur.filter((i) => !Object.hasOwn(proposed, i)).sort();
	const keep = cur.filter((i) => Object.hasOwn(proposed, i)).sort();
	const change = keep.filter((i) => !deepEqual(current[i], proposed[i])).sort();
	return { add, remove, change, keep };
}

function bareId(id: string): string {
	return id.slice(id.indexOf("@") + 1);
}

/** Plan note for exclude items whose pattern matches nothing in the catalog. */
export function inertExcludes(adopt: Record<string, AdoptConfig>, sourceCatalogs: Record<string, Entry[]>): string[] {
	const bySource: Record<string, Record<string, Entry[]>> = {};
	for (const [src, catalog] of Object.entries(sourceCatalogs)) bySource[src] = partitionByProvider(catalog);
	const lines: string[] = [];
	for (const [name, cfg] of Object.entries(adopt)) {
		if (cfg.mirrorOf !== undefined) continue;
		const entries = bySource[cfg.source ?? "unii"]?.[cfg.catalogProvider] ?? [];
		const ids = entries.filter((e) => isRecord(e)).map((e) => {
			const id = String(dictGet(e, "id", ""));
			const at = id.indexOf("@");
			return at >= 0 ? id.slice(at + 1) : id;
		});
		for (const item of pyOr<ExcludeItem[]>(cfg.exclude, [])) {
			const pattern = typeof item === "string" ? item : (dictGet(item, "id", "") as string);
			if (pyTruthy(pattern) && !ids.some((id) => excludeHits(pattern, id))) {
				lines.push(`  ~ inert exclude: ${pyStrRepr(pattern)} (${name}) — matches nothing in catalog`);
			}
		}
	}
	return lines;
}

/** Plan-time warning for adopted models the daily catalog sweep has not seen for `threshold` days. */
export function staleWarnings(
	proposed: Record<string, PiModel>,
	sourceCatalogs: Record<string, Entry[]>,
	threshold = STALE_WARN_DAYS,
): string[] {
	const byId: Record<string, Entry> = {};
	for (const entries of Object.values(sourceCatalogs)) {
		for (const e of entries) if (isRecord(e) && pyTruthy(e.id)) byId[String(e.id)] = e;
	}
	const lines: string[] = [];
	for (const fid of Object.keys(proposed).sort()) {
		const days = byId[fid]?.days_since_seen;
		if (typeof days === "number" && Number.isInteger(days) && days >= threshold) {
			lines.push(`  ~ stale: ${fid} (catalog ${pyNumRepr(days)}d old — fleet alias? try --refresh-alias)`);
		}
	}
	return lines;
}

/** Compact "not adopted" lines: one per (adopt entry, filter), ids truncated. */
export function renderDropGroups(trace: TraceRecord[] | undefined, maxIds = 3): string[] {
	if (!trace || trace.length === 0) return [];
	const groups = new Map<string, Set<string>>();
	for (const r of trace) {
		const key = `${r.adopt_entry}\0${r.filter}`;
		const ids = groups.get(key) ?? new Set<string>();
		ids.add(r.model.includes("@") ? r.model.slice(r.model.indexOf("@") + 1) : r.model);
		groups.set(key, ids);
	}
	const lines = [`  not adopted (${trace.length} candidates):`];
	for (const key of [...groups.keys()].sort()) {
		const [entry, filter] = key.split("\0");
		const ids = [...(groups.get(key) ?? new Set<string>())].sort();
		const more = ids.length - maxIds;
		lines.push(`    × ${entry}/${filter} (${ids.length}): ${ids.slice(0, maxIds).join(", ")}${more > 0 ? `, +${more}` : ""}`);
	}
	return lines;
}

/** Adoption-trace lines for one model id (bare like 'm' or full 'kilo@m') — the same FILTER_STEPS, replayed. */
export function explainModel(
	modelId: string,
	sourceCatalogs: Record<string, Entry[]>,
	adopt: Record<string, AdoptConfig>,
	current: Record<string, PiModel>,
): string[] {
	let bare = modelId;
	let candidates = Object.entries(adopt).filter(([, cfg]) => cfg.mirrorOf === undefined);
	if (modelId.includes("@")) {
		const provider = modelId.slice(0, modelId.indexOf("@"));
		bare = modelId.slice(modelId.indexOf("@") + 1);
		candidates = candidates.filter(([, cfg]) => cfg.keyPrefix === `${provider}@`);
	}
	if (candidates.length === 0) return [`${modelId}: no adopt entry matches — check the prefix/config`];

	const bySource: Record<string, Record<string, Entry[]>> = {};
	for (const [src, catalog] of Object.entries(sourceCatalogs)) bySource[src] = partitionByProvider(catalog);
	const lines: string[] = [];
	for (const [name, cfg] of candidates) {
		lines.push(`${cfg.keyPrefix}${bare} via adopt entry '${name}' (${cfg.source}/${cfg.catalogProvider}):`);
		const entries = bySource[cfg.source]?.[cfg.catalogProvider] ?? [];
		const raw = entries.find((e) => {
			const id = String(dictGet(e, "id", ""));
			const at = id.indexOf("@");
			return (at >= 0 ? id.slice(at + 1) : id) === bare;
		});
		const fid = cfg.keyPrefix + bare;
		if (raw === undefined) {
			lines.push("  ✗ not in catalog");
			if ((cfg.keep ?? []).includes(bare)) {
				lines.push("    keep pin set — carried over only while present in the target block");
			}
			if (Object.hasOwn(current, fid)) lines.push("    currently in target block (survives via keep/retain)");
			const days = entries
				.map((e) => e.days_since_seen)
				.filter((d): d is number => typeof d === "number" && Number.isInteger(d));
			if (days.length > 0 && Math.max(...days) >= 1 && cfg.refreshAlias) {
				lines.push(`    catalog for '${cfg.catalogProvider}' is ${Math.max(...days)}d stale — fleet alias; try --refresh-alias`);
			}
			continue;
		}
		let droppedHere = false;
		for (const [filterName, check] of FILTER_STEPS) {
			const detail = check(raw, bare, cfg);
			if (detail === null) {
				lines.push(`  ✓ ${filterName}`);
			} else {
				lines.push(`  ✗ ${filterName} — ${detail}`);
				lines.push("    (dropped here — later filters not evaluated)");
				droppedHere = true;
				break;
			}
		}
		if (droppedHere) continue;
		for (const src of cfg.requireListed ?? []) {
			const listed = (sourceCatalogs[src] ?? [])
				.filter((e) => isRecord(e))
				.some((e) => bareId(String(e.id)) === bare);
			lines.push(listed ? `  ✓ requireListed (${src})` : `  ✗ requireListed (${src}) — not in live list`);
		}
		lines.push(`  → adopted as ${fid}`);
	}
	return lines;
}

// ── Mirror blocks (port of registry.build_mirror_blocks) ───────────────────

export interface MirrorBlock {
	key: "models" | "classifiers";
	entries: PiModel[];
}

/**
 * Derive secondary blocks from the merged selection: `fromPrefix` copies every
 * model carrying that prefix with the prefix stripped (a hand-curated legacy
 * block stays in lockstep), `decision: "only"` + `key: "classifiers"` collects
 * the adopted decision models as classifier entries. Curated fields survive
 * per id from the block's previous entries.
 */
export function buildMirrorBlocks(
	mirrorCfg: Record<string, MirrorConfig>,
	proposed: Record<string, PiModel>,
	previousBlocks: Record<string, Record<string, unknown> | undefined> | undefined,
): { blocks: Record<string, MirrorBlock>; lines: string[] } {
	const blocks: Record<string, MirrorBlock> = {};
	const lines: string[] = [];
	for (const [name, mcfg] of Object.entries(mirrorCfg)) {
		const prefix = mcfg.fromPrefix ?? "";
		const decision = mcfg.decision;
		if (!prefix && decision !== "only") {
			throw new FatalConfigError(`config: mirrorBlocks '${name}': needs 'fromPrefix' or 'decision:'only' — a bare name would mirror everything`);
		}
		const key = mcfg.key ?? "models";
		const oldById: Record<string, Record<string, unknown>> = {};
		const previousEntries = (previousBlocks?.[name] ?? {}) as Record<string, unknown>;
		for (const m of (Array.isArray(previousEntries[key]) ? previousEntries[key] : []) as unknown[]) {
			if (isRecord(m) && "id" in m) oldById[String(m.id)] = m;
		}
		const models: PiModel[] = [];
		for (const fid of Object.keys(proposed).sort()) {
			if (prefix && !fid.startsWith(prefix)) continue;
			if (decision === "only" && proposed[fid].type !== "decision" && proposed[fid].type !== "classification") continue;
			if (key === "classifiers") {
				// Classifier entries keep the full id — the System-One request sends it verbatim.
				const old = oldById[fid];
				let entry: PiModel;
				if (old) {
					entry = { ...old, id: fid };
					if (!Object.hasOwn(entry, "name")) entry.name = pyOr<unknown>(proposed[fid].name, fid) as string;
				} else {
					entry = { id: fid, name: pyOr<unknown>(proposed[fid].name, fid) as string };
				}
				models.push(entry);
				continue;
			}
			const entry: PiModel = { ...proposed[fid], id: prefix ? fid.slice(prefix.length) : fid };
			const old = oldById[String(entry.id)];
			if (old) {
				for (const field of CURATED_FIELDS) {
					if (!Object.hasOwn(old, field)) continue;
					if (field === "name" && isFallbackName(String(entry.id), old.name)) continue;
					entry[field] = old[field];
				}
			}
			models.push(entry);
		}
		const oldIds = Object.keys(oldById);
		const newIds = models.map((m) => String(m.id));
		const removed = oldIds.filter((id) => !newIds.includes(id)).sort();
		const added = newIds.filter((id) => !oldIds.includes(id)).sort();
		blocks[name] = { key, entries: models };
		lines.push(
			`mirror '${name}.${key}': ${oldIds.length} -> ${models.length}` + (added.length ? `  +${pyRepr(added)}` : "") + (removed.length ? `  -${pyRepr(removed)}` : ""),
		);
	}
	return { blocks, lines };
}

// ── Exclude lifecycle (port of excludes.py) — the import side of the one-writer rule ──

export interface ExcludeProposalEntry {
	adopt_entry: string;
	id: string;
	reason?: string;
	date?: string;
	source?: string;
}

/** {adopt_entry, id, reason, date, source} entries of a proposal; tolerant of the bare-list and {_meta, entries} forms. */
export function parseExcludeProposal(raw: unknown, source: string): ExcludeProposalEntry[] {
	const entries = isRecord(raw) && "entries" in raw ? raw.entries : raw;
	if (!Array.isArray(entries)) throw new FatalConfigError(`exclude proposal ${source}: no 'entries' list`);
	const out: ExcludeProposalEntry[] = [];
	for (const e of entries) {
		if (isRecord(e) && pyTruthy(e.adopt_entry) && pyTruthy(e.id)) {
			const entry: ExcludeProposalEntry = { adopt_entry: e.adopt_entry as string, id: e.id as string };
			if (typeof e.reason === "string") entry.reason = e.reason;
			if (typeof e.date === "string") entry.date = e.date;
			if (typeof e.source === "string") entry.source = e.source;
			out.push(entry);
		}
	}
	return out;
}

/** Newest `<resultsDir>/excludes-proposal-*.json`, or undefined when none exists. `list` is injected. */
export function latestExcludesProposal(list: (dir: string) => string[], resultsDir: string): string | undefined {
	const hits = list(resultsDir).filter((name) => name.startsWith("excludes-proposal-") && name.endsWith(".json")).sort();
	return hits.length > 0 ? `${resultsDir.replace(/\/+$/, "")}/${hits[hits.length - 1]}` : undefined;
}

/**
 * Union-merge proposal entries into the adopt entries' exclude arrays — never
 * removes. Mutates `adopt`: a new id becomes an evidence object, a same-id
 * string is upgraded, a same-id object is refreshed when reason/date/source
 * differ. Evidence objects the proposal does not confirm are listed as kept
 * (retirement stays a human decision); pattern strings are never listed.
 * `scope` limits merge and listing to the named entries. Returns (notes, changed).
 */
export function mergeExcludes(
	adopt: Record<string, { exclude?: ExcludeItem[] }>,
	proposal: ExcludeProposalEntry[],
	scope: Set<string> | null = null,
): { notes: string[]; changed: string[] } {
	const notes: string[] = [];
	const changed = new Set<string>();
	for (const e of proposal) {
		const name = e.adopt_entry;
		if (scope !== null && !scope.has(name)) continue;
		const rule = adopt[name];
		if (rule === undefined) {
			notes.push(`  ! skip ${pyStrRepr(e.id)}: no adopt entry '${name}'`);
			continue;
		}
		const cur = pyOr<ExcludeItem[]>(rule.exclude, []);
		const next = [...cur];
		const obj: ExcludeItem = { id: e.id, reason: e.reason ?? "", date: e.date ?? "", source: e.source ?? "" };
		const hit = next.findIndex((x) => (typeof x === "string" ? x : x.id) === e.id);
		if (hit === -1) {
			next.push(obj);
			notes.push(`  + ${name}: ${e.id} (evidence object)`);
		} else if (typeof next[hit] === "string") {
			next[hit] = obj;
			notes.push(`  ~ ${name}: ${e.id} string → evidence object`);
		} else if (!deepEqual(next[hit], obj)) {
			next[hit] = obj;
			notes.push(`  ~ ${name}: ${e.id} evidence refreshed (${e.source ?? "?"})`);
		}
		if (!deepEqual(next, cur)) {
			rule.exclude = next;
			changed.add(name);
		}
	}
	// Honest surfacing: evidence this proposal does not confirm stays; the reconsider-list is printed.
	const proposedIds = new Set(proposal.filter((e) => scope === null || scope.has(e.adopt_entry)).map((e) => e.id));
	for (const name of Object.keys(adopt).sort()) {
		if (scope !== null && !scope.has(name)) continue;
		for (const x of pyOr<ExcludeItem[]>(adopt[name]?.exclude, [])) {
			if (typeof x === "string") continue;
			if (!proposedIds.has(x.id)) notes.push(`  ? ${name}: ${x.id} not confirmed by proposal (kept)`);
		}
	}
	return { notes, changed: [...changed].sort() };
}

/** The CLI's `--only a,b` and `--access X` overrides on a copy of the config. */
export function withOverrides<T extends { adopt: Record<string, AdoptConfig> }>(config: T, overrides: { only?: string[]; access?: Access }): T {
	const adopt: Record<string, AdoptConfig> = {};
	for (const [name, cfg] of Object.entries(config.adopt)) {
		if (overrides.only && overrides.only.length > 0 && !overrides.only.includes(name)) continue;
		adopt[name] = overrides.access ? { ...cfg, access: overrides.access } : { ...cfg };
	}
	return { ...config, adopt };
}

// ── Plan rendering (port of cli.render_plan / smokeprobe_hint) ─────────────

export interface PlanInput {
	providerName: string;
	sourceNames: string;
	accessDesc: string;
	currentCount: number;
	proposedCount: number;
	plan: DiffReport;
	probe?: { ok: string[]; flaky: string[]; dead: Iterable<string> };
	mirrorLines?: string[];
	trace?: TraceRecord[];
	staleLines?: string[];
	inertLines?: string[];
}

/** The human change list the dry-run and the write share — same lines as modelupdater's plan. */
export function renderPlan(input: PlanInput): string[] {
	const d = input.plan;
	const dead = input.probe ? [...input.probe.dead] : [];
	const lines = [
		`sources: ${input.sourceNames} | access: ${input.accessDesc}`,
		`provider '${input.providerName}': current=${input.currentCount} proposed=${input.proposedCount}`,
		`  +add ${d.add.length}  -remove ${d.remove.length}  ~change ${d.change.length}  =keep ${d.keep.length}`,
	];
	if (input.probe && (input.probe.ok.length > 0 || input.probe.flaky.length > 0 || dead.length > 0)) {
		lines.push(`  probe: ${input.probe.ok.length} ok, ${dead.length} dead (dropped), ${input.probe.flaky.length} flaky (kept)`);
		for (const f of input.probe.flaky) lines.push(`  ? flaky: ${f}`);
	}
	for (const i of d.add) lines.push(`  + ${i}`);
	for (const i of d.remove) lines.push(`  - ${i}`);
	for (const i of d.change) lines.push(`  ~ ${i}`);
	lines.push(...(input.mirrorLines ?? []));
	lines.push(...renderDropGroups(input.trace ?? []));
	lines.push(...(input.staleLines ?? []));
	lines.push(...(input.inertLines ?? []));
	return lines;
}

/** House rule: every *new* model gets a smoke probe — recommend the existing engine, point at it. */
export function smokeprobeHint(adds: string[]): string {
	if (adds.length === 0) return "";
	return (
		"\n⚠️  NEUE Modelle — smokeproben empfohlen (House Rule): "
		+ adds.join(" ")
		+ "\n   Nutze den bestehenden Smoke-Engine: `python curation/smoke_free_models.py` "
		+ "(filtert via SMOKE_PROVIDERS/SMOKE_LIMIT; L1..L4, fail-early)."
	);
}
