/**
 * model-updater args — pure and import-free.
 *
 * The argument line of `/model-sync`, parsed the way modelupdater's argparse
 * does: a subcommand with one optional positional, then flags. Unknown tokens
 * are ignored (argparse would error; a slash command stays forgiving).
 */

export type SyncCommand = "plan" | "apply" | "explain" | "import-excludes";

export interface SyncFlags {
	only?: string[];
	access?: "free" | "paid" | "any" | "granted";
	probe: boolean;
	refreshAlias: boolean;
	json: boolean;
	write: boolean;
}

export interface SyncArgs {
	/** plan is the default — like the Python engine, whose run is a dry-run unless --write. */
	command: SyncCommand;
	/** model id for explain, proposal path for import-excludes. */
	argument?: string;
	flags: SyncFlags;
}

const COMMANDS: readonly SyncCommand[] = ["plan", "apply", "explain", "import-excludes"];
const ACCESSES: readonly SyncFlags["access"][] = ["free", "paid", "any", "granted"];

export function parseSyncArgs(raw: string): SyncArgs {
	const tokens = raw.trim().split(/\s+/).filter(Boolean);
	const flags: SyncFlags = { probe: false, refreshAlias: false, json: false, write: false };
	let command: SyncCommand = "plan";
	let argument: string | undefined;
	for (let i = 0; i < tokens.length; i++) {
		const token = tokens[i];
		if ((COMMANDS as readonly string[]).includes(token)) {
			command = token as SyncCommand;
			const next = tokens[i + 1];
			if (next !== undefined && !next.startsWith("--")) argument = tokens[++i];
		} else if (token === "--probe") flags.probe = true;
		else if (token === "--refresh-alias") flags.refreshAlias = true;
		else if (token === "--json") flags.json = true;
		else if (token === "--write") flags.write = true;
		else if (token === "--only") flags.only = (tokens[++i] ?? "").split(",").map((name) => name.trim()).filter(Boolean);
		else if (token === "--access") {
			const value = tokens[++i];
			if ((ACCESSES as readonly string[]).includes(value ?? "")) flags.access = value as SyncFlags["access"];
		}
	}
	return { command, argument, flags };
}
