---
name: pdf2mark
description: Bash skill — run `pdf2mark <file.pdf>` in your shell (not an MCP tool). Convert PDFs to clean Markdown — local extraction, cloud-OCR fallback for scans. Use when the user wants a PDF as Markdown.
license: MIT
disable-model-invocation: true
compatibility: "Python 3.9+ (lightweight pdfplumber locally, zero local OCR); remote llamaparse OCR fallback needs network + token"
metadata:
  version: "1.8.0"
---

# Skill: pdf2mark

```bash
pdf2mark document.pdf          # That's it.
```

Converts PDFs to Markdown. **Light work local, OCR remote:** `auto` (default) converts text layers locally with **`pdfplumber`** — headings, tables, two-column pages, joined paragraphs (no ML/OCR runtime, offline, zero upload, no 10 MB cap); for scans (no text layer) it **falls back to remote `llamaparse` OCR** (`credgoo FETCH_URL_BEARER`). Use `--method local` to forbid any upload.

**Default output:** `md/<name>.pdf.md` next to the PDF — `pdf2mark abd.pdf` writes `./md/abd.pdf.md` (the `md/` dir is created).

## Keep it simple

| ✗ Don't | ✓ Do |
|---------|------|
| `pdf2mark doc.pdf --out doc.md -v 2>&1` | `pdf2mark doc.pdf` |
| `pdf2mark scan.pdf --method llamaparse --tier fast --language de -v` | `pdf2mark scan.pdf` |

## Usage

```bash
pdf2mark document.pdf            # → ./md/document.pdf.md (local, offline)
pdf2mark document.pdf --method local      # strictly local (never uploads, never OCRs)
pdf2mark scan.pdf --method llamaparse     # remote cloud OCR (scans; tables or formulas the local run got wrong)
pdf2mark doc.pdf --out doc.md             # explicit output file
pdf2mark doc.pdf --stdout                 # markdown to stdout instead of a file
pdf2mark doc.pdf --force                  # bypass cache — re-convert
```

## Cache (instant second read)

Big PDFs (100 pages ≈ minutes server-side) are cached by content hash in
`~/.cache/pdf2mark/` — the **second** `pdf2mark doc.pdf` returns in
milliseconds with identical output. Async job ids are kept too: a re-run
**while a job is still running** (or <2h after it finished) re-attaches to it
instead of re-uploading. `--force` bypasses both; `PDF2MD_CACHE` overrides
the directory. Follow-up questions about the same PDF never re-convert.

**Lange OCR-Jobs warten jetzt durch:** sobald der Job seine Seitenzahl meldet,
hebt pdf2mark das Poll-Budget auf pages×10 s + 120 s an (real gemessen:
2.7–9 s/Seite) und zeigt eine grobe ETA — ein 222-Seiten-Scan stirbt nicht
mehr an der statischen 600s-Grenze. Sollte das Budget dennoch reißen:
**einfach denselben Befehl erneut laufen lassen** — er re-attacht an den
laufenden Job.

Full options (llamaparse tiers, OCR language, timeout), size limits, error codes, credentials and the raw endpoint: **[references/api.md](references/api.md)**.

## Install

Ships in the **skale-skills** pi package. For a global `pdf2mark` shell command, run the installer from **this skill's own directory**:

```bash
./install.sh        # → creates ~/.local/bin/pdf2mark (uv auto-installed)
```

**Other agents (zcode, etc.):** symlink this directory into the agent's skills dir — it reads the same `SKILL.md`:

```bash
ln -s "$(pwd)" ~/.zcode/skills/pdf2mark   # agent-neutral: any skills dir works
```

## Update

```bash
pdf2mark --update       # git pull + uv sync
pdf2mark --selfcheck    # version + last update
```

Auto-updates in background every 7 days.
