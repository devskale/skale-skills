/**
 * model-updater args — pure and import-free.
 *
 * The argument line of `/model-sync`, parsed the way modelupdater's argparse
 * does: a subcommand with one optional positional, then flags. Unknown tokens
 * are ignored (argparse would error; a slash command stays forgiving).
 * `--dry` (or `--dry-run`) turns `apply` into the dry run — plan is already the
 * default command, the flag exists for the fingers that typed `apply` first.
 */

export type SyncCommand = "plan" | "apply" | "explain" | "import-excludes";

export interface SyncFlags {
	/** `--dry`/`--dry-run`: apply behaves as plan — everything computed, nothing written. */
	dry: boolean;
	only?: string[];
	access?: "free" | "paid" | "any" | "granted";
	probe: boolean;
	refreshAlias: boolean;
	json: boolean;
	write: boolean;
}

export interface SyncArgs {
	/** The command that runs — with --dry, `apply` becomes `plan`. plan is the default anyway (modelupdater runs dry unless --write). */
	command: SyncCommand;
	/** The command as typed. */
	requested: SyncCommand;
	/** model id for explain, proposal path for import-excludes. */
	argument?: string;
	flags: SyncFlags;
}

const COMMANDS: readonly SyncCommand[] = ["plan", "apply", "explain", "import-excludes"];
const ACCESSES: readonly SyncFlags["access"][] = ["free", "paid", "any", "granted"];

export function parseSyncArgs(raw: string): SyncArgs {
	const tokens = raw.trim().split(/\s+/).filter(Boolean);
	const flags: SyncFlags = { dry: false, probe: false, refreshAlias: false, json: false, write: false };
	let command: SyncCommand = "plan";
	let argument: string | undefined;
	for (let i = 0; i < tokens.length; i++) {
		const token = tokens[i];
		if ((COMMANDS as readonly string[]).includes(token)) {
			command = token as SyncCommand;
			const next = tokens[i + 1];
			if (next !== undefined && !next.startsWith("--")) argument = tokens[++i];
		} else if (token === "--dry" || token === "--dry-run") flags.dry = true;
		else if (token === "--probe") flags.probe = true;
		else if (token === "--refresh-alias") flags.refreshAlias = true;
		else if (token === "--json") flags.json = true;
		else if (token === "--write") flags.write = true;
		else if (token === "--only") {
			// "--only a,b" or "--only a, b , c" — tokens up to the next flag, comma- or space-separated.
			const names: string[] = [];
			while (tokens[i + 1] !== undefined && !tokens[i + 1].startsWith("--") && !(COMMANDS as readonly string[]).includes(tokens[i + 1])) {
				names.push(...(tokens[++i] ?? "").split(","));
			}
			flags.only = names.map((name) => name.trim()).filter(Boolean);
		}
		else if (token === "--access") {
			const value = tokens[++i];
			if ((ACCESSES as readonly string[]).includes(value ?? "")) flags.access = value as SyncFlags["access"];
		}
	}
	// A dry apply is the plan: the same selection, nothing published.
	const effective = flags.dry && (command === "apply" || command === "import-excludes") ? "plan" : command;
	return { command: effective, argument, flags, requested: command };
}
