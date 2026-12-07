// model-updater unit tests — /model-sync argument line (plan step S7).
// Run by tests/model-updater/test.sh via node's native type stripping.
import assert from "node:assert/strict";
import { parseSyncArgs } from "../../extensions/lib/model-updater-args.ts";

let pass = 0;
let fail = 0;

function test(name: string, fn: () => void): void {
	try {
		fn();
		pass += 1;
	} catch (error) {
		fail += 1;
		console.error(`FAIL: ${name} — ${error instanceof Error ? error.message : String(error)}`);
	}
}

test("no arguments → plan, every flag off", () => {
	const off = { dry: false, probe: false, refreshAlias: false, json: false, write: false };
	assert.deepEqual(parseSyncArgs(""), { command: "plan", argument: undefined, flags: off, requested: "plan" });
	assert.deepEqual(parseSyncArgs("   "), parseSyncArgs(""));
});

test("subcommands with and without a positional", () => {
	assert.deepEqual(parseSyncArgs("apply"), { command: "apply", argument: undefined, flags: { dry: false, probe: false, refreshAlias: false, json: false, write: false }, requested: "apply" });
	assert.equal(parseSyncArgs("explain hab@qwen3.6-35b").command, "explain");
	assert.equal(parseSyncArgs("explain hab@qwen3.6-35b").argument, "hab@qwen3.6-35b");
	assert.equal(parseSyncArgs("import-excludes /tmp/prop.json --write").argument, "/tmp/prop.json");
	assert.equal(parseSyncArgs("explain").argument, undefined, "no positional when the next token is a flag or nothing");
	assert.equal(parseSyncArgs("apply --probe").argument, undefined);
});

test("--dry / --dry-run: apply becomes plan, requested stays apply; plan and explain are untouched", () => {
	const dry = parseSyncArgs("apply --dry");
	assert.equal(dry.command, "plan");
	assert.equal(dry.requested, "apply");
	assert.equal(dry.flags.dry, true);
	const dryRun = parseSyncArgs("apply --dry-run --probe");
	assert.equal(dryRun.command, "plan");
	assert.equal(dryRun.flags.dry, true);
	assert.equal(dryRun.flags.probe, true, "the other flags are kept for the dry run");
	assert.equal(parseSyncArgs("plan --dry").command, "plan");
	assert.equal(parseSyncArgs("import-excludes p.json --dry").command, "plan", "a dry import never writes either");
	assert.equal(parseSyncArgs("import-excludes p.json --write").command, "import-excludes");
	assert.equal(parseSyncArgs("explain x --dry").command, "explain");
});

test("flags: --only a,b (comma or space separated, trimmed, empty dropped), --access enum, unknown values ignored", () => {
	const args = parseSyncArgs("apply --only tu, kilo , --access any --json --nope --access sideways");
	assert.deepEqual(args.flags.only, ["tu", "kilo"]);
	assert.deepEqual(parseSyncArgs("apply --only tu,kilo --probe").flags.only, ["tu", "kilo"]);
	assert.deepEqual(parseSyncArgs("apply --only tu").flags.only, ["tu"], "names stop at the end of the line");
	assert.deepEqual(parseSyncArgs("apply --only tu plan").flags.only, ["tu"], "names stop at a subcommand word");
	assert.equal(args.flags.access, "any");
	assert.equal(args.flags.json, true);
	assert.equal(parseSyncArgs("apply --access sideways").flags.access, undefined);
	assert.deepEqual(parseSyncArgs("apply --only").flags.only, [], "a bare --only names nothing");
	assert.equal(parseSyncArgs("apply --refresh-alias --write").flags.refreshAlias, true);
});

console.log(`CORE TESTS: ${pass} passed, ${fail} failed`);
process.exit(fail ? 1 : 0);
