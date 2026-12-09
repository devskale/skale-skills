# model-updater — pi-nativer Modell-Katalog mit Feature-Parität zum Python-Updater

**Status:** S0–S10 erledigt · gepusht `8f6bad9` + Doku-Nachtrag, Paket synchron, auf diesem Mac aktiv · 2026-12-07 · liegt in `extensions/` und fährt damit im
skale-skills-Paket (`package.json` → `pi.extensions: ["./extensions/*.ts"]`).

## 0. Entscheidungen (User, 2026-12-07)

- modelupdater (Python, pis) **bleibt, wie er ist** — kein Umbau, keine gemeinsam genutzten Dateien.
- Parallel entsteht hier der pi-native Pfad: pi hält die kuratierte Modellliste selbst frisch.
- **Feature-Parität** mit dem jetzigen Updater: jede Quelle, jeder Adopt-Filter, Keep-Pins,
  Probe, Mirrors, Classifier, Plan/Explain/Exclude-Import. Das Config-Vokabular ist dasselbe,
  damit die heutige `config.json` (abzüglich der Registry-Schlüssel) unverändert lädt.
- Ziel-Provider `unii-live` **neben** dem statischen Block `unii` in `models.json`; Modell-Ids
  bleiben `tu@…` — der spätere Umstieg ist ein Präfixwechsel.
- **Opt-in:** ohne Config-Datei registriert die Extension nichts, lädt kein Netz, schreibt nichts.

## 1. Ziel und Nicht-Ziele

**Ziel:** derselbe Output wie der Python-Updater — dieselben Modelle, dieselben Felder,
denselben Adoption-Trace — nur dass pi das Ergebnis selbst besitzt (Provider-Registrierung +
`models-store.json`) statt dass ein Generator `models.json` umschreibt.

**Keine Parität (mit Grund):**

| Python-Updater | Hier nicht, weil |
|---|---|
| Schreibt `~/.pi/agent/models.json` + Backups | pi besitzt den Store; `models.json` bleibt unangetastet |
| `--delete-all` / `--select` (Checklist) |*pi*-Seite: `enabledModels` in settings; eine Multi-Select-UI gäbe es nur über `ui.custom` — Entscheidung offen (§7) |
| Cron/Deploy der Datei auf Hosts | entfällt — jeder Host synct selbst |

## 2. Befunde, auf denen der Plan steht

Verifiziert am installierten pi 1.8.0, hermetisch in S0 gemessen (Log §8):

1. **`pi update --models` lädt keine Extensions** (`dist/package-manager-cli.js:560`: Runtime ohne
   Extension-Runtime; 0 Aufrufe in S0). Die Extension springt an, sobald pi das ändert.
2. **Print-Mode (`pi -p`) und `pi --list-models` sind Restore-Pfade**: kein Netz.
3. **Headless-Auslöser ist ein Extension-Befehl**: `pi -p "/model-sync"` führt
   `ctx.modelRegistry.refresh({providers, allowNetwork: true, force: true})` aus und persistiert.
4. **`pi.modelRegistry` existiert in der Factory nicht** (gebunden bei `agent-session.js:3123`).
   Commands/Events bekommen eine Fassade: `refresh`, `getAll`, `getAvailable`, `find`,
   `getProviderAuth`, `getApiKeyForProvider`, `registerProvider` — kein `getModels`, kein
   `setRuntimeApiKey`. Credential-Reuse: `getApiKeyForProvider("unii")` → erneute
   `registerProvider(id, { apiKey })` (nur im Speicher).
5. **`refreshModels(context)`** (Legacy-Form): `stored`, `publish()`, `allowNetwork`, `force`,
   `signal`, `credential.key`; Rückgabe ersetzt die Live-Liste; `registerProvider()` löst sofort
   `refresh({allowNetwork: false})` aus. Store-Eintrag je Provider `{models, checkedAt, …}`.
6. **Mapping-Referenz** wird 1:1 portiert: `pipeline.py` (`to_pi_model`, `is_free`, `is_paid`,
   `matches_access`, `is_decision_model`, `modalities_in`, `_exclude_hits`, FILTER_STEPS,
   `build_adopted`, `preserve_curated`, `probe_liveness`, `stale_warnings`, `inert_excludes`,
   `diff_report`, `explain_model`), `sources.py` (fünf Adapter, `normalize_entry`, `_cost_of`,
   `refresh_fleet_alias`), `registry.py` (`build_mirror_blocks`, `_reject_constant`).
7. **Eine kaputte Extension-Datei legt pi nicht lahm** (laut gemeldet, rc unverändert).

## 3. Paritätsmatrix

| Python-Updater | Extension | Schritt |
|---|---|---|
| Quellen `proxy` (unii `/v1/models`), `kilo`, `pollinations`, `models-dev`, `openai-list`; `catalogFile`; verschachtelte Proxy-Form | Adapter 1:1 portiert, Gold aus Pythons `parse_*` | S2 |
| `normalize_entry` (`_cost_of`, Access-Ableitung, `type`-Default), kaputte Einträge gezählt | portiert | S2 |
| Filterkette in fester Reihenfolge: exclude (Muster/Evidenz), match, decision, onlyTypes, minContext, maxCost, requireToolCall, access | portiert, Adoption-Trace als Daten | S3 |
| `keep`-Pins (Ids ohne Katalogeintrag aus dem aktuellen Block) | aus der vorherigen Store-Liste | S3 |
| `inputModalities`, `requireListed`, `mirrorOf` | portiert | S3 |
| `to_pi_model` (Defaults 131072/32768, `compat.maxTokensField`, `capabilities`-Ride-along, `type`) | portiert | S3 |
| `preserve_curated` (name, compat, thinkingLevelMap, description) | aus der vorherigen Store-Liste; pollinations-Ausnahme bleibt | S3 |
| Plan: add/remove/change/keep, Drop-Gruppen, Stale-Warnungen (≥ 7 d), inerte Excludes, Smoke-Hinweis, `--json` | `/model-sync plan` (Trockenlauf), `/model-sync --json` | S3, S7 |
| `--explain <id>` | `/model-sync explain <id>` | S3, S7 |
| `--only`, `--access` | Befehlsargumente | S7 |
| Probe: Chat (`max_tokens: 1`) und System-One (Reroute-Check), ein Retry, dead/flaky/`degraded`, `probeSource/Timeout/Delay/Sample` | portiert, `fetch` injiziert, Sleep/Uhr injiziert | S5 |
| `refreshAlias` (SWR-Seam `GET /models/{alias}`, Warteplan 6/10 s) | portiert | S6 |
| Mirrors: `fromPrefix` (z. B. `tu`), `decision: "only"` + `key: "classifiers"` | zusätzliche registrierte Provider; Classifier-Modelle über `classifiers` (System-One, Port der pis-Extension `decision-classifier.ts`) | S6 |
| Unadoptierte Präfixe bleiben (Default), `--prune` | Modelle der vorherigen Liste ohne Adopt-Regel bleiben, außer `prune: true` | S4 |
| `--import-excludes` (Proposal → Evidenz-Objekte, union-only, Trockenlauf-Default) | `/model-sync import-excludes <pfad>` schreibt `model-updater.json` | S7 |
| Schreib-Gate (`--write --yes`), NaN/Infinity-Abweisung | `/model-sync apply` ist der explizite Schritt; `_reject_constant` vor `publish` | S4, S7 |
| 83 Tests | TS-Tests mit Fixtures + Gold **aus dem Python-Engine** (Parität per Konstruktion) | S2–S6 |

## 4. Design

| Datei | Rolle |
|---|---|
| `extensions/lib/model-updater-core.ts` | importfrei: Config (Vokabular von modelupdater), Filterkette + Trace, `buildAdopted`, `toPiModel`, Plan/Diff/Explain/Stale/Inert |
| `extensions/lib/model-updater-sources.ts` | importfrei: die fünf Adapter, `normalizeEntry`, `extractOpenaiListBody`, `flattenNestedProxy`, `aliasNeedsRefresh` |
| `extensions/lib/model-updater-refresh.ts` | importfrei: `createRefreshModels(deps)` — Zustandsmaschine, Keep/Prune, Curated, NaN-Abweisung, Probe-Aufruf |
| `extensions/lib/model-updater-classifier.ts` | importfrei: System-One-Dialekt (Port von `decision-classifier.ts`) |
| `extensions/model-updater.ts` | Verdrahtung: Config lesen, Credential-Reuse, Provider + Mirrors registrieren, `/model-sync` |
| `tests/model-updater/` | `test.sh`, `fixtures/` (rohe Kataloge + Config), `gold/` (Python-Output), `harness/` |

Die Lib-Module importieren einander nicht (Repo-Regel: importfrei für node-Typ-Strip, und
`tsconfig` erlaubt keine `.ts`-Imports) — **die Verdrahtung komponiert**, Tests komponieren per
Dependency Injection. Config: `<agent-dir>/model-updater.json` — hier nur mit Platzhaltern:

```json
{
  "targetProvider": { "id": "unii-live", "name": "unii (live)",
                      "baseUrl": "https://<gateway>/v1", "authHeader": true, "piAuth": "unii" },
  "defaultAccess": "free",
  "refreshMinutes": 240,
  "sources":  { "unii": { "type": "proxy", "url": "https://<gateway>/v1", "piAuth": "unii" },
                "kilo": { "type": "kilo", "url": "https://api.kilo.ai/api/gateway/models" },
                "pollinations": { "type": "pollinations", "url": "https://gen.pollinations.ai/models" } },
  "adopt":        { "… identisch zur heutigen config.json …" },
  "mirrorBlocks": { "… identisch …" }
}
```

`refreshModels(context)` als Zustandsmaschine:

1. `previous = context.stored?.models ?? []` (← „current block" für Keep-Pins und Curated-Felder)
2. `!context.allowNetwork || signal.aborted` → `previous` zurückgeben, nie werfen
3. `!context.force` und `checkedAt` jünger als `refreshMinutes` → `previous`
4. Quellen laut `adopt` laden (Alias-Refresh wo `refreshAlias`), normalisieren, kaputte zählen
5. `buildAdopted` + Curated + Probe (`probe: true`), `_reject_constant`
6. `context.publish({ persist: { models, checkedAt } })`, Liste zurückgeben
7. Fehler in 4 → werfen (pi behält die vorherige Liste; `/model-sync` meldet ihn)

**Auslöser:**

| Auslöser | Netz | Rolle |
|---|---|---|
| `registerProvider()`, `--list-models`, `pi -p "…"` | nein | Restore aus dem Store |
| Session-Start interaktiv/RPC (pi selbst) | ja, TTL | Alltag; Messung der Reihenfolge in S7 |
| `/model-sync [plan\|apply\|explain …]` | ja, `force` | in der Session |
| `pi -p "/model-sync apply" --no-session` | ja, `force` | headless, Cron, jeder Host — das CLI-Äquivalent zu `pi update --models` |

`--dry` (oder `--dry-run`) macht aus `apply` den Plan: alles wird gerechnet, nichts geschrieben — für die
Finger, die `apply` zuerst getippt haben. Ein `import-excludes --dry` schreibt ebenfalls nie.

## 5. Schritte

Jeder Schritt hat eine Sonde; angehakt erst, wenn sie grün ist.

- [x] **S0 — Baseline hermetisch beweisen** · `tests/model-updater/harness/probe-extension.ts` +
  Suite-Gerüst; Temp-Agent-Dir, Probe-Provider loggt jeden `refreshModels`-Aufruf.
  Sonde: `bash tests/model-updater/test.sh` → PASS 11/11 (Log §8).

- [x] **S1 — Gerüst, opt-in, Config im modelupdater-Vokabular** · `lib/model-updater-core.ts`
  (Config-Typen + `parseConfig` + `loadConfig`, streng: unbekannte Schlüssel und fehlende Pflicht-
  felder sind Fehler mit Datei- und Feldname), `extensions/model-updater.ts` (liest Config, ohne
  Config nichts; mit Config Provider mit Restore-Only-Refresh), Suite-Eintrag in AGENTS.md.
  Sonde: `bash scripts/lint.sh` grün · `bash scripts/check.sh` grün · Suite: ohne Config unsichtbar
  (`pi --list-models`, stderr frei von `model-updater`), kaputte Config laut gemeldet, pi läuft
  weiter · **Parität:** die heutige `config.json` minus `targetModelsJson`/`targetPiProvider`/
  `$schema` plus `targetProvider` lädt fehlerfrei.

- [x] **S2 — Quellen (Adapter + Normalize), Gold aus Python** · Fixtures: je ein rohes Sample
  (Proxy `/v1/models`, Kilo, Pollinations, models.dev, OpenAI-Liste, verschachtelte Proxy-Datei,
  je mit kaputten Einträgen), Gold: `parse_*`/`normalize_entry`-Output der Python-Funktionen.
  Sonde: Suite S2 PASS — TS-Ausgabe deep-equal zum Python-Gold.

- [x] **S3 — Pipeline (Filterkette, Keep, Curated, Mapping, Plan)** · Fixtures: Katalog-Sample +
  die echten Adopt-Regeln; Gold: `build_adopted`-Output (Ids **und** Modell-Objekte) und
  Trace-Records der Python-Engine. `explainModel` gibt dieselben ✓/✗-Zeilen wie `--explain`.
  Sonde: Suite S3 PASS — deep-equal.

- [x] **S4 — Refresh-Zustandsmaschine + Registry-Semantik** · Fake-`context`, injizierter Katalog-
  Loader: Offline → previous; TTL; `force`; Netzfehler wirft und lässt den Store unberührt;
  Keep-Pins aus `previous`; unadoptete bleiben / `prune`; NaN wird abgewiesen (nichts persistiert).
  Sonde: Suite S4 PASS.

- [x] **S5 — Probe** · injiziertes `fetch` + injizierte Uhr/Sleep: Chat 200 → ok; 404/400-mit-Muster
  → dead; 429/5xx/Timeout → flaky + `degraded`; ein Retry; System-One ok/dead/rerouted;
  `probeSample` kappt; Decision-Modelle nie über `/chat/completions`.
  Sonde: Suite S5 PASS.

- [x] **S6 — Alias-Refresh, Mirrors, Classifier** · `aliasNeedsRefresh` + Warteplan (Uhr injiziert);
  `buildMirrorBlocks` portiert; Classifier-Modelle als `type: "classifier"` + System-One-`classify`.
  Sonde: Suite S6 PASS (Mirror-Gold aus Python).

- [x] **S7 — Verdrahtung + `/model-sync`** · Credential-Reuse (`getApiKeyForProvider`) und
  Reihenfolge messen; `plan | apply | explain <id> | import-excludes <pfad> [--only] [--access]`;
  `--json`; Smoke-Hinweis; Nan-Abweisung vor `publish`; Fehler laut.
  Sonde: Suite S7 (Fake-`pi`) PASS · Temp-Agent-Dir mit Config + Dummy-Quelle:
  `pi -ne -e ./extensions/model-updater.ts -p "/model-sync apply"` schreibt den Store ·
  `plan` ändert nichts.

- [x] **S8 — Integration gegen das echte `ModelRuntime`, offline** · drei lokale Static-Server
  (Proxy, Kilo, Pollinations), Store/Config unter `$(mktemp -d)`; Katalog ändert sich → Liste folgt.
  Sonde: Suite S8 PASS ohne Netz.

- [x] **S9 — Live-Parität gegen das echte Gateway** (`LIVE_OK=1`, sonst WARN) · Config beim User
  (außerhalb des Repos); im selben Moment Python-Trockenlauf und `/model-sync plan --json` →
  Diff der Pläne (Erwartung: identisch); ein Chat-Roundtrip mit einem freien Modell.
  Sonde: Diff leer · Chat antwortet · Store hat `unii-live`.

- [x] **S10 — Ship + Abschluss** · *(lokal committet: `e8d88be` auf `main`, 31 Dateien, Fast-Gate grün; offen: Push + `pi update` nach User-Go, Upstream-Issue, Retro)* · `uv run index-skills.py` ✓ · `bash scripts/check.sh --full` ✓ ·
  Commit via `git commit -F <datei>`, nur eigene Pfade · Push · `pi update git:github.com/devskale/skale-skills`
  · `bash scripts/extension-drift.sh` · Lektionen nach CODING_RULES/docs · dieser Plan schrumpft
  auf die Doku · Upstream: Issue „`pi update --models` lädt keine Extensions" prüfen/anlegen.

## 6. Test-Strategie — vier Schichten

| Schicht | Womit | Netz | Beweis |
|---|---|---|---|
| Unit (Libs) | `node:assert`, Typ-Strip, Fixtures + Gold **aus der Python-Engine** | nein | Parität per Konstruktion |
| Integration | echtes `ModelRuntime` (Exporte des installierten pi), Temp-Store, lokale Static-Server | nein | persist/restore, Ersetzen der Live-Liste, Fehlerpfade |
| Baseline | echte `pi`-CLI mit `PI_CODING_AGENT_DIR=$(mktemp -d)` | nein | welche Auslöser Extension-Provider erreichen (INFO, kein FAIL) |
| Live (opt-in) | echtes Gateway, Python-Trockenlauf daneben | ja | Ende-zu-Ende-Parität; WARN ohne `LIVE_OK=1` |

Regeln: `$(mktemp -d)`, kein `ok` ohne `then/else`, keine Annahme über Drittanbieter-Inhalte,
 pi-Verhalten wird protokolliert, nicht als unser Code assertiert.

- **Bewusste Abweichung von der Python-Engine (2026-12-09):** ein vorheriger Name, der nur die bare id
  ist (der Fallback von `to_pi_model`), gilt hier nicht als kuratiert — der Katalog-Name bekommt seine
  Chance (`isFallbackName`, auch für Mirror-Blöcke). Python friert den Fallback ein (`preserve_curated`
  kopiert `name` bedingungslos): live trugen 9 von 51 Modellen die Id als Anzeigename, z. B.
  `opencode@subq-savant-1.4-free` statt „SubQ Savant 1.4 Free". Dieselbe Ein-Zeilen-Regel in
  `pipeline.py` (`preserve_curated`) würde es dem alten Tool gleich tun — **nicht angefasst** (User:
  Updater bleibt, wie er ist; Vorschlag liegt bereit).

## 7. Offene Entscheidungen

- **Push + `pi update`:** erledigt am 2026-12-07 nach User-Go (`git push --dry-run` zuerst):
  `1a132c5..8f6bad9`, Paketkopie `1a132c5 → 8f6bad9`, alle sieben Dateien identisch.
- **Aktivierung auf diesem Mac:** der skale-skills-Eintrag in `settings.json` führt eine
  **Whitelist** für `extensions` — `pi update` synchronisiert Dateien, nicht die Liste. Ohne den
  Eintrag war die Extension geladen = nein, und `pi -p "/model-sync plan"` geriet an das Modell
  (Timeout). Eintrag `extensions/model-updater.ts` ergänzt (Backup
  `settings.json.bak-pre-model-updater-20261207-213157`). Regel steht jetzt in
  `docs/installation.md`.
- **Upstream:** das Issue existiert bereits — earendil-works/pi#12248 („`pi update --models` skips
  providers that built-in extensions …", am 17.11.2026 als Duplikat geschlossen). Kein neues Issue.

- `--select`-Parität: `ui.custom`-Checklist bauen oder bei pi-`enabledModels` lassen? (offen)
- **Korrektur 2026-12-07:** die Behauptung „`unii/tu@deepseek-v4-flash-284b` steht in `enabledModels`"
  war falsch — die Id stand nur in `modelThinkingLevels` (Eintrag entfernt, Backup
  `settings.json.bak-pre-thinkinglevels-…`); **kein** `enabledModels`-Eintrag verweist auf ein
  ungeladenes Modell (auch die drei `anthropic/…` nicht: die laden aus dem pi.dev-Store, meine
  Prüfung sah nur `models.json`).
- Mirror-Provider in der Parallel-Phase: **entschieden** — der Modell-Spiegel läuft live als
  `tu-live` (eigener Name, eigene Credential `piAuth: "tu"`, TU-Endpunkt, 5 Modelle mit den kuratierten
  Fakten). Der Classifier-Spiegel bleibt aus: `unii-decision` + `decision-classifier.ts` stellen
  `hab@LiquidAI/d1-2B` bereits — ein zweiter Provider desselben Modells wäre nur Rauschen. Mit dem
  Umstieg entfallen die statischen Blöcke, dann heißen die Spiegel `tu`/`unii-decision`.
- Headless-Cron (`pi -p "/model-sync apply"`): **entschieden** — der dokumentierte Weg, bis
  `pi update --models` Extensions lädt (Ausgabe: Menschliches auf stderr, `--json` auf stdout).

## 8. Log

_(datierte Ergebnisse der Sonden, neueste zuerst)_

**2026-12-09 — Validierung beider Tools (User-Wunsch):** **Altes:** 83/83 Tests grün; Schreibpfad auf
einer Kopie von `models.json` vollständig (46 → 50, +8 −4 ~1, Mirrors `tu` 5→5, `unii-decision` 1→1,
Backup) — das echte File unberührt; die zwei bekannten NameError-Pfade bleiben (Entscheidung).
**Neues:** `plan --json` live; Objekt-Parität Feld für Feld gegen den Python-Endstand: eine
Abweichung — eingefrorener Fallback-Name (s. §6) → behoben (`isFallbackName`, Suite 53/53). Id-Mengen
in derselben Minute: Python 51 = Store 51, identisch. **Nebenbefund:** der Store war um 12:04:56 von
einer laufenden pi-Session aufgefrischt worden (vier pi-Prozesse, TTL-Pfad) — der automatische
Session-Start-Refresh funktioniert damit auch interaktiv, bisher einzige offene Messung.

**2026-12-07 — „fix all":** fünf vorbestehend rote Suiten grün, jeweils an der Ursache (Commits
`48d92d1`/`3e28bef`, gepusht, Paket `3e28bef`): `d2` 101 → 99 Zeilen (Absatz umgebrochen, Inhalt
gleich); `skillbert` verschluckte `except OSError` beim Sandbox-Aufräumen → `FileNotFoundError` ist
der loud-ok-Fall, jeder andere `OSError` landet in `notices`; `link-agents` zählte hartkodiert 13 —
jetzt wie das Skript `skills/<name>/SKILL.md`; `web-search` [11] erwartete „gleich diesem Checkout" —
Vertrag ist „erstes existierendes Probe-Ziel" (pi hält seine eigene Paketkopie); `check.sh --full`
 überspringt untracked Suite-Verzeichnisse (WIP anderer Sessions) mit WARN statt FAIL. Modell-Spiegel
`tu-live` live (eigene Credential je Mirror: `apiKeyEnv`/`existingApiKeyFrom`/`piAuth`); Probe
live: 82 s, 5 ok / 0 dead / 3 flaky-degraded; `unii-live` 50 Modelle. **Volle Regression auf
`3e28bef`: RESULT: PASS, exit 0** — 28 Suiten ok, drei ehrliche WARNs (`rodney`, `surf`: Live-Browser
ohne `LIVE_OK=1`; `tts-prep`: untracked WIP). Erstmals seit Wochen ist `check.sh --full` wieder grün.

**2026-12-07 — S10 Ship:** `git push --dry-run` sauber (Fast-Forward, Pre-Push-Ladder grün), dann
`1a132c5..8f6bad9` gepusht, `pi update` (Paketkopie auf `8f6bad9`, 7/7 Dateien identisch), Aktivierung
über die Package-Whitelist (siehe §7), `pi --list-models unii-live/` ohne `-e` → 49 Modelle,
`pi -p "/model-sync plan"` ohne `-e` → 2 s, Plan auf stderr. Dazu `--dry` (User-Wunsch):
`/model-sync apply --dry` rechnet alles, schreibt nichts — live gezeigt am neuen
`kilo@google/gemma-4-31b-it:free` (49 → 50, Store-`checkedAt` unverändert). Zwei Regeln aus der
Session in den Docs verankert (Print-Mode-Output, Whitelist-Gotcha); `--only` nimmt jetzt Komma
**und** Leerzeichen. Fünf vorbestehend rote Suiten (s. o.) bleiben eigene Themen.

**2026-12-07 — S10 (teilweise): Commit `e8d88be`** auf `main` (31 Dateien, nur eigene Pfade; die
untracked Dateien anderer Sessions — `SKILL-NAMES.md`, `docs/dynamic-toggling.md`,
`docs/firecrawl-local.md`, `extensions/xmodel.ts.bak`, `skills/tts-prep/`, `tests/tts-prep/` —
bleiben liegen). Fast-Gate grün, keine Attributions-Zeilen. **Volle Regression: 5 rote Suiten, keine
davon von dieser Änderung** — auf einem sauberen `HEAD`-Worktree (1a132c5, vor dem Commit) equally
rot: `d2` („SKILL.md under 100 lines", 101 Zeilen, seit 3bf359f), `loud-failures`
(`skills/skillbert/…/groups.py:94` schluckt `except OSError`), `link-agents` (2 Asserts), `web-search`
(„fallback probe failed", live); `tts-prep` ist untracked WIP einer anderen Session. `model-updater`
grün. Diese gehören in eigene Commits/Kanban-Issues, nicht in diesen.

**2026-12-07 — S9 Live-Parität (echtes Gateway, echtes Agent-Dir):** `/model-sync plan --json` und der
Python-Trockenlauf aus derselben Minute sind **identisch**: current 46 → proposed 49, +7 −4 ~1 =42,
gleiche Add-/Remove-/Change-Listen, 838 „not adopted" auf beiden Seiten. Voraussetzung war
`seedFrom: "unii"`: ein frischer Provider kennt die Keep-Pins und kuratierten Felder des statischen
Blocks nicht — mit dem Seed dient der `models.json`-Block als „previous", solange der Store leer ist
(erste Plan == Python-Plan). `apply` → Store hält genau die 49 erwarteten Ids; der zweite Plan zeigt
49 → 49 ohne Änderung; ein Chat-Roundtrip über `unii-live/tu@qwen-3.8-27b` antwortet (rc 0, stderr
sauber). Nebenbefund: `unii/tu@deepseek-v4-flash-284b` steht noch in `enabledModels`, ist upstream
tot („Unknown public model") — und `tu@deepseek-v4-flash-284b` taucht in keinem Block mehr auf.
Nicht live gelaufen: `apply --probe` (Minuten, Sleeps) — der Pfad ist gegen Python-Gold getestet.

**2026-12-07 — S7/S8 Verdrahtung + Integration (Suite 48/48):** echtes pi, headless, lokaler
Static-Katalog: `plan` schreibt nichts; `plan --json` geht auf stdout; `apply` lässt pi den Store
schreiben; `--list-models` stellt offline her; `explain` zeigt den Filter-Trace;
`import-excludes` ist Trockenlauf bis `--write` (mit `.bak`); eine Katalogänderung kommt an
(`+ tu@late`, neues Exclude nimmt `tu@alpha` raus); eine tote Quelle scheitert laut mit exit 1 und
lässt den Store unberührt; der Schlüssel erscheint in keiner Ausgabe. Mirrors über echtes pi:
`tu-live` (Präfix gestrippt, eigener Provider), `dec-live` (Decision-Modell als pi-Classifier mit
`typesafe-system-one`, nie im Chat-Block). **Befund:** Im Print-Mode leitet pi alles, was eine
Extension auf stdout schreibt, auf seinen stderr um — menschlicher Text geht deshalb auf fd 2,
`--json` auf fd 1 (`fs.writeSync`), damit `| jq` funktioniert. Credential-Reuse: Schlüssel einmal
aus `auth.json` lesen, nur im Speicher. Quellen laden sortiert — der erste tote benennt den Fehler.

**2026-12-07 — S6 Alias, Mirrors, Classifier (Suite +27):** `refreshFleetAlias` liefert dieselben Notizen,
Wartezeiten (6 s, 10 s) und URLs wie `refresh_fleet_alias` für sechs geskriptete Fälle; `buildMirrorBlocks`
tiefengleich mit `registry.build_mirror_blocks` (Einträge **und** Zeilen, kuratierte Namen überleben);
System-One-Dialekt portiert (bool↔noul, Usage, Fehlerpfade). Nebenbefund im Gold-Generator: der
`catalog_file`-Zweig von `load_source` ist der F821-Fehler aus dem Review — der Generator spritzt das
fehlende `load_json` für den Gold-Lauf, der Updater bleibt unangetastet.

**2026-12-07 — S5 Probe (Suite 7/7):** Statusklassifikation je geskripteter HTTP-Antwort tiefengleich mit
`_chat_probe_status`/`_decision_probe_status` (inkl. `rerouted:None`); Requests identisch (URL, Timeout,
Header, Body); im Loop: ein Retry nach 2 s, Delay nach jeder Probe, `probeSample` kappt die sortierten
ersten N, `probeSource` routet Base-URL und Key; Decision-Modelle nie über `/chat/completions`;
abgebrochenes Signal propagiert statt „timeout/error".

**2026-12-07 — S4 Refresh (Suite 13/13):** Der Hook publiziert exakt `cli.main`'s Schreibliste
(`final_models`: Auswahl + Keep-Pins + kuratierte Felder + unadoptete Präfixe, Decision-Modelle raus,
sortiert) und denselben Plan; offline/abgebrochen/frisch → vorherige Liste ohne Laden; Quellenfehler →
Reject ohne `publish`; `publish() === false` → nichts angewandt; NaN/Infinity wird mit Feldpfad
abgewiesen; `prune: true` lässt unadoptete Modelle fallen.

**2026-12-07 — S3 Pipeline-Parität (Suite 10/10):** `buildAdopted` + `preserveCurated` liefern dieselben
Modell-Objekte wie `build_adopted` (deep-equal), derselbe Trace (20 Drop-Records inkl. Detailtext),
derselbe Plan (add/remove/change/keep), dieselben Drop-Gruppen, Stale- und Inert-Zeilen und
`explain`-Zeilen für 11 Ids; Alternativ-Konfiguration deckt `mirrorOf`, `requireListed`,
`decision: "only"`. Befund: die Detailtexte tragen Python-`repr` (leeres Dict ist falsy, `1.5e-07`
statt `1.5e-7`, `0` als int, `2.0` als float) — die Libs haben dafür `pyTruthy`/`pyOr`/`dictGet`/
`pyRepr`; nicht vereinfachen, das **ist** die Parität.

**2026-12-07 — S2 Quellen-Parität (Suite 9/9):** alle sechs Lader (`proxy` inkl. `catalogFile` in der
verschachtelten Form, `kilo`, `pollinations`, `models-dev`, `openai-list`, Edge-Fälle) tiefengleich
mit `load_source`; Fehlerwortlaut identisch. Python-Eigenheiten, die die Ports bewusst mitnehmen:
`parse_pollinations_catalog` liest `context_window`, das der Feed `context_length` nennt (immer
`null` → Default 131072 — upstream reparieren, nicht hier); Kilo-Einträge ohne id werden zu `kilo@`;
`SystemExit` wird nicht eingewickelt (`FatalSourceError`).

**2026-12-07 — S1 Gerüst (Suite 19/19):** Config-Parser strikt (unbekannte Schlüssel, Reihenfolge von
`mirrorOf`, Enum-Fehler — alle mit Pfad); **die heutige `config.json` lädt unverändert** (abzüglich
`targetModelsJson`/`targetPiProvider`/`$schema`, plus `targetProvider`); ohne Config unsichtbar,
kaputte Config laut mit „nothing registered", pi läuft weiter.

**2026-12-07 — S0 Baseline (pi 1.8.0, installiert; Suite PASS 11/11, hermetisch, kein Netz):**

- `pi update --models` → „Model catalogs refreshed", rc 0, **0** Aufrufe des Extension-Providers.
- `pi --list-models probe/` auf leerem Store → 3× `refresh(allowNetwork:false)`, Store bleibt `{}`;
  auf warmem Store listet es das Modell offline, **0** Netz-Aufrufe.
- `pi -p "say ok" --model probe/x@one` → Modell wird aufgelöst, Chat scheitert am toten Port
  (erwartet), **0** Netz-Aufrufe — Print-Mode ist restore-only.
- `pi -p "/probe-sync" --no-session` → rc 0, `refresh(allowNetwork:true, force:true)`,
  `errors: []`, 1 Modell, Store geschrieben. **Das ist der headless-Auslöser.**
- Nebenbefunde: `pi.modelRegistry` ist in der Factory `undefined`; die Fassade in `ctx` hat
  `refresh`/`getAll`/`getApiKeyForProvider`, aber kein `getModels`; ein Syntax-Fehler in einer
  Extension legt pi nicht lahm (laut gemeldet, rc gleich).
- Design-Folge: Credential-Reuse über `getApiKeyForProvider` + erneute `registerProvider`, nicht
  über `setRuntimeApiKey` (gibt es auf der Fassade nicht).
