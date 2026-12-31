---
name: tts-prep
metadata:
  version: "0.2.0"
description: "Turn Hacker News, an article or a researched topic (web + YouTube) into a script written for the ear and speak it with the local TTS rig. Use when the user wants news or a deep-dive read aloud, or a text prepared for text-to-speech."
---

# TTS Prep — Texte fürs Ohr schreiben und vorlesen

Reine Anleitung: Es gibt **keinen Befehl `tts-prep`**. Du liest, ordnest und schreibst selbst (kein Regex, kein Clustering), gesprochen wird mit `~/code/sttts/bin/speak.sh`.

## Ablauf

1. **Quelle holen**
   ```bash
   fetch-url "https://news.ycombinator.com/"      # News
   web-search "<thema>"; youtube "<thema>"        # Recherche, Quellen dann mit fetch-url / vtd lesen
   ```
2. **Ordnen** — entscheide, was wichtig ist, und gruppiere nach Themen. HN: [references/hn.md](references/hn.md).
3. **Schreiben** — Regeln in [references/tts-friendly.md](references/tts-friendly.md) (kurze Sätze, Zahlen ausgeschrieben, keine URLs), Aufbau in [references/structure.md](references/structure.md). Länge: kurz 1–2 Min, mittel 3–5 Min (Standard), lang 8–12 Min, Serie = mehrere Teile, jeder für sich verständlich. Rechne mit rund 130 Wörtern pro Minute.
4. **Speichern und zeigen** — Text in eine Datei schreiben, z. B. `hn-2026-01-31.txt`.
5. **Sprechen**, wenn gewünscht:
   ```bash
   ~/code/sttts/bin/speak.sh -s -l German < text.txt              # live, Stimme sohee
   ~/code/sttts/bin/speak.sh -s -l English -v dylan < text.txt    # Englisch
   ~/code/sttts/bin/speak.sh -l German -o folge1.wav < text.txt   # nur Datei
   ```

## Modelle & Stimmen

- **hab@qwen3-tts-customvoice** (Standard): sohee (DE), dylan (EN), vivian, serena, ono_anna, aiden, eric, ryan, uncle_fu, default. Live-Streaming, braucht Token.
- **tu@voxtral-4b-tts**: de_female, de_male (+ 18 weitere, 9 Sprachen). Gepuffert, braucht Token.
- **edge-tts** (lokal, kein Token): de-DE-TanjaNeural, de-DE-ChristophNeural + hunderte mehr. Gepuffert (MP3), `--rate +20%` für Tempo.

Sprache explizit setzen (`-l German` / `-l English`), sonst rät Qwen3-TTS (Auto) und liegt bei gemischtem Text daneben.

## Gotchas

- `speak.sh` fehlt auf dem Rechner? Text abliefern und das sagen, nicht so tun, als wäre gesprochen worden.
- `kokoro` ist tot (TU, abgeschaltet 2026-11-24). TU-Default ist jetzt `voxtral-4b-tts`.
- Stimmen live prüfen: `GET https://uniinfer.skale.dev/v1/audio/voices`.

## References

- [references/tts-models.md](references/tts-models.md) — hab/tu Modelle, Stimmen, Streaming vs. gepuffert.
- [references/structure.md](references/structure.md) — Radioartikel, YouTube-Artikel, Serie: wie man Texte für TTS strukturiert.
- [references/hn.md](references/hn.md) — Hacker News lesen via fetch-url, was das LLM mit dem Rohtext macht.
