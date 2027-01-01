# Architecture review log — visualize

Dauerhafte Spur der Architektur-Reviews (Kandidaten, Entscheidungen, Verworfenenes).
Der HTML-Report (before/after-Diagramme) lebt auf throway (~4h); diese Datei ist
die Wahrheit, die überlebt. Neue Reviews oben anfügen.

## Review 2026-12-30 (SOTA pass 1.17.0: skin.html CSS fixes, open --shared, X-Throway-Write, gate --json)

- **Fixed `templates/skin.html`:** `body[data-skin="terminal"] body` never matched (a `<body>` cannot be inside `<body>`, so terminal flavor never received monospace typography); removed dead `--cat-2:#7c3aed00` in blueprint; added `@media (prefers-reduced-motion:reduce)`.
- **Closed Review 2026-12-11 #3 cleanly:** `share --update` prints `page: <dirurl>/<slug>.html` on stderr (keeping stdout `$dirurl` frozen), and `visualize open --shared <file>` opens the pinned shared throway URL directly.
- **Write-protected throway dirs:** `VISUALIZE_THROWAY_WRITE` now sends `X-Throway-Write` header on `share` and `comments --resolve` (never `?write=` in query strings).
- **Agent ergonomics & hygiene:** `visualize gate --json <file>` emits structured per-gate JSON; removed duplicate broken JS `import(` regex in `validate`.

## Review 2026-12-21 (Launcher: `--update` gegen den Hintergrund-Auto-Update, Ziel skale.dev)

**Ausgangslage:** `visualize --update` scheiterte neun Tage lang an „Cannot fast-forward to
multiple branches“. Der Auto-Update lief bei abgelaufenem Stempel im Hintergrund, `--update`
startete parallel einen zweiten Pull: zwei Fetches schrieben dieselbe `FETCH_HEAD`.

| # | Kandidat | Empfehlung | Status |
|---|----------|-----------|--------|
| 1 | Hintergrund- und Vordergrund-Pull serialisieren (Lock, Warten) | Robust, aber Mechanik für einen Fall | verworfen |
| 2 | Bei explizitem `--update`/`--self-update` den Hintergrund-Lauf auslassen | Eine Zeile; der Vordergrund-Pull stempelt selbst | **umgesetzt** |
| 3 | Ziel `lubu.skale.dev` behalten | Sauberer Host, aber Doku und Nutzer-Default sagen `skale.dev/throway` | verworfen (`VISUALIZE_THROWAY` bleibt) |

**Folgen:** Die `--update`-Checks im Test laufen gegen einen lokalen Bare-Mirror (kein GitHub
nötig), ein Git-Shim zählt die Pulls. Offen fürs Render-Gate (throway 1.71.0): Sobald es
scharf geschaltet wird, muss der Share zum Show-Dir mit Token werden, sonst ist ein geteiltes
Dir „retained“ und nicht mehr editierbar.

## Review 2026-12-11 (Liefer-Default: throway, kommentierbar)

**Ausgangslage:** Der Workflow sagte „open it and give the URL“ und führte den Kommentar-Loop
als opt-in. Erste Seite durch die Fabrik (npng): geteilt war sie, aber `open` zeigte die lokale
Kopie ohne Layer, und die gedruckte URL war der Verzeichniseintrag (JSON), nicht die Seite.

| # | Kandidat | Empfehlung | Status |
|---|----------|-----------|--------|
| 1 | throway als Standard-Ziel, `share --update --comments` als Standard-Lieferung | Top | ✅ festgeschrieben (1.16.0, Nutzervorgabe) |
| 2 | „Gedruckte URL = Verzeichniseintrag, Seite = `<dir>/<file>`“ und „`open` öffnet lokal“ dokumentieren | Top | ✅ dokumentiert (output.md → Defaults) |
| 3 | Launcher: `share --update` gibt die Seiten-URL mit aus; `open` öffnet die geteilte Seite, wenn die Datei im Ledger steht | Worth exploring | offen (Launcher-Verhalten → braucht Integrationstest) |

### Entscheidungen

- **Standard statt Opt-in:** skale.dev/throway und das Kommentar-Layer sind der Default,
  „unless mandated otherwise“ (Nutzer, 2026-12-11). Opt-out bleibt: die Seite darf das Gerät
  nicht verlassen, oder der Nutzer will nur lokal — dann `visualize open`.
- **Nur dokumentiert, Launcher nicht angefasst:** die beiden Fallen stehen in output.md;
  Drucken und Öffnen verhalten sich wie bisher.

### Verworfen

- **Kommentar-Loop als Opt-in belassen** — verworfen: Nutzervorgabe.

### Beobachtet, nicht entschieden

- Safe Browsing (Chrome) zeigte am 11.12.2026 die rote Warnung für `skale.dev` (Marker im
  Transparency Report für die Apex-Domain und `/throway/`, nicht für `www.skale.dev`). Der
  Default bleibt; solange das steht, kann ein Viewer die geteilte Seite nicht öffnen.

## Review 2026-10-15 (Gate-Integrität — jscheck)

**Ausgangslage:** jscheck hatte zwei Definitionen von „Script-Block" (Syntax-Pass
`<script[[:space:]]*>`, TDZ-Pass `<script[^>]*>`) — jedes attributierte Tag wurde still
übersprungen, inkl. `type="module"` im eigenen mermaid-Template. Und: jscheck lief als
stiller Anhang in validate, ein JS-Fehler hieß im gate „validate: FAIL".

| # | Kandidat | Empfehlung | Status |
|---|----------|-----------|--------|
| 1 | Eine Extraktion (`scripts/jscheck.py`) für beide Pässe | Top | ✅ gebaut (1.13.1) |
| 2 | jscheck als eigener gate-Zweig mit eigenem Label; validate entkoppelt | Top | ✅ gebaut |
| 3 | TDZ scope-bewusst (Brace-Tiefe statt Textposition) | Worth exploring | ✅ gebaut |

### Entscheidungen

- **validate = nur die One-File-Regel** (das dokumentierte Contract), jscheck = eigenes
  Gate. Grund: Label-Integrität — ein als „validate" gemeldeter JS-Fehler sucht der
  Agent als Dependency-Problem.
- **Nebenbefund beim Entkoppeln:** `[ $? -ne 0 ] && exit 1` in validate liefert auf dem
  Erfolgspfad Status 1 (der Test selbst schlägt fehl) — jahrelang maskierte der
  jscheck-Anhang ihn auf 0. Jetzt explizites `if`.
- **TDZ bleibt Heuristik, dokumentiert:** Brace-Tiefe; klammungslose Arrow-Callbacks
  (`setTimeout(() => el.text())`) bleiben falsch-positiv. stdlib reicht, kein Parser.

### Verworfen

- **Voller JS-Scope-Parser für TDZ** — Aufwand/Nutzen: die Tiefen-Heuristik deckt die
  beobachteten Muster (Funktionskörper, geklammerte Callbacks).

## Review 2026-10-06 (improve-codebase-architecture skill)

**Ausgangslage:** visualize 1.11.0 — drei share-Modi mit drei Upload-Pfaden, zwei
lint-Engines (inline ~100 Zeilen im Launcher, divergierend von der API), Gates als
verstreute Einzelbefehle.

### Kandidaten und Endstand

| # | Kandidat | Empfehlung | Status |
|---|----------|-----------|--------|
| 1 | Zwei lint-Engines → eine (API-first, offline Hardban-Subset) | Top, mit #2 als ein Zug | ✅ gebaut (1.12.0, `b244e9a`) |
| 2 | `slop_client.py` als Seam (API-Vertrag, Auth, Exit-Codes 0/1/3 an einem Ort) | Top, mit #1 | ✅ gebaut (1.12.0) |
| 3 | Pin-Ledger: realpath → URL, Re-share = PUT in place | Worth exploring | ✅ gebaut (1.12.1, `004105d`) |
| 4 | `visualize gate` — alle Gates parallel hinter einem Command | Speculative | ✅ gebaut (1.13.0, `ebe815b`) |

### Entscheidungen (die Begründungen, die mit dem throway-Report verbrannt wären)

- **Reihenfolge 1+2 vor 3+4:** erst die eine Wahrheit über slop (zwei Engines sind
  ein Divergenz-Risiko bei jedem Detektor-Fix), dann die Interfaces. Der Nutzer
  grillte 9 Fragen und wählte 1+2 als einen Zug.
- **Kandidat 3 fast verworfen:** ursprünglich als „slug per default" entworfen —
  verworfen wegen Kollisionen (zwei Projekte, gleicher Dateiname → gleiche /d/-URL
  überschreibt sich). Nutzer-Entscheidung: random per default, pin macht die URL
  stabil, `--update` bleibt die explizite slug-Wahl. Fakt, das es ermöglichte:
  throway single uploads sind PUT-editable (verifiziert).
- **Kandidat 4 als Speculative eingestuft, dann doch gebaut:** der Wert ist nicht
  die Parallelität (300ms slop-API dominiert), sondern dass der Agent sich EINEN
  Command merkt statt vier. Vergessene Gates waren das beobachtete Versagen.
- **Deletion test:** Launcher fiel 644 → ~585 Zeilen trotz zwei neuen Features.

### Verworfen

- **Nested-cards-Detektor** (DOM-Heuristik ohne Browser): braucht DOM-Bau, std-lib
  html.parser reicht nicht für verschachtelte Karten-Semantik. Offen im slop-Repo.
- **`gate` in share integrieren statt eigenem Command:** share bleibt URL-first
  (slop nach Upload als letztes Netz), gate ist der Agent-Einstieg — zwei Caller,
  zwei Contracte.

## Review <datum> — <skill>

(Vorlage: Ausgangslage, Kandidaten-Tabelle mit Empfehlung+Status, Entscheidungen
mit Begründung, Verworfenenes mit Grund.)

## Comments: make or buy (moved from output.md, 2027-01)

**Make or buy (2026-12).** Checked before building on: the battle-hardened open-source
modules are text/image annotation frameworks — Hypothesis (BSD, text, own server + accounts),
Annotator.js (MIT/GPL, text selections), Recogito/Annotorious (BSD, text/images). The one
matching product, Annotate.js (MIT: pin, rectangle, hover-plus, text-quote re-anchoring), is
young (first release 2026-06, ~77 stars, single author) and syncs only through its own
review-server protocol or a send-only JSON POST — not through `{target, text, author, status}`.
Hence a ~750-line own layer fitted to the contract; the proven *ideas* are adopted (W3C
selectors, quote as fallback signal, graceful orphans). Revisit the buy option when Annotate.js
grows a pluggable storage adapter or throway an anchor field.

**2027-01:** the client has moved into throway for good; the store adds it to shared pages itself.
`scripts/inject_comments.py` is gone, and store rules are read at runtime instead of copied here.
