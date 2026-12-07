#!/usr/bin/env bash
# model-updater extension test suite
#   bash tests/model-updater/test.sh            # offline: structure, baseline (+ unit, integration once built)
#   LIVE_OK=1 bash tests/model-updater/test.sh  # + live smoke against the real gateway
#
# Layers (extensions/model-updater.md §5):
#   structure   — files exist, wiring is registered
#   unit        — extensions/lib/model-updater-core.ts via node type stripping, fixtures + gold
#   integration — real ModelRuntime of the installed pi, temp store, local static catalog
#   baseline    — real pi CLI in a throwaway agent dir: which entry points reach extension providers
#   live        — real gateway (opt-in; WARN otherwise)
#
# Every pi run happens with PI_CODING_AGENT_DIR=$(mktemp -d): the user's real agent dir
# (auth.json, models.json, models-store.json, packages) is never touched.
set -uo pipefail
cd "$(dirname "$0")/../.."

EXT=extensions/model-updater.ts
LIB=extensions/lib/model-updater-core.ts
DOC=extensions/model-updater.md
HERE=tests/model-updater
PASS=0; FAIL=0; WARN=0
INFO=()

ok()   { PASS=$((PASS+1)); }
bad()  { FAIL=$((FAIL+1)); echo "  FAIL: $1" >&2; }
warn() { WARN=$((WARN+1)); echo "  WARN (skipped honestly): $1" >&2; }

echo "model-updater extension tests"
echo "------------------------------"

# ── structure ───────────────────────────────────────────────────────────────
[ -f "$DOC" ] && ok || bad "$DOC missing (plan + doc)"
[ -x scripts/lint.sh ] && ok || bad "scripts/lint.sh missing"

# ── S1: scaffold — files, lint, config unit tests, opt-in, loud config ──────
TMP="$(mktemp -d)"   # run-private: parallel suites clobber fixed /tmp paths
REPO="$(pwd)"

[ -f "$EXT" ] && ok || bad "$EXT missing"
for lib_file in extensions/lib/model-updater-*.ts; do
    [ -f "$lib_file" ] && ok || bad "$lib_file missing"
    grep -q '^import' "$lib_file" && bad "$(basename "$lib_file") must stay import-free" || ok
done
if bash scripts/lint.sh >"$TMP/lint.log" 2>&1; then ok; else bad "lint.sh failed: $(tail -3 "$TMP/lint.log" | tr '\n' ' ')"; fi

if command -v node >/dev/null 2>&1; then
    # MODULE_TYPELESS_PACKAGE_JSON: the lib is loaded from a package.json without "type";
    # node then re-parses it as ESM — expected here, silenced for this one code only.
    unit_fail=0
    for unit_file in tests/model-updater/unit*.test.mts; do
        if node --disable-warning=MODULE_TYPELESS_PACKAGE_JSON "$unit_file" >"$TMP/unit.log" 2>&1; then
            # A file that reports zero tests passed asserts nothing — a vacuous pass (seen once: un-awaited tests).
            if tail -1 "$TMP/unit.log" | grep -qE 'CORE TESTS: 0 passed'; then
                bad "$(basename "$unit_file") ran zero tests — vacuous pass"
            else
                ok; echo "  unit: $(basename "$unit_file") — $(tail -1 "$TMP/unit.log")"
            fi
        else
            bad "$(basename "$unit_file") failed: $(grep -m3 -E 'FAIL:' "$TMP/unit.log" | tr '\n' ' ')"
        fi
    done
else
    warn "node not found — unit tests skipped"
fi

if command -v pi >/dev/null 2>&1; then
    # Real pi, throwaway agent dir, extension loaded from the working tree (-ne: no package extensions).
    run_pi_mu() {
        (
            cd "$MU" || exit 1
            export PI_CODING_AGENT_DIR="$MU/agent"
            timeout 60 pi -ne -e "$REPO/extensions/model-updater.ts" --list-models >"$MU/$1.out" 2>"$MU/$1.err"
            echo $? >"$MU/$1.rc"
        )
    }
    MU="$(mktemp -d)"; mkdir -p "$MU/agent"

    run_pi_mu noconfig
    if [ "$(cat "$MU/noconfig.rc")" = "0" ] && ! grep -q 'model-updater' "$MU/noconfig.err"; then ok; else bad "without a config the extension must be invisible (rc=$(cat "$MU/noconfig.rc"), $(head -2 "$MU/noconfig.err"))"; fi

    printf '%s' '{"adopt": "x", "refreshMin": 5}' >"$MU/agent/model-updater.json"
    run_pi_mu invalid
    if [ "$(cat "$MU/invalid.rc")" = "0" ] && grep -q 'model-updater: .*model-updater.json' "$MU/invalid.err" && grep -q 'config.refreshMin: unknown field' "$MU/invalid.err" && grep -q 'nothing registered' "$MU/invalid.err"; then ok; else bad "an invalid config must be reported loudly with pi continuing (rc=$(cat "$MU/invalid.rc"), $(head -3 "$MU/invalid.err"))"; fi

    printf '%s' '{ "targetProvider": { "id": "mu-t", "baseUrl": "http://127.0.0.1:9/v1" }, "sources": { "unii": { "type": "proxy", "url": "http://127.0.0.1:9/v1" } }, "adopt": { "tu": { "catalogProvider": "tu", "keyPrefix": "tu@" } } }' >"$MU/agent/model-updater.json"
    run_pi_mu valid
    # A valid config without any reusable credential registers, but says so — loudly, once, without stopping pi.
    if [ "$(cat "$MU/valid.rc")" = "0" ] && grep -q "model-updater: no credential for 'mu-t'" "$MU/valid.err" && ! grep -qi 'Failed to load extension' "$MU/valid.err"; then ok; else bad "a valid config without a credential must register with one loud hint (rc=$(cat "$MU/valid.rc"), $(head -3 "$MU/valid.err"))"; fi
    rm -rf "$MU"
else
    warn "pi not found — opt-in checks skipped"
fi

# ── S7: wiring — real pi, headless, local static catalog, no network ───────
# Proves the whole path without the gateway: /model-sync plan (dry run, nothing written),
# --json, apply (pi persists to models-store.json), offline listing, explain, exclude import,
# a catalog change following through, and a failing source leaving the store untouched.
if command -v pi >/dev/null 2>&1 && command -v python3 >/dev/null 2>&1; then
    W7="$(mktemp -d)"; A7="$W7/agent"; SRV="$W7/srv"
    mkdir -p "$A7" "$SRV/v1" "$SRV/kilo"
    PORT7="$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1])')"
    write_catalog() {
        printf '%s' '{"object":"list","data":[{"id":"tu@alpha","type":"chat","access":"free","name":"Alpha","context_window":200000,"max_output":8192,"cost":{"input":0,"output":0}},{"id":"tu@beta-paid","type":"chat","access":"paid","name":"Beta","cost":{"input":1,"output":2}},{"id":"kilo@base-only","type":"chat","access":"free","name":"Base"}'"$1"']}' >"$SRV/v1/models"
        printf '%s' '[{"id":"delta","isFree":true,"pricing":{"prompt":"0","completion":"0"},"top_provider":{"context_length":100000},"architecture":{"input_modalities":["text"]},"supported_parameters":["tools"]}]' >"$SRV/kilo/models"
    }
    write_catalog ""
    # The server is started from a subshell so it is not a job of this shell (no "Terminated" notice on cleanup);
    # its pid goes to a file. Readiness is a silent TCP probe.
    ( python3 -m http.server "$PORT7" --bind 127.0.0.1 --directory "$SRV" >"$W7/http.log" 2>&1 & echo $! >"$W7/http.pid" )
    cleanup_http() {
        if [ -f "$W7/http.pid" ]; then
            HTTP_PID="$(cat "$W7/http.pid")"
            if kill -0 "$HTTP_PID" 2>&1; then kill "$HTTP_PID"; fi
            rm -f "$W7/http.pid"
        fi
    }
    trap cleanup_http EXIT
    for _ in 1 2 3 4 5 6 7 8 9 10 11 12 13 14 15 16 17 18 19 20; do
        if python3 -c 'import socket,sys; s=socket.socket(); s.settimeout(0.3); sys.exit(0 if s.connect_ex(("127.0.0.1", int(sys.argv[1])))==0 else 1)' "$PORT7"; then break; fi
        sleep 0.3
    done
    printf '%s' '{"unii": {"type": "api_key", "key": "dummy-not-a-secret"}, "tu": {"type": "api_key", "key": "tu-dummy-not-a-secret"}}' >"$A7/auth.json"
    cat >"$A7/model-updater.json" <<EOF7
{ "targetProvider": { "id": "unii-live", "baseUrl": "http://127.0.0.1:$PORT7/v1", "authHeader": true, "piAuth": "unii" },
  "sources": { "unii": { "type": "proxy", "url": "http://127.0.0.1:$PORT7/v1", "piAuth": "unii" },
               "kilo": { "type": "kilo", "url": "http://127.0.0.1:$PORT7/kilo/models" } },
  "adopt": { "tu": { "catalogProvider": "tu", "keyPrefix": "tu@", "access": "free" },
             "kilo": { "source": "kilo", "catalogProvider": "kilo", "keyPrefix": "kilo@", "access": "free" } } }
EOF7
    run_sync() {  # $1 = tag, rest = argument line of /model-sync
        local tag="$1"; shift
        (
            cd "$W7" || exit 1
            export PI_CODING_AGENT_DIR="$A7"
            timeout 60 pi -ne -e "$REPO/$EXT" -p "/model-sync $*" --no-session >"$W7/$tag.out" 2>"$W7/$tag.err"
            echo $? >"$W7/$tag.rc"
        )
    }
    store_has() { if [ -f "$A7/models-store.json" ] && grep -q "$1" "$A7/models-store.json"; then echo yes; else echo no; fi; }
    store_ids() { python3 - "$1" <<'PYIDS'
import json, sys
store = json.load(open(sys.argv[1]))
print({name: [m.get("id") for m in entry.get("models", [])] for name, entry in store.items()})
PYIDS
    }

    run_sync plan plan
    # human output goes to the terminal via stderr (pi keeps stdout for the assistant in print mode)
    if [ "$(cat "$W7/plan.rc")" = "0" ] && grep -q "provider 'unii-live': current=0 proposed=2" "$W7/plan.err" && grep -q '^  + tu@alpha$' "$W7/plan.err" && grep -q '^  + kilo@delta$' "$W7/plan.err" && grep -q "not adopted (1 candidates)" "$W7/plan.err"; then ok; else bad "plan: $(grep -v -e 'No models available' -e 'providers.md' -e 'models.md' "$W7/plan.err" | head -8 | tr '\n' '|')"; fi
    if [ "$(store_has '\"unii-live\"')" = "no" ]; then ok; else bad "plan wrote to the store"; fi

    run_sync json "plan --json"
    if [ "$(cat "$W7/json.rc")" = "0" ] && python3 - "$W7/json.out" <<'PY7'
import json, sys
lines = [line for line in open(sys.argv[1]).read().splitlines() if line.startswith("{")]
doc = json.loads(lines[-1])
sys.exit(0 if doc["provider"] == "unii-live" and doc["add"] == ["kilo@delta", "tu@alpha"] and doc["written"] is False and doc["drops"]["tu/access"] == ["beta-paid"] else 1)
PY7
    then ok; else bad "plan --json (stdout must carry the JSON): $(tail -2 "$W7/json.out" | tr '\n' ' ')"; fi

    # --dry: an apply that computes everything and writes nothing
    run_sync dry "apply --dry"
    if [ "$(cat "$W7/dry.rc")" = "0" ] && grep -q "provider 'unii-live': current=0 proposed=2" "$W7/dry.err" && grep -q '^\[DRY-RUN\] — nothing written' "$W7/dry.err" && ! grep -q '✅ merged' "$W7/dry.err" && [ "$(store_has '\"unii-live\"')" = "no" ]; then ok; else bad "apply --dry must behave as plan: $(grep -v -e 'No models available' -e 'providers.md' -e 'models.md' "$W7/dry.err" | tail -6 | tr '\n' '|')"; fi

    run_sync apply apply
    if [ "$(cat "$W7/apply.rc")" = "0" ] && grep -q '✅ merged 2 models into' "$W7/apply.err" && [ "$(store_has 'tu@alpha')" = "yes" ] && [ "$(store_has 'kilo@delta')" = "yes" ]; then ok; else bad "apply: $(grep -v -e 'No models available' -e 'providers.md' -e 'models.md' "$W7/apply.err" | head -8 | tr '\n' '|')"; fi
    if grep -q 'dummy-not-a-secret' "$W7/apply.out" "$W7/apply.err" "$A7/models-store.json"; then bad "the credential leaked into output or store"; else ok; fi
    if grep -q 'dummy-not-a-secret' "$W7/apply3.out" "$W7/apply3.err" "$A7/models-store.json" "$W7/listmirror.out" "$W7/listmirror.err"; then bad "a mirror credential leaked into output or store"; else ok; fi

    (
        cd "$W7" || exit 1
        export PI_CODING_AGENT_DIR="$A7"
        timeout 60 pi -ne -e "$REPO/$EXT" --list-models unii-live/ >"$W7/list.out" 2>"$W7/list.err"
        echo $? >"$W7/list.rc"
    )
    if [ "$(cat "$W7/list.rc")" = "0" ] && grep -q 'tu@alpha' "$W7/list.out" && grep -q 'kilo@delta' "$W7/list.out"; then ok; else bad "offline listing after apply: $(head -4 "$W7/list.out" | tr '\n' '|')"; fi

    run_sync explain "explain tu@beta-paid"
    if [ "$(cat "$W7/explain.rc")" = "0" ] && grep -q "✗ access — access free vs access='paid'" "$W7/explain.err" && grep -q '✓ exclude' "$W7/explain.err"; then ok; else bad "explain: $(grep -v -e 'No models available' -e 'providers.md' -e 'models.md' "$W7/explain.err" | head -12 | tr '\n' '|')"; fi

    printf '%s' '{"entries":[{"adopt_entry":"tu","id":"alpha","reason":"L1 404","date":"2026-12-07","source":"smoke"}]}' >"$W7/prop.json"
    run_sync imp "import-excludes $W7/prop.json"
    if [ "$(cat "$W7/imp.rc")" = "0" ] && grep -q '+ tu: alpha (evidence object)' "$W7/imp.err" && grep -q 'DRY-RUN' "$W7/imp.err" && ! grep -q '"reason": "L1 404"' "$A7/model-updater.json"; then ok; else bad "import-excludes dry run: $(grep -v -e 'No models available' -e 'providers.md' -e 'models.md' "$W7/imp.err" | tr '\n' '|')"; fi
    run_sync impw "import-excludes $W7/prop.json --write"
    if [ "$(cat "$W7/impw.rc")" = "0" ] && grep -q '"reason": "L1 404"' "$A7/model-updater.json" && [ -f "$A7/model-updater.json.bak" ] && grep -q '✅ excludes updated in 1 adopt entry: tu' "$W7/impw.err"; then ok; else bad "import-excludes --write: $(grep -v -e 'No models available' -e 'providers.md' -e 'models.md' "$W7/impw.err" | tr '\n' '|')"; fi

    write_catalog ',{"id":"tu@late","type":"chat","access":"free","name":"Late"}'
    run_sync apply2 apply
    if [ "$(cat "$W7/apply2.rc")" = "0" ] && grep -q '✅ merged 2 models into' "$W7/apply2.err" && grep -q '^  - tu@alpha$' "$W7/apply2.err" && [ "$(store_has 'tu@late')" = "yes" ]; then ok; else bad "catalog change + new exclude: $(grep -v -e 'No models available' -e 'providers.md' -e 'models.md' "$W7/apply2.err" | head -12 | tr '\n' '|')"; fi

    # ── S8: mirrors through real pi — a models mirror is its own provider (prefix stripped),
    # a classifiers mirror registers decision models as pi classifiers (never in the chat list) ──
    write_catalog ',{"id":"tu@late","type":"chat","access":"free","name":"Late"},{"id":"hab@chat","type":"chat","access":"free","name":"Hab"},{"id":"hab@LiquidAI/d1-2B","type":"decision","access":"free","name":"d1-2B"}'
    cat >"$A7/model-updater.json" <<EOF8
{ "targetProvider": { "id": "unii-live", "baseUrl": "http://127.0.0.1:$PORT7/v1", "authHeader": true, "piAuth": "unii" },
  "sources": { "unii": { "type": "proxy", "url": "http://127.0.0.1:$PORT7/v1", "piAuth": "unii" } },
  "adopt": { "tu": { "catalogProvider": "tu", "keyPrefix": "tu@", "access": "free" },
             "hab": { "catalogProvider": "hab", "keyPrefix": "hab@", "access": "any", "onlyTypes": ["chat", "decision"] } },
  "mirrorBlocks": { "tu-live": { "fromPrefix": "tu@", "name": "tu (live)", "baseUrl": "http://127.0.0.1:$PORT7/v1", "authHeader": true, "piAuth": "tu" },
                    "dec-live": { "decision": "only", "key": "classifiers" } } }
EOF8
    run_sync apply3 apply
    if [ "$(cat "$W7/apply3.rc")" = "0" ] && grep -q "mirror 'tu-live.models': 0 -> 2" "$W7/apply3.err" && grep -q "mirror 'dec-live.classifiers': 0 -> 1" "$W7/apply3.err"; then ok; else bad "mirrors in apply output: $(grep -v -e 'No models available' -e 'providers.md' -e 'models.md' "$W7/apply3.err" | head -16 | tr '\n' '|')"; fi
    if python3 - "$A7/models-store.json" <<'PY8'
import json, sys
store = json.load(open(sys.argv[1]))
ids = lambda p: sorted(m["id"] for m in store.get(p, {}).get("models", []))
ok = (ids("unii-live") == ["hab@chat", "kilo@delta", "tu@alpha", "tu@late"]   # decision model left the chat list; kilo@delta has no rule any more and is retained
      and ids("tu-live") == ["alpha", "late"]                            # mirror strips the prefix
      and ids("dec-live") == ["hab@LiquidAI/d1-2B"]
      and store["dec-live"]["models"][0].get("type") == "classifier"
      and store["dec-live"]["models"][0].get("api") == "typesafe-system-one")
sys.exit(0 if ok else 1)
PY8
    then ok; else bad "store after mirrors: $(store_ids "$A7/models-store.json")"; fi
    (
        cd "$W7" || exit 1
        export PI_CODING_AGENT_DIR="$A7"
        timeout 60 pi -ne -e "$REPO/$EXT" --list-models tu-live/ >"$W7/listmirror.out" 2>"$W7/listmirror.err"
        echo $? >"$W7/listmirror.rc"
    )
    # the mirror authenticates with ITS credential (piAuth tu → auth.json), so pi lists it as available
    if [ "$(cat "$W7/listmirror.rc")" = "0" ] && grep -q 'tu-live' "$W7/listmirror.out" && grep -q 'alpha' "$W7/listmirror.out"; then ok; else bad "mirror provider with its own credential not listed: $(head -4 "$W7/listmirror.out" | tr '\n' '|')"; fi

    # ── S8: seedFrom — a fresh provider starts from the static models.json block, so keep pins and
    # curated fields of the hand-maintained block carry over (first plan == the Python engine's) ──
    printf '%s' '{"providers": {"legacy": {"baseUrl": "http://127.0.0.1:9/v1", "api": "openai-completions", "apiKey": "legacy-dummy", "models": [{"id": "tu@pinned", "name": "Pinned", "thinkingLevelMap": {"low": "low", "high": "high"}}, {"id": "tu@gone", "name": "Gone"}]}}}' >"$A7/models.json"
    cat >"$A7/model-updater.json" <<EOF9
{ "targetProvider": { "id": "unii-seeded", "baseUrl": "http://127.0.0.1:$PORT7/v1", "authHeader": true, "piAuth": "unii", "seedFrom": "legacy" },
  "sources": { "unii": { "type": "proxy", "url": "http://127.0.0.1:$PORT7/v1", "piAuth": "unii" } },
  "adopt": { "tu": { "catalogProvider": "tu", "keyPrefix": "tu@", "access": "free", "keep": ["pinned"] } } }
EOF9
    run_sync seeded-plan "plan"
    if [ "$(cat "$W7/seeded-plan.rc")" = "0" ] && grep -q "provider 'unii-seeded': current=2 proposed=3" "$W7/seeded-plan.err" && grep -q '^  +add 2  -remove 1  ~change 0  =keep 1$' "$W7/seeded-plan.err" && grep -q '^  - tu@gone$' "$W7/seeded-plan.err"; then ok; else bad "seeded plan: $(grep -v -e 'No models available' -e 'providers.md' -e 'models.md' "$W7/seeded-plan.err" | head -10 | tr '\n' '|')"; fi
    run_sync seeded-apply "apply"
    if [ "$(cat "$W7/seeded-apply.rc")" = "0" ] && python3 - "$A7/models-store.json" <<'PY9'
import json, sys
models = json.load(open(sys.argv[1]))["unii-seeded"]["models"]
by_id = {m["id"]: m for m in models}
sys.exit(0 if sorted(by_id) == ["tu@alpha", "tu@late", "tu@pinned"] and by_id["tu@pinned"].get("thinkingLevelMap") == {"low": "low", "high": "high"} else 1)
PY9
    then ok; else bad "seeded apply: keep pin or curated thinkingLevelMap lost ($(store_ids "$A7/models-store.json"))"; fi

    cleanup_http
    run_sync fail apply
    # sources load sorted (kilo before unii) — the first dead one names the failure
    if [ "$(cat "$W7/fail.rc")" != "0" ] && grep -q "refresh failed for 'unii-seeded'" "$W7/fail.err" && grep -qE "source '(kilo|unii)' \((kilo|proxy)\) failed: fetch failed" "$W7/fail.err" && [ "$(store_has 'tu@late')" = "yes" ] && [ "$(store_has 'hab@LiquidAI/d1-2B')" = "yes" ]; then ok; else bad "a dead source must fail loudly and keep the store (rc=$(cat "$W7/fail.rc"), $(grep model-updater "$W7/fail.err" | head -3 | tr '\n' '|'))"; fi

    trap - EXIT
    rm -rf "$W7"
else
    warn "pi or python3 not found — wiring checks skipped"
fi

# ── baseline: which pi entry points reach extension providers ───────────────
# Not a property of our code — pi's behaviour, measured. The asserts below pin only
# what the extension relies on (session start refreshes with network; the store round-trips
# offline). The reach of `pi update --models` is reported as INFO: if pi starts loading
# extensions there, the suite should say so, not turn red.
if command -v pi >/dev/null 2>&1; then
    BT="$(mktemp -d)"
    mkdir -p "$BT/agent/extensions"
    cp "$HERE/harness/probe-extension.ts" "$BT/agent/extensions/probe.ts"
    # Counters; grep -c prints 0 (and exits 1) when nothing matched yet.
    count_calls() {
        local n=0
        if [ -f "$BT/calls.log" ]; then n=$(grep -c '"event":"refresh"' "$BT/calls.log"); fi
        echo "$n"
    }
    count_net() {
        local n=0
        if [ -f "$BT/calls.log" ]; then n=$(grep -c '"allowNetwork":true' "$BT/calls.log"); fi
        echo "$n"
    }

    # Run from the temp dir: no project .pi/, no trust prompt, no package extensions.
    # Snapshots (refresh-call counts) are taken between the runs — they are the measurement.
    (
        cd "$BT" || exit 1
        export PI_CODING_AGENT_DIR="$BT/agent" PROBE_LOG="$BT/calls.log"
        timeout 60 pi --list-models probe/         >"$BT/list1.out" 2>"$BT/list1.err"; echo $? >"$BT/list1.rc"
        count_calls >"$BT/calls.after-list1"; count_net >"$BT/net.after-list1"
        # Store snapshot: an offline-only run must not have persisted a probe entry.
        if [ -f "$BT/agent/models-store.json" ] && grep -q '"probe"' "$BT/agent/models-store.json"; then echo yes >"$BT/store.after-list1"; else echo no >"$BT/store.after-list1"; fi
        timeout 60 pi update --models             >"$BT/upd.out"   2>"$BT/upd.err";   echo $? >"$BT/upd.rc"
        count_calls >"$BT/calls.after-upd";       count_net >"$BT/net.after-upd"
        timeout 60 pi -p "/probe-sync" --no-session >"$BT/sync.out" 2>"$BT/sync.err"; echo $? >"$BT/sync.rc"
        count_calls >"$BT/calls.after-sync";      count_net >"$BT/net.after-sync"
        timeout 60 pi --list-models probe/         >"$BT/list2.out" 2>"$BT/list2.err"; echo $? >"$BT/list2.rc"
        count_calls >"$BT/calls.after-list2";     count_net >"$BT/net.after-list2"
        timeout 60 pi -p "say ok" --model probe/x@one --no-session >"$BT/print.out" 2>"$BT/print.err"; echo $? >"$BT/print.rc"
        count_calls >"$BT/calls.after-print";     count_net >"$BT/net.after-print"
    )

    if [ -s "$BT/calls.log" ] && grep -q '"event":"factory"' "$BT/calls.log"; then ok; else bad "probe extension was not loaded by pi ($(head -3 "$BT/list1.err"))"; fi

    # 1. empty store, offline command: registerProvider → restore-only refresh, nothing persisted
    if [ "$(cat "$BT/calls.after-list1")" -ge 1 ] && grep '"event":"refresh"' "$BT/calls.log" | grep -q '"allowNetwork":false'; then ok; else bad "expected ≥1 offline refresh after registerProvider (calls: $(cat "$BT/calls.after-list1"))"; fi
    if [ "$(cat "$BT/store.after-list1")" = "no" ]; then ok; else bad "store has a probe entry after an offline-only run"; fi
    INFO+=("pi --list-models on an empty store: rc=$(cat "$BT/list1.rc"), shows nothing (restore-only, no network)")

    # 2. pi update --models — pi's behaviour, INFO only
    upd_calls=$(( $(cat "$BT/calls.after-upd") - $(cat "$BT/calls.after-list1") ))
    if [ "$upd_calls" -eq 0 ]; then
        INFO+=("pi update --models: does NOT reach extension providers (rc=$(cat "$BT/upd.rc"))")
    else
        INFO+=("pi update --models: reached extension providers ($upd_calls refresh calls, rc=$(cat "$BT/upd.rc"))")
    fi

    # 3. extension command as the headless trigger: forced network refresh + persistence
    sync_calls=$(( $(cat "$BT/calls.after-sync") - $(cat "$BT/calls.after-upd") ))
    sync_net=$(( $(cat "$BT/net.after-sync") - $(cat "$BT/net.after-upd") ))
    if [ "$(cat "$BT/sync.rc")" = "0" ] && [ "$sync_net" -ge 1 ] && grep '"event":"refresh"' "$BT/calls.log" | grep -q '"allowNetwork":true,"force":true'; then ok; else bad "pi -p /probe-sync: rc=$(cat "$BT/sync.rc"), $sync_calls refresh calls, $sync_net with network ($(head -2 "$BT/sync.err"))"; fi
    if grep -q '"event":"command"' "$BT/calls.log" && grep '"event":"command"' "$BT/calls.log" | grep -q '"errors":\[\],"models":1'; then ok; else bad "command handler did not see 1 model after the refresh"; fi
    if [ -f "$BT/agent/models-store.json" ] && grep -q '"probe"' "$BT/agent/models-store.json" && grep -q 'x@one' "$BT/agent/models-store.json"; then ok; else bad "models-store.json lacks the persisted probe catalog"; fi

    # 4. warm store: listed again without any network refresh
    list2_net=$(( $(cat "$BT/net.after-list2") - $(cat "$BT/net.after-sync") ))
    if [ "$(cat "$BT/list2.rc")" = "0" ] && grep -q 'x@one' "$BT/list2.out"; then ok; else bad "offline restore failed (list2.out: $(head -3 "$BT/list2.out") | err: $(head -3 "$BT/list2.err"))"; fi
    if [ "$list2_net" -eq 0 ]; then ok; else bad "warm store triggered $list2_net network refreshes in --list-models"; fi

    # 5. print mode resolves the stored model; the chat call fails at the dead port (expected)
    if grep -qi 'not found' "$BT/print.err"; then bad "stored model probe/x@one was not resolved in print mode"; else ok; fi
    print_net=$(( $(cat "$BT/net.after-print") - $(cat "$BT/net.after-list2") ))
    INFO+=("pi -p with --model: rc=$(cat "$BT/print.rc"), $print_net network refreshes — print mode is restore-only; the dead port answers: $(head -1 "$BT/print.err" | cut -c1-60)")

    for i in ${INFO[@]+"${INFO[@]}"}; do echo "  INFO: $i"; done
    rm -rf "$BT"
else
    warn "pi not found — baseline skipped"
fi

rm -rf "$TMP"
echo
echo "PASS=$PASS FAIL=$FAIL WARN=$WARN"
if [ "$FAIL" -eq 0 ]; then echo "SUITE: PASS"; else echo "SUITE: FAIL"; fi
[ "$FAIL" -eq 0 ]
