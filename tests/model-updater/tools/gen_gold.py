#!/usr/bin/env python3
"""Generate the parity fixtures + gold for tests/model-updater (plan step S2).

The Python engine (pis/modelupdater) is the reference the extension must match.
This tool captures small, deterministic subsets of the live catalogs, freezes
them as fixtures, and runs the engine's own ``load_source`` on those frozen
bodies — the result is the gold the TypeScript adapters are compared against.

    python3 tests/model-updater/tools/gen_gold.py --modelupdater ../../pis/modelupdater

Needs network once (the catalogs are public except the unii proxy, whose key is
resolved through the engine: env → models.json block → ~/.pi/agent/auth.json).
The key never leaves the process; the fixtures hold catalog metadata only.

Output (all committed):
    fixtures/sources-raw.json     frozen raw bodies per source (+ synthetic edge cases)
    fixtures/sources-config.json  the source configs the bodies were loaded with
    fixtures/current-unii.json    the live target block — the "current" list (keep pins, curated fields)
    fixtures/current-blocks.json  the live mirror blocks (previous entries for mirrors' curated fields)
    gold/sources.json            engine output per source: entries + malformed count
    gold/sources-errors.json     engine error messages for the failure cases
    gold/pipeline.json           build_adopted + trace + plan + explain on the frozen catalogs,
                                 with the live adopt rules (fixtures/modelupdater-config.json — descriptions stripped)
    gold/probe.json              the engine's chat/decision probe status for scripted HTTP answers
    gold/alias.json              sources.refresh_fleet_alias notes for scripted /models/{alias} answers
    gold/excludes.json           excludes.merge_excludes notes/changed for a sample policy and proposals
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIXTURES = HERE.parent / "fixtures"
GOLD = HERE.parent / "gold"


def pick(entries: list, pred, n: int) -> list:
    """First n entries matching pred, in catalog order (deterministic)."""
    return [e for e in entries if pred(e)][:n]


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--modelupdater", required=True, help="path to pis/modelupdater (the package dir)")
    ap.add_argument("--config", help="modelupdater config.json (default: <modelupdater>/config.json)")
    ap.add_argument("--current", default=str(Path.home() / ".pi/agent/models.json"),
                    help="pi models.json whose target block is the 'current' list (keep pins, curated fields)")
    ap.add_argument("--skip-pipeline", action="store_true", help="only regenerate the sources gold")
    args = ap.parse_args()

    pkg = Path(args.modelupdater).resolve()
    sys.path.insert(0, str(pkg.parent))
    import modelupdater as mu  # noqa: E402  (path set above)
    import modelupdater.pipeline as pl  # noqa: E402
    import modelupdater.sources as src  # noqa: E402

    cfg = json.loads(Path(args.config or pkg / "config.json").read_text())
    sources = cfg["sources"]
    unii_key = src.resolve_api_key(sources["unii"], {})

    def get(name: str):
        scfg = sources[name]
        url = scfg["url"].rstrip("/") + ("/models" if scfg["type"] == "proxy" else "")
        return src.http_get_json(url, unii_key if name == "unii" else None)

    proxy, kilo, pollinations, modelsdev = get("unii"), get("kilo"), get("pollinations"), get("modelsdev")

    # ── subsets: every shape the parsers branch on, plus malformed entries ──
    proxy_sel = (
        pick(proxy["data"], lambda e: e["id"].startswith("tu@"), 5)
        + pick(proxy["data"], lambda e: e["id"].startswith("kilo@") and ":free" in e["id"], 1)
        + pick(proxy["data"], lambda e: e["id"].startswith("kilo@") and ":free" not in e["id"], 1)
        + pick(proxy["data"], lambda e: e["id"] == "hab@qwen3.6-35b", 1)
        + pick(proxy["data"], lambda e: e["id"].startswith("hab@LiquidAI/"), 1)
        + pick(proxy["data"], lambda e: e["id"].startswith("hab@") and ("tts" in e["id"] or "asr" in e["id"]), 1)
        + pick(proxy["data"], lambda e: e["id"].startswith("opencode@jev"), 1)
        + pick(proxy["data"], lambda e: e["id"].startswith("opencode@") and "jev" not in e["id"], 2)
        + pick(proxy["data"], lambda e: e["id"].startswith("pollinations@"), 2)
        + pick(proxy["data"], lambda e: e["id"].startswith("mistral@") and "embed" in e["id"], 1)
        + pick(proxy["data"], lambda e: e["id"].startswith("mistral@") and "embed" not in e["id"], 1)
        + pick(proxy["data"], lambda e: e["id"].startswith("groq@") and float((e.get("cost") or {}).get("input") or 0) > 0, 1)
        + pick(proxy["data"], lambda e: e["id"].startswith("groq@") and not float((e.get("cost") or {}).get("input") or 0), 1)
        + pick(proxy["data"], lambda e: e["id"].startswith("cohere@"), 1)
        + [{"object": "model"}, "junk", {"id": "   "}]
    )
    kilo_sel = (
        pick(kilo["data"], lambda e: e.get("isFree"), 3)
        + pick(kilo["data"], lambda e: not e.get("isFree"), 2)
        + pick(kilo["data"], lambda e: "include_reasoning" in (e.get("supported_parameters") or []), 1)
        + pick(kilo["data"], lambda e: e["id"].startswith("kilo-auto/"), 1)
        + [{"id": ""}, {"object": "model"}]
    )
    pollinations_sel = (
        pick(pollinations, lambda e: e.get("category", "text") == "text" and e.get("title"), 3)
        + pick(pollinations, lambda e: e.get("category", "text") == "text" and not e.get("title"), 2)
        + pick(pollinations, lambda e: e.get("category") == "decision", 1)
        + pick(pollinations, lambda e: e.get("category") == "image", 1)
        + pick(pollinations, lambda e: e.get("category", "text") == "text" and e.get("paid_only"), 1)
    )
    md_all = modelsdev.get("providers", modelsdev)
    md_pid = "opencode"
    md_models = list(md_all[md_pid]["models"].items())[:6]
    modelsdev_sel = {md_pid: {**md_all[md_pid], "models": dict(md_models)}, "ghost": {"models": {}}}

    raw = {
        "proxy": {"object": "list", "data": proxy_sel, "version": "fixture"},
        "kilo": {"data": kilo_sel},
        "pollinations": pollinations_sel,
        "modelsdev": modelsdev_sel,
        "openai_list": {"data": [{"id": "a"}, {"id": "b", "name": "B"}, "bare", 5]},
        "edge_proxy": {"data": [
            {"id": "e@empty-cost", "cost": {}},
            {"id": "e@type-null", "type": None, "cost": {"input": "-1", "output": "abc", "cache_read": "0x10"}},
            {"id": "e@pricing-only", "pricing": {"prompt": "0.5"}},
            {"id": "e@bool-cost", "cost": {"input": True, "output": "1e-3"}},
            {"id": 5},
            {"id": True, "cost": {"input": 1}},
        ]},
        "nested_proxy_file": {"providers": {"tu": {"models": [
            {"id": "nested-a", "context_window": 1000, "cost": {"input": 0, "output": 0}},
            {"id": "", "context_window": 5},
        ]}}},
    }

    urls = {
        "proxy": sources["unii"]["url"],
        "kilo": sources["kilo"]["url"],
        "pollinations": sources["pollinations"]["url"],
        "modelsdev": sources["modelsdev"]["url"],
        "openai_list": "https://zen.example/v1",
        "edge_proxy": "https://edge.example/v1",
    }
    scfgs = {
        "proxy": {"type": "proxy", "url": urls["proxy"]},
        "kilo": {"type": "kilo", "url": urls["kilo"]},
        "pollinations": {"type": "pollinations", "url": urls["pollinations"]},
        "modelsdev": {"type": "models-dev", "url": urls["modelsdev"], "provider": md_pid},
        "openai_list": {"type": "openai-list", "url": urls["openai_list"], "idPrefix": "opencode"},
        "edge_proxy": {"type": "proxy", "url": urls["edge_proxy"]},
    }
    nested_file = str(FIXTURES / "nested_proxy_file.json")
    # The nested file form is read from disk by the engine — write it before the gold run.
    FIXTURES.mkdir(parents=True, exist_ok=True)
    GOLD.mkdir(parents=True, exist_ok=True)
    Path(nested_file).write_text(json.dumps(raw["nested_proxy_file"], indent=1) + "\n")

    # ── gold: the engine's own load_source, fed with the frozen bodies ──────
    def frozen_http(url, api_key=None, timeout=30):
        for name, base in urls.items():
            if url == base or url == base.rstrip("/") + "/models":
                return json.loads(json.dumps(raw[name]))  # fresh copy per call
        raise OSError("boom")

    real_http_get = src.http_get_json
    src.http_get_json = frozen_http  # the engine resolves it from module globals
    # sources.load_source's catalog_file branch references load_json without importing it
    # (F821, found 2026-12-07; the Python updater stays untouched by decision). For the
    # gold run the name is injected with registry.load_json's semantics so the real
    # control flow of that branch is exercised.
    src.load_json = lambda p: json.loads(Path(p).expanduser().read_text())
    gold, errors = {}, {}
    for name, scfg in scfgs.items():
        entries, malformed = mu.load_source(name, scfg, catalog_file=None, providers_block={})
        gold[name] = {"entries": entries, "malformed": malformed}
    entries, malformed = mu.load_source("proxy", scfgs["proxy"], catalog_file=nested_file, providers_block={})
    gold["nested_proxy_file"] = {"entries": entries, "malformed": malformed}

    for label, (name, scfg) in {
        "modelsdev_unknown_provider": ("modelsdev", {**scfgs["modelsdev"], "provider": "nope"}),
        "unknown_source_type": ("weird", {"type": "nope", "url": "https://x.example"}),
    }.items():
        try:
            mu.load_source(name, scfg, catalog_file=None, providers_block={})
            errors[label] = None
        except SystemExit as e:
            errors[label] = str(e.code)

    (FIXTURES / "sources-raw.json").write_text(json.dumps(raw, indent=1, ensure_ascii=False) + "\n")
    (FIXTURES / "sources-config.json").write_text(
        json.dumps({"sources": scfgs, "nested_proxy_file": "nested_proxy_file.json"}, indent=1) + "\n")
    (GOLD / "sources.json").write_text(json.dumps(gold, indent=1, ensure_ascii=False) + "\n")
    (GOLD / "sources-errors.json").write_text(json.dumps(errors, indent=1) + "\n")

    # ── gold: pipeline — the engine's build_adopted/trace/plan/explain on the frozen catalogs ──
    pipeline = None
    if not args.skip_pipeline:
        import copy

        # The policy fixture is this config with the registry keys out, the target provider in and
        # the free-text descriptions dropped (operational lore stays out of a public repo; the
        # descriptions carry no policy). Written here so a regeneration never resurrects them.
        live_policy = json.loads((pkg / "config.json").read_text())
        policy = json.loads(json.dumps(live_policy))  # deep copy
        for key in ("$schema", "targetModelsJson", "targetPiProvider"):
            policy.pop(key, None)
        for section in ("sources", "adopt"):
            for entry in policy.get(section, {}).values():
                entry.pop("description", None)
        policy["targetProvider"] = {"id": "unii-live", "baseUrl": live_policy["sources"]["unii"]["url"], "authHeader": True, "piAuth": "unii"}
        (FIXTURES / "modelupdater-config.json").write_text(json.dumps(policy, indent=2, ensure_ascii=False) + "\n")
        models_json = json.loads(Path(args.current).expanduser().read_text())
        current_list = models_json["providers"][live_policy["targetPiProvider"]]["models"]
        current = {m["id"]: m for m in current_list}
        source_catalogs = {
            "unii": gold["proxy"]["entries"],
            "kilo": gold["kilo"]["entries"],
            "pollinations": gold["pollinations"]["entries"],
            "openai_list": gold["openai_list"]["entries"],
        }
        listed_ids = {
            name: {(e["id"].split("@", 1)[1] if "@" in e["id"] else e["id"]) for e in entries if isinstance(e, dict)}
            for name, entries in source_catalogs.items()
        }
        # cli.main's prelude: every entry gets its effective source and access before the pipeline sees it.
        adopt = copy.deepcopy(policy["adopt"])
        for acfg in adopt.values():
            acfg.setdefault("source", "unii")
            acfg["access"] = acfg.get("access", policy.get("defaultAccess", "free"))
        trace: list[dict] = []
        proposed = pl.build_adopted(source_catalogs, adopt, current, None, trace=trace)
        pl.preserve_curated(proposed, current)
        explain_ids = [
            "tu@deepseek-v4-vision-exp-284b", "tu@d1-3b", "kilo@recursive/flint-v1.1:free",
            "hab@LiquidAI/d1-2B", "hab@qwen3.6-35b", "groq@gpt-oss-20b", "mistral@codestral-embed",
            "opencode@jev-1.13-free", "pollinations@x", "cohere@command-a-plus-05-2026", "nope@zzz",
        ]
        # A second config exercises the branches the live policy leaves closed:
        # mirrorOf, requireListed, decision:"only".
        alt_add = {
            "kilo_copy": {"source": "kilo", "catalogProvider": "kilo", "keyPrefix": "kilo2@",
                          "mirrorOf": "kilo", "requireListed": ["openai_list"]},
            "decisions": {"source": "unii", "catalogProvider": "hab", "keyPrefix": "dec@", "decision": "only"},
        }
        for acfg in alt_add.values():
            acfg.setdefault("source", "unii")
            acfg["access"] = acfg.get("access", policy.get("defaultAccess", "free"))
        alt_adopt = {**copy.deepcopy(adopt), **copy.deepcopy(alt_add)}
        alt_trace: list[dict] = []
        alt_proposed = pl.build_adopted(source_catalogs, alt_adopt, current, listed_ids, trace=alt_trace)
        # cli.main's tail: retain unadopted prefixes (no --prune), then decision models leave the chat target.
        prefixes = tuple(pl.adopted_prefixes(adopt))
        final = {k: v for k, v in proposed.items() if v.get("type") not in ("decision", "classification")}
        for fid, m in current.items():
            if not fid.startswith(prefixes) and fid not in final:
                final[fid] = m
        pipeline = {
            "explain_ids": explain_ids,
            "default": {
                "final_models": [final[i] for i in sorted(final)],
                "final_plan": pl.diff_report(current, final),
                "proposed": proposed,
                "trace": trace,
                "stale": pl.stale_warnings(proposed, source_catalogs),
                "inert": pl.inert_excludes(adopt, source_catalogs),
                "plan": pl.diff_report(current, proposed),
                "drops": pl.render_drop_groups(trace),
                "explain": {i: pl.explain_model(i, source_catalogs, adopt, current) for i in explain_ids},
            },
            "alt": {
                "adopt_add": alt_add,
                "proposed": alt_proposed,
                "trace": alt_trace,
                "explain": {i: pl.explain_model(i, source_catalogs, alt_adopt, current)
                            for i in ("kilo@recursive/flint-v1.1:free", "kilo2@recursive/flint-v1.1:free",
                                      "dec@LiquidAI/d1-2B", "dec@qwen3.6-35b")},
            },
        }
        # ── gold: probe classification — the engine's own probe functions behind a scripted urlopen ──
        import io
        import urllib.error
        import urllib.request

        class _Resp:
            def __init__(self, body: bytes):
                self._body = body

            def read(self) -> bytes:
                return self._body

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        script: list = []   # one (status, body) or exception per attempt, consumed in order
        calls: list[dict] = []

        def fake_urlopen(req, timeout=None):
            calls.append({"url": req.full_url, "timeout": timeout,
                          "auth": req.get_header("Authorization"),
                          "ua": req.get_header("User-agent"),
                          "body": json.loads(req.data) if req.data else None})   # GET has no body
            if not script:
                raise AssertionError("probe script exhausted")
            step = script.pop(0)
            if isinstance(step, Exception):
                raise step
            status, body = step
            if 200 <= status < 300:
                return _Resp(body.encode())
            raise urllib.error.HTTPError(req.full_url, status, "scripted", {}, io.BytesIO(body.encode()))

        real_urlopen, real_sleep = src.urllib.request.urlopen, pl.time.sleep
        src.urllib.request.urlopen = fake_urlopen      # pipeline.py does `import urllib.request` — same module object
        urllib.request.urlopen = fake_urlopen
        pl.time.sleep = lambda s: None
        probe_cases = {
            "chat": [
                [(200, "")], [(404, "")], [(400, "Unknown model")], [(400, "bad request")],
                [(400, "model not found")], [(400, "does not exist")], [(400, "invalid model")],
                [(429, "")], [(500, ""), (500, "")], [(401, "")], [(403, "Model access is disabled")],
                [(503, "upstream")], [OSError("connection refused")], [TimeoutError()],
                [(500, ""), (200, "")],
            ],
            "decision": [
                [(200, json.dumps({"model": "hab@LiquidAI/d1-2B"}))],
                [(200, json.dumps({"model": "hab@qwen3.6-35b"}))],
                [(200, "{}")],
                [(200, "")],
                [(404, "")],
                [(400, "not found")],
                [(500, ""), (500, "")],
                [OSError("down")],
            ],
        }
        probe_gold = {}
        for kind, cases in probe_cases.items():
            out = []
            for case in cases:
                script[:] = list(case)
                fn = pl._chat_probe_status if kind == "chat" else pl._decision_probe_status
                out.append({"script": [c if not isinstance(c, Exception) else {"error": type(c).__name__}
                                       for c in case], "status": fn("https://unii.example/v1", "k", "hab@LiquidAI/d1-2B", 7)})
            probe_gold[kind] = out
        first_call = calls[0]
        decision_call = next(c for c in calls if c["url"].endswith("/systemone"))
        probe_gold["requests"] = {"chat": first_call, "decision": decision_call}
        pl.time.sleep = real_sleep
        (GOLD / "probe.json").write_text(json.dumps(probe_gold, indent=1, ensure_ascii=False) + "\n")

        # ── gold: mirror blocks — registry.build_mirror_blocks on the same proposed list ──
        import modelupdater.registry as reg

        mirror_blocks, mirror_lines = reg.build_mirror_blocks(live_policy, proposed, models_json["providers"])
        pipeline["default"]["mirrors"] = {
            "blocks": {name: {"key": mb["key"], "entries": mb["entries"]} for name, mb in mirror_blocks.items()},
            "lines": mirror_lines,
        }

        # ── gold: fleet-alias refresh — sources.refresh_fleet_alias behind the scripted urlopen ──
        alias_sleeps: list[float] = []
        src.http_get_json = real_http_get  # back to the engine's own http_get_json (it uses urlopen below)
        src.time.sleep = lambda sec: alias_sleeps.append(sec)
        urllib.request.urlopen = fake_urlopen
        alias_cases = {
            "fresh": [({"data": [{"id": "hab@a", "days_since_seen": 0}]}, 200)],
            "stale_then_fresh": [({"data": [{"id": "hab@a", "days_since_seen": 11}]}, 200),
                                 ({"data": [{"id": "hab@a", "days_since_seen": 1}]}, 200),
                                 ({"data": [{"id": "hab@a", "days_since_seen": 0}]}, 200)],
            "still_stale": [({"data": [{"id": "hab@a", "days_since_seen": 11}]}, 200)] * 3,
            "http_404": [("", 404)],
            "no_days_field": [({"data": [{"id": "hab@a"}]}, 200)],
            "bare_list": [([{"id": "hab@a", "days_since_seen": 0}], 200)],
        }
        alias_gold = {}
        for label, steps in alias_cases.items():
            script[:] = [(status, json.dumps(body)) for body, status in steps]
            alias_sleeps.clear()
            calls.clear()
            try:
                note = src.refresh_fleet_alias({"url": "https://unii.example/v1/"}, {}, "hab", wait_schedule=(6, 10))
            except SystemExit as e:
                note = f"SystemExit:{e.code}"
            alias_gold[label] = {"note": note, "sleeps": list(alias_sleeps), "urls": [c["url"] for c in calls]}
        urllib.request.urlopen = real_urlopen
        src.http_get_json = frozen_http
        src.time.sleep = real_sleep
        (GOLD / "alias.json").write_text(json.dumps(alias_gold, indent=1, ensure_ascii=False) + "\n")

        # ── gold: exclude import — excludes.merge_excludes (union-only) on a sample policy ──
        import modelupdater.excludes as exc

        def sample_adopt():
            return {
                "opencode": {"exclude": ["beam-free", "deepseek-v4-flash-free",
                                         {"id": "flint-40b-free", "reason": "L1 403", "date": "2026-10-23", "source": "recheck"}]},
                "tu": {"exclude": []},
                "kilo": {"exclude": [{"id": "xingchen-agi/xing4.0-29b-a4b:free", "reason": "alt", "source": "recheck-2"}]},
            }

        exclude_cases = {
            "mixed": ({}, [
                {"adopt_entry": "opencode", "id": "beam-free", "reason": "L1 auth-fail", "date": "2026-10-21", "source": "recheck-20261021"},
                {"adopt_entry": "opencode", "id": "flint-40b-free", "reason": "L1 403 still", "date": "2026-12-01", "source": "recheck-2"},
                {"adopt_entry": "opencode", "id": "muse-spark-free", "reason": "new"},
                {"adopt_entry": "nope", "id": "orphan", "reason": "unknown entry"},
                {"adopt_entry": "kilo", "id": "xingchen-agi/xing4.0-29b-a4b:free", "reason": "alt", "source": "recheck-2"},
            ]),
            "scoped_tu": ({"tu"}, [
                {"adopt_entry": "opencode", "id": "beam-free", "reason": "x", "source": "r"},
                {"adopt_entry": "tu", "id": "tu-gone", "reason": "dead", "source": "r"},
            ]),
        }
        exclude_gold = {}
        for label, (scope, proposal) in exclude_cases.items():
            adopt_cfg = sample_adopt()
            before = copy.deepcopy(adopt_cfg)
            notes, changed = exc.merge_excludes(adopt_cfg, proposal, scope or None)
            exclude_gold[label] = {"notes": notes, "changed": changed, "adopt": before, "adopt_after": adopt_cfg}
        (GOLD / "excludes.json").write_text(json.dumps(exclude_gold, indent=1, ensure_ascii=False) + "\n")

        (FIXTURES / "current-blocks.json").write_text(
            json.dumps({name: models_json["providers"].get(name, {}) for name in live_policy.get("mirrorBlocks", {})}, indent=1, ensure_ascii=False) + "\n")
        (FIXTURES / "current-unii.json").write_text(json.dumps(current_list, indent=1, ensure_ascii=False) + "\n")
        (GOLD / "pipeline.json").write_text(json.dumps(pipeline, indent=1, ensure_ascii=False) + "\n")

    print(f"fixtures: {FIXTURES}")
    print(f"gold:     {GOLD}")
    for name, g in gold.items():
        print(f"  {name:18s} entries={len(g['entries']):3d} malformed={g['malformed']}")
    print("errors:", json.dumps(errors, ensure_ascii=False))
    if pipeline:
        d, a = pipeline["default"], pipeline["alt"]
        print(f"pipeline default: proposed={len(d['proposed'])} trace={len(d['trace'])} stale={len(d['stale'])} "
              f"inert={len(d['inert'])} plan add={len(d['plan']['add'])} remove={len(d['plan']['remove'])} "
              f"change={len(d['plan']['change'])} keep={len(d['plan']['keep'])}")
        print(f"pipeline alt:     proposed={len(a['proposed'])} trace={len(a['trace'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
