// Treiber für die config-getriebenen imagegen-Fälle — enthält kein Fallwissen.
//
//   node fallback_runner.cjs <jsdir> <port> <fixtures-dir> classifier
//   node fallback_runner.cjs <jsdir> <port> <fixtures-dir> <fall-index> <requests.log>
//
// "classifier": jede error-Zeile aus unavailable-cases.json durch isModelUnavailable.
// Fall-Index: der Fall aus fallback-cases.json läuft gegen den Mock-Relay (mock_relay.py)
// auf localhost:<port>, hermetisch (eigenes HOME mit auth.json + gesäter imagegen-state.json,
// kein credgoo im PATH, jeder Fetch an einen anderen Host wird abgelehnt).
const fs = require("node:fs");
const os = require("node:os");
const path = require("node:path");

const [jsDir, port, fixturesDir, which, logFile] = process.argv.slice(2);
const read = (name) => JSON.parse(fs.readFileSync(path.join(fixturesDir, name), "utf8"));

if (which === "classifier") {
    const cases = read("unavailable-cases.json");
    const { isModelUnavailable } = require(path.join(jsDir, "imagegen.js"));
    let bad = 0;
    for (const c of cases) {
        const got = isModelUnavailable(c.error);
        if (got !== c.unavailable) {
            bad++;
            console.log(`  ✗ ${c.name}: erwartet ${c.unavailable}, bekommen ${got}`);
        }
    }
    console.log(`classifier-cases: ${cases.length - bad}/${cases.length}`);
    process.exit(bad ? 1 : 0);
}

const c = read("fallback-cases.json")[Number(which)];

// Hermetische Umgebung VOR dem Laden der Extension (STATE_PATH und Schlüssel-Memo sind modulweit).
const home = fs.mkdtempSync(path.join(os.tmpdir(), "imgen-fb-home-"));
fs.mkdirSync(path.join(home, ".pi", "agent"), { recursive: true });
fs.writeFileSync(path.join(home, ".pi", "agent", "auth.json"), JSON.stringify({ unii: { type: "api_key", key: "sk-test-good" } }));
fs.writeFileSync(path.join(home, ".pi", "agent", "imagegen-state.json"), JSON.stringify({ lastGoodModel: c.stored || {} }));
process.env.HOME = home;
delete process.env.UNIINFER_API_KEY;
process.env.UNIINFER_PROXY_URL = `http://127.0.0.1:${port}/v1`;
process.env.PATH = fs.mkdtempSync(path.join(os.tmpdir(), "imgen-fb-bin-")); // kein credgoo
const outDir = fs.mkdtempSync(path.join(os.tmpdir(), "imgen-fb-out-"));
process.env.IMAGEGEN_OUTPUT_DIR = outDir;

// Nur der Mock darf erreicht werden. Der Notpfad (pollinations-free) scheitert so deterministisch —
// und zwar mit dem Fehlerbild des echten Free-Tiers (402 Rate-Limit): die Diagnose am Ende darf
// sich daran nicht orientieren, sondern nur am Relais-Fehler (siehe Fall auth-rejected-hint).
const realFetch = globalThis.fetch;
globalThis.fetch = (url, init) =>
    String(url).startsWith(`http://127.0.0.1:${port}/`) ? realFetch(url, init) : Promise.reject(new Error("402 Payment Required: FREE_LIMIT (offline test)"));

const { generateAndSave } = require(path.join(jsDir, "imagegen.js"));

(async () => {
    fs.writeFileSync(logFile, "");
    const r = await generateAndSave({ prompt: "a tiny red cube", model: c.model || undefined, size: "64x64", cwd: outDir });
    const exp = c.expect;
    const posts = fs.readFileSync(logFile, "utf8").split("\n").filter(Boolean);
    const state = JSON.parse(fs.readFileSync(path.join(home, ".pi", "agent", "imagegen-state.json"), "utf8"));
    const checks = [
        ["ok", r.ok === exp.ok],
        ["modelId", exp.modelId === undefined || r.modelId === exp.modelId],
        ["provider", exp.provider === undefined || r.provider === exp.provider],
        ["fellBack", exp.fellBack === undefined || Boolean(r.fellBack) === exp.fellBack],
        ["fromModel", exp.fromModel === undefined || r.fromModel === exp.fromModel],
        ["creditExhausted", exp.creditExhausted === undefined || Boolean(r.creditExhausted) === exp.creditExhausted],
        ["suggested", exp.suggested === undefined || new RegExp(exp.suggested).test(r.suggested || "")],
        ["error", exp.error === undefined || new RegExp(exp.error).test(r.error || "")],
        ["lastGood", exp.lastGood === undefined || state.lastGoodModel?.tu === exp.lastGood],
        ["posts", exp.posts === undefined || JSON.stringify(posts) === JSON.stringify(exp.posts)],
        ["file", !exp.ok || (Boolean(r.saved?.[0]) && fs.existsSync(r.saved[0].path))],
    ];
    const failed = checks.filter(([, ok]) => !ok);
    console.log(`${c.name}: ${checks.length - failed.length}/${checks.length} ${failed.map(([n]) => n).join(",")}`);
    if (failed.length) console.log(`  result: ${JSON.stringify({ ok: r.ok, modelId: r.modelId, provider: r.provider, fellBack: r.fellBack, error: r.error })}\n  posts: ${JSON.stringify(posts)}`);
    process.exit(failed.length ? 1 : 0);
})().catch((e) => {
    console.error(String(e));
    process.exit(1);
});
