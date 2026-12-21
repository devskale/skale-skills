---
name: tts-prep
metadata:
  version: "0.1.0"
description: "Read Hacker News or research a heavy topic (web + YouTube), structure it for TTS, and speak it via hab/tu models. Use when you want news or a deep-dive read aloud — no regex, no hardcoded clustering, the LLM does all ordering and writing."
---

# TTS Prep — News & Deep-Dive für TTS aufbereiten und sprechen

Liest Hacker News oder recherchiert ein schweres Thema (Web + YouTube), strukturiert den Inhalt textuell für Text-to-Speech und spricht es über `~/code/sttts/bin/speak.sh` (hab@ Qwen3-TTS live-streaming oder tu@ Voxtral gepuffert).

**Alles macht das LLM.** Kein Regex, kein Clustering, kein hardcoded Sortieren. Das LLM entscheidet, was wichtig ist, wie es ordnet und wie es den Text schreibt.

## Quick Start

```bash
# 1) HN Daily lesen, ordnen, vorlesen (Deutsch, hab, live)
fetch-url "https://news.ycombinator.com/" | tts-prep --lang de --speak

# 2) Nur Text erzeugen (Review), nicht sprechen
fetch-url "https://news.ycombinator.com/" | tts-prep --lang de

# 3) Schweres Thema recherchieren + aufbereiten + sprechen
tts-prep --topic "Relativitätstheorie" --lang de --speak --length lang
```

## Workflow

1. **Quelle holen** — `fetch-url "https://news.ycombinator.com/"` für HN, oder `web-search "<thema>"` + `youtube "<thema>"` für Recherche.
2. **LLM liest und ordnet** — Das LLM bekommt den Rohtext, entscheidet welche Stories/Themen relevant sind, gruppiert sie thematisch und schreibt eine Einleitung.
3. **TTS-freundlich trimmen** — Das LLM schreibt den Text nach den Regeln in [references/tts-friendly.md](references/tts-friendly.md): kurze Sätze (~20 Wörter), Zahlen/Symbole ausgeschrieben, Zeichensetzung steuert Pausen, keine URLs/Emojis/Sonderzeichen, Namen und Akronyme lautschriftlich geklärt.
4. **Struktur wählen** — `--length kurz` (1–2 Min), `mittel` (3–5 Min), `lang` (8–12 Min), oder `serie` (mehrere Teile, jeder einzeln speakbar).
5. **TTS** -- `speak.sh` mit `hab@qwen3-tts-customvoice` (live, ~0.1s First-Byte) oder `tu@voxtral-4b-tts` (gepuffert, 9 Sprachen).

## Befehle

| Befehl | Was |
|--------|-----|
| `tts-prep --lang de --speak` | HN Daily auf Deutsch vorlesen |
| `tts-prep --lang en --speak --voice dylan` | HN Daily auf Englisch |
| `tts-prep --topic "Relativitätstheorie" --length lang --speak` | Thema recherchieren, lang aufbereiten, sprechen |
| `tts-prep --topic "KI" --length serie --speak` | Serie: mehrere Teile, jeder einzeln speakbar |

## Modelle & Stimmen

- **hab@qwen3-tts-customvoice** (Standard): sohee (DE), dylan (EN), vivian, serena, ono_anna, aiden, eric, ryan, uncle_fu, default. Live-Streaming, braucht Token.
- **tu@voxtral-4b-tts**: de_female, de_male (+ 18 weitere, 9 Sprachen). Gepuffert, braucht Token.
- **edge-tts** (lokal, kein Token): de-DE-TanjaNeural, de-DE-ChristophNeural + hunderte mehr. Gepuffert (MP3), `--rate +20%` für Tempo.

Sprache explizit setzen (`--lang de` / `--lang en`), sonst rät Qwen3-TTS (Auto) und liegt bei gemischtem Text daneben.

## Gotchas

- Kein Regex, kein Clustering im Skill — das LLM übernimmt Ordnung und Struktur.
- `kokoro` ist tot (TU, abgeschaltet 2026-11-24). TU-Default ist jetzt `voxtral-4b-tts`.
- Stimmen live prüfen: `GET https://uniinfer.skale.dev/v1/audio/voices`.

## References

- [references/tts-models.md](references/tts-models.md) — hab/tu Modelle, Stimmen, Streaming vs. gepuffert.
- [references/structure.md](references/structure.md) — Radioartikel, YouTube-Artikel, Serie: wie man Texte für TTS strukturiert.
- [references/hn.md](references/hn.md) — Hacker News lesen via fetch-url, was das LLM mit dem Rohtext macht.
