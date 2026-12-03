/**
 * Status Line Extension — machine name + built-in footer parity + Z.ai usage
 *
 * Content parity with the built-in footer (same token/context/model rendering),
 * with intentional changes vs. the built-in:
 *
 *   Line 1: machineName prepended and ALWAYS kept first →
 *             jMacAir ~/code/my-project (main) • session-name
 *           On narrow terminals, progressively drops session → branch,
 *           then truncates cwd, but never the machine name.
 *
 *   Line 2 right: Z.ai usage LEADS the right cluster so it survives truncation:
 *             zai 6% (4h09m) glm-5.1 • low
 *           The redundant "(zai)" provider prefix is dropped when on Z.ai.
 *           % is color-coded: accent < 50% ≤ warning < 80% ≤ error.
 *
 *   Line 2 left: stats ↑↓W $cost | R CH | ctx% — re-grouped to support
 *           progressive skip on narrow terminals: (auto) → CH → R.
 *
 * Mirrors built-in features:
 *   - `xp` marker when PI_EXPERIMENTAL=1 (pi ≥ 0.79.5)
 *   - context % coloring (warning >70%, error >90%)
 *   - cache-hit rate (CH), cache read/write (R/W), cost with (sub) indicator
 *   - extension statuses on line 3
 *
 * "(auto)" is appended after the context % only when auto-compaction is actually
 * enabled. ExtensionContext does not expose `session.autoCompactionEnabled`
 * (ReadonlySessionManager is a 15-method Pick without settings access), so we
 * read the same source of truth the settings manager uses — the merged
 * `compaction.enabled` flag from the user + project settings files — and cache
 * it per session. Default is enabled (pi's own default when the key is absent).
 */

import { execSync } from "node:child_process";
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { hostname } from "node:os";
import { isAbsolute, relative, resolve, sep } from "node:path";
import type { AssistantMessage } from "@earendil-works/pi-ai";
import type { ExtensionAPI } from "@earendil-works/pi-coding-agent";
import { truncateToWidth, visibleWidth } from "@earendil-works/pi-tui";

// ── Machine name (cached once) ────────────────────────────────────────────────
const machineName = (() => {
	try {
		if (process.platform === "darwin") {
			return execSync("scutil --get ComputerName", { encoding: "utf8" }).trim();
		}
		if (process.platform === "win32") {
			return execSync("hostname", { encoding: "utf8" }).trim();
		}
	} catch {
		// fallback
	}
	return hostname().replace(/\.local$/, "");
})();

// Mirrors pi core's areExperimentalFeaturesEnabled() (not in public exports).
const isExperimental = process.env.PI_EXPERIMENTAL === "1";

// ── Helpers (cloned from built-in footer.js) ──────────────────────────────────

function sanitizeStatusText(text: string): string {
	return text
		.replace(/[\r\n\t]/g, " ")
		.replace(/ +/g, " ")
		.trim();
}

function formatTokens(count: number): string {
	if (count < 1000) return count.toString();
	if (count < 10000) return `${(count / 1000).toFixed(1)}k`;
	if (count < 1_000_000) return `${Math.round(count / 1000)}k`;
	if (count < 10_000_000) return `${(count / 1_000_000).toFixed(1)}M`;
	return `${Math.round(count / 1_000_000)}M`;
}

function formatCwdForFooter(cwd: string, home: string): string {
	if (!home) return cwd;
	const resolvedCwd = resolve(cwd);
	const resolvedHome = resolve(home);
	const relativeToHome = relative(resolvedHome, resolvedCwd);
	const isInsideHome =
		relativeToHome === "" ||
		(relativeToHome !== ".." && !relativeToHome.startsWith(`..${sep}`) && !isAbsolute(relativeToHome));
	if (!isInsideHome) return cwd;
	return relativeToHome === "" ? "~" : `~${sep}${relativeToHome}`;
}

const HOME = process.env.HOME || process.env.USERPROFILE || "";

const QUOTA_WARN_PCT = 50;
const QUOTA_ERROR_PCT = 80;

/** Pick a theme color for a quota usage percentage (shared: Z.ai + uniinfer). */
function quotaColor(pct: number): string {
	if (pct >= QUOTA_ERROR_PCT) return "error";
	if (pct >= QUOTA_WARN_PCT) return "warning";
	return "accent";
}

// ── Auto-compaction flag (read from the settings files, cached) ───────────────
// pi's own default is `true` when the key is absent (settingsManager:
// `compaction?.enabled ?? true`), so an unreadable file means "enabled".
let autoCompactionCache: { enabled: boolean; at: number } | undefined;
const AUTO_COMPACTION_TTL_MS = 60_000;

function readAutoCompactionEnabled(cwd: string): boolean {
	const now = Date.now();
	if (autoCompactionCache && now - autoCompactionCache.at < AUTO_COMPACTION_TTL_MS) {
		return autoCompactionCache.enabled;
	}
	let enabled = true; // pi's default when the key is missing
	const home = process.env.HOME || process.env.USERPROFILE || "";
	const candidates = [
		home ? join(home, ".pi", "agent", "settings.json") : "",
		cwd ? join(cwd, ".pi", "settings.json") : "",
	];
	for (const file of candidates) {
		if (!file || !existsSync(file)) continue;
		try {
			const parsed = JSON.parse(readFileSync(file, "utf8")) as { compaction?: { enabled?: unknown } };
			if (typeof parsed.compaction?.enabled === "boolean") enabled = parsed.compaction.enabled;
		} catch {
			/* unreadable/invalid settings: keep the previous value */
		}
	}
	autoCompactionCache = { enabled, at: now };
	return enabled;
}

// ── Z.ai usage ────────────────────────────────────────────────────────────────

const ZAI_PROVIDER_KEY = "zai"; // pi provider prefix (auth + display gating)
const ZAI_USAGE_API_URL = "https://api.z.ai/api/monitor/usage/quota/limit";
const ZAI_TOKENS_LIMIT_TYPE = "TOKENS_LIMIT"; // API contract: the subscription quota entry
const ZAI_LABEL = "zai"; // footer label names the SOURCE of the %
const ZAI_FETCH_COOLDOWN_MS = 30_000;
const ZAI_FETCH_TIMEOUT_MS = 8_000;
const QUOTA_PERIODIC_REFRESH_MS = 3 * 60_000; // shared: keep time-to-window fresh while idle

interface ZaiUsage {
	percentage: number;
	usage: number;
	timeRemaining?: string;
}

function isZaiProvider(provider: string | undefined): boolean {
	return provider?.toLowerCase().startsWith(ZAI_PROVIDER_KEY) ?? false;
}

function formatTimeRemainingFromEpochMs(ms: number): string {
	const now = Date.now();
	if (ms < now) return "0m";
	const totalSeconds = Math.round((ms - now) / 1000);
	const hours = Math.floor(totalSeconds / 3600);
	const minutes = Math.floor((totalSeconds % 3600) / 60);
	if (hours > 0) return `${hours}h${String(minutes).padStart(2, "0")}m`;
	if (minutes > 0) return `${minutes}m`;
	return `${totalSeconds}s`;
}

async function fetchZaiUsage(modelRegistry: {
	getApiKeyForProvider(p: string): Promise<string | undefined>;
}): Promise<ZaiUsage | undefined> {
	const apiKey = await modelRegistry.getApiKeyForProvider(ZAI_PROVIDER_KEY);
	if (!apiKey) return undefined;
	const response = await fetch(ZAI_USAGE_API_URL, {
		headers: { Authorization: `Bearer ${apiKey}` },
		signal: AbortSignal.timeout(ZAI_FETCH_TIMEOUT_MS),
	});
	if (!response.ok) return undefined;
	const data = (await response.json()) as {
		data: {
			limits: Array<{
				type: string;
				percentage: number;
				usage?: number;
				nextResetTime?: number;
			}>;
		};
	};
	const tokensLimit = data.data.limits.find((l) => l.type === ZAI_TOKENS_LIMIT_TYPE);
	if (!tokensLimit) return undefined;
	const result: ZaiUsage = {
		percentage: tokensLimit.percentage,
		usage: typeof tokensLimit.usage === "number" ? tokensLimit.usage : 0,
	};
	if (tokensLimit.nextResetTime) {
		result.timeRemaining = formatTimeRemainingFromEpochMs(tokensLimit.nextResetTime);
	}
	return result;
}

// ── Claude usage (api.anthropic.com/api/oauth/usage — OAuth subscription quota) ──

// Config — everything a future change should need, in one place.
const CLAUDE_PROVIDER_KEY = "anthropic"; // pi provider prefix (auth + display gating)
const CLAUDE_USAGE_API_URL = "https://api.anthropic.com/api/oauth/usage";
const CLAUDE_FETCH_COOLDOWN_MS = 30_000;
const CLAUDE_FETCH_TIMEOUT_MS = 8_000;
const CLAUDE_LABEL = "claude"; // footer label names the SOURCE of the %

/** Undocumented community-discovered endpoint (anthropics/claude-code#13585):
 *  5-hour session + 7-day weekly quota as utilization (0–100) with ISO 8601
 *  resets. five_hour is null while no session window is open. Works with the
 *  OAuth access token pi stores for Claude Pro/Max subscriptions. */
interface ClaudeQuota {
	utilization: number;
	resets_at?: string;
}

interface ClaudeUsage {
	fiveHour?: ClaudeQuota;
	week: ClaudeQuota;
}

function isAnthropicProvider(provider: string | undefined): boolean {
	return provider?.toLowerCase().startsWith(CLAUDE_PROVIDER_KEY) ?? false;
}

/** Countdown string for an ISO 8601 reset moment, undefined when missing/past.
 *  Day granularity for weekly windows ("3d4h"), h/m for session windows. */
function formatTimeRemainingFromIso(iso: string | undefined): string | undefined {
	if (!iso) return undefined;
	const target = Date.parse(iso);
	if (!Number.isFinite(target)) return undefined;
	const totalSeconds = Math.round((target - Date.now()) / 1000);
	if (totalSeconds <= 0) return undefined;
	const days = Math.floor(totalSeconds / 86_400);
	const hours = Math.floor((totalSeconds % 86_400) / 3600);
	const minutes = Math.floor((totalSeconds % 3600) / 60);
	if (days > 0) return `${days}d${String(hours).padStart(2, "0")}h`;
	if (hours > 0) return `${hours}h${String(minutes).padStart(2, "0")}m`;
	if (minutes > 0) return `${minutes}m`;
	return `${totalSeconds}s`;
}

async function fetchClaudeUsage(modelRegistry: {
	getApiKeyForProvider(p: string): Promise<string | undefined>;
}): Promise<ClaudeUsage | undefined> {
	const apiKey = await modelRegistry.getApiKeyForProvider(CLAUDE_PROVIDER_KEY);
	if (!apiKey) return undefined;
	const response = await fetch(CLAUDE_USAGE_API_URL, {
		headers: {
			Authorization: `Bearer ${apiKey}`,
			"anthropic-version": "2023-06-01",
		},
		signal: AbortSignal.timeout(CLAUDE_FETCH_TIMEOUT_MS),
	});
	if (!response.ok) return undefined;
	const data = (await response.json()) as {
		five_hour: ClaudeQuota | null;
		seven_day: ClaudeQuota | null;
	};
	// seven_day is the always-present layer; without it there is nothing to show.
	if (!data.seven_day || typeof data.seven_day.utilization !== "number") {
		return undefined;
	}
	const result: ClaudeUsage = { week: data.seven_day };
	if (data.five_hour && typeof data.five_hour.utilization === "number") {
		result.fiveHour = data.five_hour;
	}
	return result;
}

// ── uniinfer usage (uniinfer.skale.dev/v1/usage — proxy-counted Aqueduct windows) ──

// Config — everything a future change should need, in one place.
const UNII_PROVIDER_KEY = "unii"; // pi provider prefix (auth + display gating)
const UNII_USAGE_API_URL = "https://uniinfer.skale.dev/v1/usage";
const UNII_FETCH_COOLDOWN_MS = 30_000;
const UNII_FETCH_TIMEOUT_MS = 8_000;
const UNII_LABEL = "uni"; // footer label names the SOURCE of the % (the proxy)
/** Display windows, near → far, rendered "hour%:day%". Minute deliberately
 *  excluded: a burst guard that resets every full minute — noisy countdown,
 *  never the binding layer for display. */
const UNII_DISPLAY_WINDOWS = ["hour", "day"] as const;
/** The countdown runs to this window's reset (the near boundary). */
const UNII_COUNTDOWN_WINDOW = "hour";

interface UniWindow {
	used?: number;
	limit?: number | null;
	reset_at?: string;
}

interface UniPoolKey {
	key: string;
	used?: Record<string, number>;
	limits?: Record<string, number | null>;
	/** Upstream truth (quota_source=upstream-headers), per bare model name. */
	upstream?: Record<
		string,
		{
			requests?: { used: number; limit: number; remaining?: number; reset_at?: string };
			tokens?: { used: number; limit: number; remaining?: number; reset_at?: string };
			age_s?: number;
		}
	>;
}

interface UniUsageResponse {
	windows?: Record<string, UniWindow>;
	providers?: Record<string, { pool?: { keys?: UniPoolKey[] } }>;
}

/** One displayed layer: window name + utilisation in percent. */
interface UniWindowPct {
	window: string;
	pct: number;
}

interface UniUsage {
	windows: UniWindowPct[];
	resetIn?: string;
}

function isUniiProvider(provider: string | undefined): boolean {
	return provider?.toLowerCase().startsWith(UNII_PROVIDER_KEY) ?? false;
}

/** Utilisation of one window in percent, undefined when unmeasurable. */
function pctOf(window: UniWindow | undefined): number | undefined {
	if (typeof window?.used !== "number" || typeof window.limit !== "number" || window.limit <= 0) {
		return undefined;
	}
	return (window.used / window.limit) * 100;
}

/** Countdown string for a window's reset_at, undefined when missing/invalid. */
function countdownOf(window: UniWindow | undefined): string | undefined {
	if (!window?.reset_at) return undefined;
	const epoch = Date.parse(window.reset_at);
	return Number.isNaN(epoch) ? undefined : formatTimeRemainingFromEpochMs(epoch);
}

/** Windows of the upstream key the CURRENT model rides on (tu@… → key "tu",
 *  tu-klark@… → key "tu-klark"): its fill vs ITS OWN quota — the real truth,
 *  no pool aggregates (user decision 2026-11-11). Model prefix = alias = key. */
function currentKeyWindows(
	data: UniUsageResponse,
	prefix: string | undefined,
	bareModel: string | undefined,
): { windows: UniWindowPct[]; resetAt?: string } {
	if (!prefix) return { windows: [] };
	const keys = data.providers?.[prefix]?.pool?.keys;
	const entry = keys?.find((k) => k.key === prefix);
	if (!entry) return { windows: [] };
	const req = bareModel ? entry.upstream?.[bareModel]?.requests : undefined;
	if (req) {
		const pct = pctOf({ used: req.used, limit: req.limit });
		if (pct !== undefined) return { windows: [{ window: "day", pct }], resetAt: req.reset_at };
	}
	const windows = UNII_DISPLAY_WINDOWS.flatMap((w) => {
		const pct = pctOf({ used: entry.used?.[w], limit: entry.limits?.[w] });
		return pct === undefined ? [] : [{ window: w, pct }];
	});
	return { windows };
}

/** Fallback: aggregate windows across all providers (proxy total in TU-shaped
 *  buckets) — Richtwert, not provider truth. */
function aggregateWindows(data: UniUsageResponse): UniWindowPct[] {
	return UNII_DISPLAY_WINDOWS.flatMap((w) => {
		const pct = pctOf(data.windows?.[w]);
		return pct === undefined ? [] : [{ window: w, pct }];
	});
}

async function fetchUniUsage(
	modelRegistry: {
		getApiKeyForProvider(p: string): Promise<string | undefined>;
	},
	modelId?: string,
): Promise<UniUsage | undefined> {
	const apiKey = await modelRegistry.getApiKeyForProvider(UNII_PROVIDER_KEY);
	if (!apiKey) return undefined;
	const response = await fetch(UNII_USAGE_API_URL, {
		headers: { Authorization: `Bearer ${apiKey}` },
		signal: AbortSignal.timeout(UNII_FETCH_TIMEOUT_MS),
	});
	if (!response.ok) return undefined;
	const data = (await response.json()) as UniUsageResponse;
	const parts = modelId?.split("@") ?? [];
	const prefix = parts[0] || undefined;
	const bareModel = parts[1] || undefined;
	let { windows, resetAt } = currentKeyWindows(data, prefix, bareModel);
	if (windows.length === 0) windows = aggregateWindows(data);
	if (windows.length === 0) return undefined;
	// Upstream truth carries its own reset; calendar windows reset aligned
	// (full minute/hour, midnight UTC for Aqueduct).
	const resetIn =
		(resetAt && countdownOf({ used: 0, limit: 0, reset_at: resetAt })) ??
		countdownOf(data.windows?.[UNII_COUNTDOWN_WINDOW]) ??
		countdownOf(data.windows?.[windows[0].window]);
	return { windows, resetIn };
}

// ── Extension entry point ─────────────────────────────────────────────────────

interface TuiLike {
	requestRender(): void;
}

export default function (pi: ExtensionAPI) {
	let cachedZaiUsage: ZaiUsage | undefined;
	let lastZaiFetchTime = 0;
	let cachedUniUsage: UniUsage | undefined;
	let lastUniFetchTime = 0;
	let cachedClaudeUsage: ClaudeUsage | undefined;
	let lastClaudeFetchTime = 0;
	let periodicTimer: ReturnType<typeof setInterval> | undefined;
	let tuiRef: TuiLike | undefined;

	async function refreshZaiUsage(
		ctx: {
			model?: { provider: string } | undefined;
			modelRegistry: { getApiKeyForProvider(p: string): Promise<string | undefined> };
		},
		force = false,
	): Promise<ZaiUsage | undefined> {
		if (!isZaiProvider(ctx.model?.provider)) {
			cachedZaiUsage = undefined;
			return undefined;
		}
		const now = Date.now();
		if (!force && cachedZaiUsage && now - lastZaiFetchTime < ZAI_FETCH_COOLDOWN_MS) {
			return cachedZaiUsage;
		}
		try {
			cachedZaiUsage = await fetchZaiUsage(ctx.modelRegistry);
			lastZaiFetchTime = now;
			tuiRef?.requestRender();
		} catch {
			// keep previous cache on error
		}
		return cachedZaiUsage;
	}

	async function refreshUniUsage(
		ctx: {
			model?: { provider: string; id?: string } | undefined;
			modelRegistry: { getApiKeyForProvider(p: string): Promise<string | undefined> };
		},
		force = false,
	): Promise<UniUsage | undefined> {
		if (!isUniiProvider(ctx.model?.provider)) {
			cachedUniUsage = undefined;
			return undefined;
		}
		const now = Date.now();
		if (!force && cachedUniUsage && now - lastUniFetchTime < UNII_FETCH_COOLDOWN_MS) {
			return cachedUniUsage;
		}
		try {
			cachedUniUsage = await fetchUniUsage(ctx.modelRegistry, ctx.model?.id);
			lastUniFetchTime = now;
			tuiRef?.requestRender();
		} catch {
			// keep previous cache on error
		}
		return cachedUniUsage;
	}

	async function refreshClaudeUsage(
		ctx: {
			model?: { provider: string } | undefined;
			modelRegistry: { getApiKeyForProvider(p: string): Promise<string | undefined> };
		},
		force = false,
	): Promise<ClaudeUsage | undefined> {
		if (!isAnthropicProvider(ctx.model?.provider)) {
			cachedClaudeUsage = undefined;
			return undefined;
		}
		const now = Date.now();
		if (!force && cachedClaudeUsage && now - lastClaudeFetchTime < CLAUDE_FETCH_COOLDOWN_MS) {
			return cachedClaudeUsage;
		}
		try {
			cachedClaudeUsage = await fetchClaudeUsage(ctx.modelRegistry);
			lastClaudeFetchTime = now;
			tuiRef?.requestRender();
		} catch {
			// keep previous cache on error
		}
		return cachedClaudeUsage;
	}

	function renderUniUsage(
		usage: UniUsage | undefined,
		theme: { fg(c: string, t: string): string },
	): string {
		if (!usage) return "";
		// Layers side by side in config order ("uni 1:0%") — one percent sign at
		// the end, compact; color tracks the most-utilised (binding) layer.
		// Percentages ALWAYS round up (ceil): any nonzero usage shows as at
		// least 1% — a pool at 0.02% is "in use", not "0".
		const parts = usage.windows.map((w) => `${w.pct > 0 ? Math.ceil(w.pct) : 0}`).join(":");
		const binding = Math.max(...usage.windows.map((w) => w.pct));
		let s = theme.fg(quotaColor(binding), `${UNII_LABEL} ${parts}%`);
		if (usage.resetIn) {
			s += theme.fg("dim", ` (${usage.resetIn})`);
		}
		return s;
	}

	function renderZaiUsage(
		usage: ZaiUsage | undefined,
		theme: { fg(c: string, t: string): string },
	): string {
		if (!usage) return "";
		const pct = Math.round(usage.percentage * 10) / 10;
		let s = theme.fg(quotaColor(pct), `${ZAI_LABEL} ${pct}%`);
		if (usage.timeRemaining) {
			s += theme.fg("dim", ` (${usage.timeRemaining})`);
		}
		return s;
	}

	function renderClaudeUsage(
		usage: ClaudeUsage | undefined,
		theme: { fg(c: string, t: string): string },
	): string {
		if (!usage) return "";
		// Layers side by side, near → far ("claude 12:34%") — same shape as uni:
		// session:week, one percent sign, color tracks the binding (nearest) layer.
		const pcts = [usage.fiveHour?.utilization, usage.week.utilization].filter(
			(p): p is number => typeof p === "number",
		);
		const parts = pcts.map((p) => (p > 0 ? Math.ceil(p) : 0)).join(":");
		const binding = pcts[0] ?? usage.week.utilization;
		let s = theme.fg(quotaColor(binding), `${CLAUDE_LABEL} ${parts}%`);
		const resetIn = formatTimeRemainingFromIso(usage.fiveHour?.resets_at ?? usage.week.resets_at);
		if (resetIn) {
			s += theme.fg("dim", ` (${resetIn})`);
		}
		return s;
	}

	function startPeriodicRefresh(ctx: {
		model?: { provider: string } | undefined;
		modelRegistry: { getApiKeyForProvider(p: string): Promise<string | undefined> };
	}): void {
		stopPeriodicRefresh();
		periodicTimer = setInterval(() => {
			if (isZaiProvider(ctx.model?.provider)) {
				void refreshZaiUsage(ctx);
			}
			if (isUniiProvider(ctx.model?.provider)) {
				void refreshUniUsage(ctx);
			}
			if (isAnthropicProvider(ctx.model?.provider)) {
				void refreshClaudeUsage(ctx);
			}
		}, QUOTA_PERIODIC_REFRESH_MS);
		// Don't keep the event loop alive just for quota polling.
		periodicTimer.unref?.();
	}

	function stopPeriodicRefresh(): void {
		if (periodicTimer) {
			clearInterval(periodicTimer);
			periodicTimer = undefined;
		}
	}

	pi.on("session_start", async (_event, ctx) => {
		if (ctx.mode !== "tui") return;

		await refreshZaiUsage(ctx, true);
		await refreshUniUsage(ctx, true);

		ctx.ui.setFooter((tui, theme, footerData) => {
			tuiRef = tui;
			const unsub = footerData.onBranchChange(() => tui.requestRender());

			return {
				dispose: unsub,
				invalidate() {},
				render(width: number): string[] {
					// ── Token stats (cumulative across all session entries) ──
					let totalInput = 0;
					let totalOutput = 0;
					let totalCacheRead = 0;
					let totalCacheWrite = 0;
					let totalCost = 0;
					let latestCacheHitRate: number | undefined;

					for (const entry of ctx.sessionManager.getEntries()) {
						if (entry.type === "message" && entry.message.role === "assistant") {
							const u = (entry.message as AssistantMessage).usage;
							totalInput += u.input;
							totalOutput += u.output;
							totalCacheRead += u.cacheRead ?? 0;
							totalCacheWrite += u.cacheWrite ?? 0;
							totalCost += u.cost?.total ?? 0;
							const latestPromptTokens =
								u.input + (u.cacheRead ?? 0) + (u.cacheWrite ?? 0);
							latestCacheHitRate =
								latestPromptTokens > 0
									? ((u.cacheRead ?? 0) / latestPromptTokens) * 100
									: undefined;
						}
					}

					// ── Context usage ──
					const contextUsage = ctx.getContextUsage();
					const contextWindow =
						contextUsage?.contextWindow ?? ctx.model?.contextWindow ?? 0;
					const contextPercentValue = contextUsage?.percent ?? 0;
					const contextPercent =
						contextUsage?.percent !== null ? contextPercentValue.toFixed(1) : "?";

					// ── Line 1: machineName (always) + cwd (branch) • sessionName ──
					const machinePrefix = theme.fg("accent", machineName);
					const machineWidth = visibleWidth(machinePrefix);
					const cwdStr = formatCwdForFooter(ctx.sessionManager.getCwd(), HOME);
					const branch = footerData.getGitBranch();
					const sessionName = ctx.sessionManager.getSessionName();

					const lines: string[] = [];

					if (machineWidth >= width) {
						// Absurdly narrow: show just the machine name, truncated.
						lines.push(truncateToWidth(machinePrefix, width, theme.fg("dim", "...")));
					} else {
						// Candidate suffixes, longest → shortest. Machine always leads.
						const variants: string[] = [];
						if (branch && sessionName) variants.push(`${cwdStr} (${branch}) • ${sessionName}`);
						if (branch) variants.push(`${cwdStr} (${branch})`);
						variants.push(cwdStr);
						const avail = width - machineWidth - 1; // 1 space gap after machine
						let trailing = "";
						for (const v of variants) {
							if (visibleWidth(v) <= avail) {
								trailing = v;
								break;
							}
						}
						if (!trailing) {
							trailing = truncateToWidth(cwdStr, Math.max(0, avail), "...");
						}
						lines.push(machinePrefix + theme.fg("dim", ` ${trailing}`));
					}

					// ── Right cluster (line 2): Z.ai usage leads so it survives truncation ──
					const isZai = isZaiProvider(ctx.model?.provider);
					const isUni = isUniiProvider(ctx.model?.provider);
					const isClaude = isAnthropicProvider(ctx.model?.provider);
					const modelName = ctx.model?.id || "no-model";

					let modelCluster = modelName;
					if (ctx.model?.reasoning) {
						const thinkingLevel = pi.getThinkingLevel() || "off";
						modelCluster =
							thinkingLevel === "off"
								? `${modelName} • thinking off`
								: `${modelName} • ${thinkingLevel}`;
					}
					// Drop the redundant provider prefix when showing its usage.
					let providerPrefix = "";
					if (!isZai && !isUni && !isClaude && footerData.getAvailableProviderCount() > 1 && ctx.model) {
						providerPrefix = `(${ctx.model.provider}) `;
					}
					const modelPart = providerPrefix + modelCluster;

					const zaiPart = renderZaiUsage(cachedZaiUsage, theme);
					const uniPart = renderUniUsage(cachedUniUsage, theme);
					const claudePart = renderClaudeUsage(cachedClaudeUsage, theme);
					const quotaParts = [zaiPart, uniPart, claudePart].filter(Boolean).join(" ");
					const rightSide = quotaParts ? `${quotaParts} ${modelPart}` : modelPart;
					const rightSideWidth = visibleWidth(rightSide);

					// ── Left stats (line 2): progressive skip (auto) → CH → R ──
					const usingSubscription = ctx.model
						? ctx.modelRegistry.isUsingOAuth(ctx.model)
						: false;

					const mandatory: string[] = [];
					if (totalInput) mandatory.push(`↑${formatTokens(totalInput)}`);
					if (totalOutput) mandatory.push(`↓${formatTokens(totalOutput)}`);
					if (totalCacheWrite) mandatory.push(`W${formatTokens(totalCacheWrite)}`);
					if (totalCost || usingSubscription) {
						mandatory.push(`$${totalCost.toFixed(3)}${usingSubscription ? " (sub)" : ""}`);
					}

					// Context % (colored), with attached (auto) suffix + xp marker.
					const contextBase =
						contextPercent === "?"
							? `?/${formatTokens(contextWindow)}`
							: `${contextPercent}%/${formatTokens(contextWindow)}`;
					const ctxColor = contextPercentValue > 90
						? "error"
						: contextPercentValue > 70
							? "warning"
							: "";
					const xpSuffix = isExperimental
						? ` ${theme.fg("dim", "•")} ${theme.bold(theme.fg("warning", "xp"))}`
						: "";
					// (auto) only when auto-compaction is actually on — read from the
					// settings files (ExtensionContext exposes no session flag).
					const autoOn = readAutoCompactionEnabled(ctx.sessionManager.getCwd());
					const ctxText = autoOn ? `${contextBase} (auto)` : contextBase;
					const ctxColored = ctxColor ? theme.fg(ctxColor, ctxText) : ctxText;
					const ctxWithAuto = ctxColored + xpSuffix;
					const ctxNoAuto = ctxColored + xpSuffix;
					mandatory.push(ctxWithAuto);

					const rPart = totalCacheRead ? `R${formatTokens(totalCacheRead)}` : null;
					const chPart =
						(totalCacheRead > 0 || totalCacheWrite > 0) &&
						latestCacheHitRate !== undefined
							? `CH${latestCacheHitRate.toFixed(1)}%`
							: null;

					// Droppable, most-expendable first: (auto) → CH → R.
					// Each entry maps to a transform of the mandatory context segment +
					// which optional parts to include.
					const levels: Array<{ ctx: string; r: string | null; ch: string | null }> = [
						{ ctx: ctxWithAuto, r: rPart, ch: chPart },
						{ ctx: ctxNoAuto, r: rPart, ch: chPart },
						{ ctx: ctxNoAuto, r: rPart, ch: null },
						{ ctx: ctxNoAuto, r: null, ch: null },
					];

					// Replace the context placeholder in `mandatory` per level.
					const ctxIdx = mandatory.length - 1; // ctxWithAuto is last mandatory
					const minGap = 2;
					const available = width - rightSideWidth - minGap;

					let statsLeft = "";
					for (const lvl of levels) {
						const optional = [lvl.r, lvl.ch].filter(Boolean) as string[];
						const parts = [...mandatory.slice(0, ctxIdx), lvl.ctx, ...optional];
						statsLeft = parts.join(" ");
						if (visibleWidth(statsLeft) <= available) break;
					}

					// ── Compose line 2 ──
					let statsLeftWidth = visibleWidth(statsLeft);
					if (statsLeftWidth > width) {
						statsLeft = truncateToWidth(statsLeft, width, "...");
						statsLeftWidth = visibleWidth(statsLeft);
					}

					const totalNeeded = statsLeftWidth + minGap + rightSideWidth;
					let statsLine: string;
					if (totalNeeded <= width) {
						const padding = " ".repeat(width - statsLeftWidth - rightSideWidth);
						statsLine = statsLeft + padding + rightSide;
					} else {
						const availableForRight = width - statsLeftWidth - minGap;
						if (availableForRight > 0) {
							const truncatedRight = truncateToWidth(rightSide, availableForRight, "");
							const truncatedRightWidth = visibleWidth(truncatedRight);
							const padding = " ".repeat(
								Math.max(0, width - statsLeftWidth - truncatedRightWidth),
							);
							statsLine = statsLeft + padding + truncatedRight;
						} else {
							statsLine = statsLeft;
						}
					}

					const dimStatsLeft = theme.fg("dim", statsLeft);
					const remainder = statsLine.slice(statsLeft.length);
					const dimRemainder = theme.fg("dim", remainder);
					lines.push(dimStatsLeft + dimRemainder);

					// ── Line 3: extension statuses ──
					const extensionStatuses = footerData.getExtensionStatuses();
					if (extensionStatuses.size > 0) {
						const sortedStatuses = Array.from(extensionStatuses.entries())
							.sort(([a], [b]) => a.localeCompare(b))
							.map(([, text]) => sanitizeStatusText(text));
						const statusLine = sortedStatuses.join(" ");
						lines.push(truncateToWidth(statusLine, width, theme.fg("dim", "...")));
					}

					return lines;
				},
			};
		});

		startPeriodicRefresh(ctx);
	});

	// Refresh quota usage on model switch
	pi.on("model_select", async (event, ctx) => {
		if (isZaiProvider(event.model.provider)) {
			await refreshZaiUsage(ctx, true);
		} else {
			cachedZaiUsage = undefined;
		}
		if (isUniiProvider(event.model.provider)) {
			await refreshUniUsage(ctx, true);
		} else {
			cachedUniUsage = undefined;
		}
	});

	// Refresh quota usage after each turn
	pi.on("turn_end", async (_event, ctx) => {
		if (isZaiProvider(ctx.model?.provider)) {
			await refreshZaiUsage(ctx);
		}
		if (isUniiProvider(ctx.model?.provider)) {
			await refreshUniUsage(ctx);
		}
		if (isAnthropicProvider(ctx.model?.provider)) {
			await refreshClaudeUsage(ctx);
		}
	});

	// Stop periodic quota polling on shutdown.
	pi.on("session_shutdown", async () => {
		stopPeriodicRefresh();
	});
}
