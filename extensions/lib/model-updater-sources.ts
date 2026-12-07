/**
 * model-updater sources — pure and import-free.
 *
 * Port of pis/modelupdater sources.py: the five catalog adapters, the entry
 * seam contract (normalizeEntry: id required, cost canonicalized, access
 * derived, type defaulted) and the fleet-alias staleness signal. Parity is per
 * construction — tests/model-updater/gold/sources.json is the Python engine's
 * own load_source() output for the frozen bodies in fixtures/sources-raw.json.
 *
 * Python semantics that differ from JavaScript are made explicit (pyTruthy,
 * pyOr, dictGet, pyRepr, num): an empty dict is false, `x.get(k, d)` returns
 * null when the key exists with null, `a or b or c` falls through on every
 * falsy value. Do not "simplify" those — they are the parity.
 */

export interface Cost {
	input: number;
	output: number;
	cache_read: number;
	cache_write: number;
}

/** A normalized catalog entry. Known keys are typed; the rest passes through. */
export interface CatalogEntry {
	id: string;
	name?: string;
	context_window?: number | null;
	max_output?: number | null;
	cost?: Cost;
	capabilities?: Record<string, unknown>;
	modalities?: string[] | { input?: string[] };
	access?: string;
	type?: string;
	days_since_seen?: number;
	[key: string]: unknown;
}

/** The subset of the config's source block the loaders need. */
export interface SourceSpec {
	type?: string;
	url: string;
	provider?: string;
	idPrefix?: string;
}

export interface LoadSourceDeps {
	/** GET url → parsed JSON. `apiKey` is the resolved source key (null = anonymous). */
	fetchJson: (url: string, apiKey: string | null) => Promise<unknown>;
	/** Local catalog file replacing the proxy fetch (config catalogFile). */
	readJsonFile?: (path: string) => unknown;
	catalogFile?: string;
	apiKey?: string | null;
}

export interface LoadSourceResult {
	entries: CatalogEntry[];
	malformed: number;
}

// ── Python semantics ───────────────────────────────────────────────────────

/** The Python seam's SystemExit: re-raised unwrapped by loadSource, unlike other errors. */
export class FatalSourceError extends Error {}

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

function isRecord(value: unknown): value is Record<string, unknown> {
	return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** What an f-string makes of a value: str as is, None→"None", bool capitalized, number via repr. */
export function pyRepr(value: unknown): string {
	if (typeof value === "string") return value;
	if (value === null || value === undefined) return "None";
	if (value === true) return "True";
	if (value === false) return "False";
	if (typeof value === "number") return String(value);
	return String(value);
}

/** Python float(): strings must look like a number ("0x10", "abc" fail → undefined). */
function pyFloat(value: unknown): number | undefined {
	if (typeof value === "number") return value;
	if (typeof value === "boolean") return value ? 1 : 0;
	if (typeof value !== "string") return undefined;
	const text = value.trim();
	if (/^[+-]?inf(inity)?$/i.test(text)) return /^-/.test(text) ? Number.NEGATIVE_INFINITY : Number.POSITIVE_INFINITY;
	if (/^[+-]?nan$/i.test(text)) return Number.NaN;
	if (!/^[+-]?(\d+(\.\d*)?|\.\d+)([eE][+-]?\d+)?$/.test(text)) return undefined;
	return Number(text);
}

/** Pricing strings like "-1" (auto/unmetered) or "0.000003" → number ≥ 0. */
export function num(value: unknown): number {
	const n = pyFloat(value);
	return n !== undefined && n > 0 ? n : 0;
}

// ── Seam contract ──────────────────────────────────────────────────────────

/** Normalize a catalog entry's cost to the proxy shape (cost or pricing; snake_case cache fields). */
export function costOf(m: Record<string, unknown>): Cost {
	const c = pyOr<Record<string, unknown>>(m.cost, m.pricing, {});
	return {
		input: num(pyOr(c.input, c.prompt, c.cost_input, 0)),
		output: num(pyOr(c.output, c.completion, c.cost_output, 0)),
		cache_read: num(pyOr(c.cache_read, c.cacheRead, 0)),
		cache_write: num(pyOr(c.cache_write, c.cacheWrite, 0)),
	};
}

/**
 * Enforce the entry contract: id required, cost canonicalized, access derived
 * only when empty, type defaulted to "chat" only when the key is absent.
 * Returns undefined for a malformed entry (no usable id) — callers skip and
 * count it instead of crashing mid-refresh.
 */
export function normalizeEntry(m: Record<string, unknown>): CatalogEntry | undefined {
	const mid = m.id;
	if (typeof mid !== "string" || !mid.trim()) return undefined;
	const out = { ...m } as CatalogEntry;
	out.cost = costOf(m);
	if (!pyTruthy(m.access)) {
		out.access = pyTruthy(m.cost) || pyTruthy(m.pricing) ? "paid" : "free";
	}
	if (!("type" in out)) out.type = "chat";
	return out;
}

export function normalizeCatalog(entries: unknown): { entries: CatalogEntry[]; malformed: number } {
	const out: CatalogEntry[] = [];
	let malformed = 0;
	for (const m of Array.isArray(entries) ? entries : []) {
		if (!isRecord(m)) {
			malformed += 1;
			continue;
		}
		const n = normalizeEntry(m);
		if (n === undefined) malformed += 1;
		else out.push(n);
	}
	return { entries: out, malformed };
}

/** `{"data": […]}`-wrapped or bare-list body → the list (OpenAI dialect). */
export function extractOpenaiListBody(body: unknown): unknown {
	return isRecord(body) ? dictGet(body, "data", body) : body;
}

/** Flatten the nested uniinfer {providers: {p: {models: […]}}} file form. */
export function flattenNestedProxy(catalog: { providers?: unknown }): CatalogEntry[] {
	const flat: CatalogEntry[] = [];
	const providers = (catalog.providers ?? {}) as Record<string, { models?: unknown }>;
	for (const [prov, pdata] of Object.entries(providers)) {
		for (const m of (Array.isArray(pdata?.models) ? pdata.models : []) as Record<string, unknown>[]) {
			flat.push({ ...m, id: `${prov}@${pyRepr(dictGet(m, "id", ""))}` } as CatalogEntry);
		}
	}
	return flat;
}

// ── Adapters (the fetch half is injected; these are the pure parse halves) ──

/** Kilo gateway — OpenRouter-style entries with an isFree flag. */
export function parseKiloCatalog(data: unknown): CatalogEntry[] {
	const out: CatalogEntry[] = [];
	for (const m of Array.isArray(extractOpenaiListBody(data)) ? (extractOpenaiListBody(data) as unknown[]) : []) {
		if (!isRecord(m)) throw new Error(`'${Array.isArray(m) ? "list" : typeof m}' object has no attribute 'get'`);
		const arch = pyOr<Record<string, unknown>>(m.architecture, {});
		const tp = pyOr<Record<string, unknown>>(m.top_provider, {});
		const params = new Set(pyOr<unknown[]>(m.supported_parameters, []));
		out.push({
			id: `kilo@${pyRepr(dictGet(m, "id", ""))}`,
			name: pyOr<unknown>(m.name, dictGet(m, "id", "")) as string,
			context_window: dictGet(tp, "context_length", null) as number | null,
			max_output: dictGet(tp, "max_completion_tokens", null) as number | null,
			cost: costOf(m),
			capabilities: { reasoning: params.has("reasoning") || params.has("include_reasoning") },
			modalities: pyOr<unknown>(arch.input_modalities, ["text"]) as string[],
			access: pyTruthy(m.isFree) ? "free" : "paid",
			type: "chat",
		});
	}
	return out;
}

/** gen.pollinations.ai/models — LIVE reflector catalog; free = no positive text-token price. */
export function parsePollinationsCatalog(body: unknown): CatalogEntry[] {
	const out: CatalogEntry[] = [];
	for (const m of Array.isArray(extractOpenaiListBody(body)) ? (extractOpenaiListBody(body) as unknown[]) : []) {
		if (!isRecord(m)) continue;
		const category = dictGet(m, "category", "text");
		if (category !== null && category !== "text") continue;
		const mid = pyOr<unknown>(m.name, m.id);
		if (!pyTruthy(mid)) continue;
		const pricing = pyOr<Record<string, unknown>>(m.pricing, {});
		const costIn = num(dictGet(pricing, "promptTextTokens", null));
		const costOut = num(dictGet(pricing, "completionTextTokens", null));
		const mods = pyOr<unknown>(m.input_modalities, m.modalities, ["text"]);
		out.push({
			id: `pollinations@${pyRepr(mid)}`,
			// Prefer the short title over the long description (selector readability).
			name: pyOr<unknown>(m.title, m.description, mid) as string,
			// Reads `context_window` although the feed names the field `context_length` —
			// Python parity (null here, so toPiModel defaults the window). Fix upstream first.
			context_window: dictGet(m, "context_window", null) as number | null,
			max_output: dictGet(m, "max_completion_tokens", null) as number | null,
			cost: { input: costIn, output: costOut, cache_read: 0, cache_write: 0 },
			capabilities: { reasoning: pyTruthy(m.reasoning) },
			modalities: Array.isArray(mods) ? mods : ["text"],
			access: !costIn && !costOut ? "free" : "paid",
			type: "chat",
		});
	}
	return out;
}

/** models.dev raw JSON → entries for one provider. */
export function parseModelsdevCatalog(body: unknown, providerId: string | undefined, url = ""): CatalogEntry[] {
	if (providerId === undefined) throw new Error("'provider'");
	const allProviders = isRecord(body) ? dictGet(body, "providers", body) : {};
	const pdata = isRecord(allProviders) ? dictGet(allProviders, providerId, undefined) : undefined;
	if (pdata === undefined || pdata === null) {
		throw new FatalSourceError(`models.dev: no provider '${providerId}' at ${url}`);
	}
	const out: CatalogEntry[] = [];
	const models = pyOr<Record<string, unknown>>(isRecord(pdata) ? dictGet(pdata, "models", undefined) : undefined, {});
	for (const [mid, m] of Object.entries(isRecord(models) ? models : {})) {
		if (!isRecord(m)) continue;
		const lim = pyOr<Record<string, unknown>>(m.limit, {});
		const cost = costOf(m);
		out.push({
			id: `${providerId}@${mid}`,
			name: pyOr<unknown>(m.name, mid) as string,
			context_window: dictGet(lim, "context", null) as number | null,
			max_output: dictGet(lim, "output", null) as number | null,
			cost,
			capabilities: { reasoning: pyTruthy(m.reasoning) },
			modalities: pyOr<unknown>(m.modalities, m.input_modalities, ["text"]) as string[],
			access: !cost.input && !cost.output ? "free" : "paid",
			type: "chat",
		});
	}
	return out;
}

/**
 * Generic OpenAI-compatible /models reader — the LIVE model list of a gateway
 * (metadata-free). Used as an availability filter (requireListed), not as a
 * metadata source. Not normalized: id-only entries are exempt from the seam.
 */
export function parseOpenaiList(body: unknown, idPrefix: string): { id: unknown; name: unknown }[] {
	const data = extractOpenaiListBody(body);
	const out: { id: unknown; name: unknown }[] = [];
	for (const m of Array.isArray(data) ? data : []) {
		const mid = isRecord(m) ? dictGet(m, "id", undefined) : pyRepr(m);
		const name = isRecord(m) ? pyOr<unknown>(m.name, mid) : mid;
		out.push({ id: idPrefix ? `${idPrefix}@${pyRepr(mid)}` : mid, name });
	}
	return out;
}

/** True when a fleet-alias /models response carries stale entries (cached copy, possibly renamed). */
export function aliasNeedsRefresh(entries: unknown, maxAgeDays = 0): boolean {
	for (const e of Array.isArray(entries) ? entries : []) {
		if (!isRecord(e)) continue;
		const days = e.days_since_seen;
		const isInt = (typeof days === "number" && Number.isInteger(days)) || typeof days === "boolean";
		if (isInt && Number(days) > maxAgeDays) return true;
	}
	return false;
}

// ── Loader: one source, every adapter, one error format ────────────────────

/**
 * Fetch one source and enforce the seam contract. Mirrors the Python
 * load_source(): same branch order, same error text
 * (`source '<name>' (<type>) failed: <cause>`), malformed entries counted.
 */
export async function loadSource(
	name: string,
	scfg: SourceSpec,
	deps: LoadSourceDeps,
): Promise<LoadSourceResult> {
	const stype = dictGet(scfg as unknown as Record<string, unknown>, "type", "proxy") as string;
	try {
		if (stype === "kilo") return normalizeCatalog(parseKiloCatalog(await deps.fetchJson(scfg.url, deps.apiKey ?? null)));
		if (stype === "models-dev") {
			return normalizeCatalog(parseModelsdevCatalog(await deps.fetchJson(scfg.url, deps.apiKey ?? null), scfg.provider, scfg.url));
		}
		if (stype === "pollinations") {
			return normalizeCatalog(parsePollinationsCatalog(await deps.fetchJson(scfg.url, deps.apiKey ?? null)));
		}
		if (stype === "openai-list") {
			const body = await deps.fetchJson(`${scfg.url.replace(/\/+$/, "")}/models`, deps.apiKey ?? null);
			return { entries: parseOpenaiList(body, scfg.idPrefix ?? "") as unknown as CatalogEntry[], malformed: 0 };
		}
		// proxy
		let raw: unknown;
		if (deps.catalogFile) {
			if (!deps.readJsonFile) throw new Error("catalogFile set but no readJsonFile");
			const c = deps.readJsonFile(deps.catalogFile);
			raw = isRecord(c) && "providers" in c ? flattenNestedProxy(c as { providers?: unknown }) : isRecord(c) ? dictGet(c, "data", c) : c;
		} else {
			raw = extractOpenaiListBody(await deps.fetchJson(`${scfg.url.replace(/\/+$/, "")}/models`, deps.apiKey ?? null));
		}
		return normalizeCatalog(raw);
	} catch (error) {
		if (error instanceof FatalSourceError) throw error;
		throw new Error(`source '${name}' (${stype}) failed: ${error instanceof Error ? error.message : String(error)}`);
	}
}

// ── Fleet-alias refresh (the proxy's SWR seam) ─────────────────────────────

export interface AliasRefreshDeps {
	baseUrl: string;
	apiKey: string | null;
	/** GET url → parsed JSON; rejects with an error carrying `status` for non-2xx answers. */
	getJson: (url: string, apiKey: string | null) => Promise<unknown>;
	sleep: (seconds: number) => Promise<void>;
}

/**
 * Trigger the proxy's lazy alias refresh for a fleet provider.
 * GET {base}/models/{provider} is the SWR seam: a stale cached response is
 * served while a background re-fetch starts, so bounded wait + re-check turns
 * the catalog fresh within the same run. Two rounds (6 s, 10 s) cover the
 * observed relay-chain latency; still stale afterwards means the background
 * fetch is lagging — the next run heals. HTTP/network errors degrade to a
 * status note: an older proxy without the alias route must not kill the run.
 * Returns the same note strings the Python engine prints.
 */
export async function refreshFleetAlias(
	deps: AliasRefreshDeps,
	provider: string,
	waitSchedule: readonly number[] = [6, 10],
): Promise<string> {
	const baseUrl = deps.baseUrl.replace(/\/+$/, "");
	const url = `${baseUrl}/models/${provider}`;
	try {
		for (const delay of [0, ...waitSchedule]) {
			if (delay) await deps.sleep(delay);
			const body = await deps.getJson(url, deps.apiKey);
			if (!aliasNeedsRefresh(extractOpenaiListBody(body))) {
				return delay ? `alias '${provider}': refreshed` : `alias '${provider}': fresh, no refresh needed`;
			}
		}
		return `alias '${provider}': still stale after refresh trigger (background fetch lagging; next run heals)`;
	} catch (error) {
		const status = (error as { status?: unknown } | null)?.status;
		if (typeof status === "number") return `alias '${provider}': refresh skipped (HTTP ${status})`;
		return `alias '${provider}': refresh skipped (${error instanceof Error ? error.message : String(error)})`;
	}
}
