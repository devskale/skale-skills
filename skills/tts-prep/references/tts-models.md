# TTS Modelle: hab vs tu vs edge-tts

Drei Optionen, je nachdem was verfügbar sein soll:

| Modell | Stimme | Streaming | Bemerkung |
|--------|--------|-----------|-----------|
| `hab@qwen3-tts-customvoice` | sohee (DE Default), dylan, vivian, serena, ono_anna, aiden, eric, ryan, uncle_fu, default | ✅ live (~0.1s First-Byte) | DGX vLLM-Omni, Standard, braucht Token |
| `tu@voxtral-4b-tts` | de_female, de_male + 18 weitere (9 Sprachen) | ❌ gepuffert (~1.5–12s) | TU Aqueduct, Alternative, braucht Token |
| `edge-tts` (lokal) | de-DE-TanjaNeural, de-DE-ChristophNeural + hunderte mehr | ❌ gepuffert (MP3) | Microsoft Edge TTS, **kein Token**, lokal, `--rate` für Tempo |

## CLI: speak.sh (hab / tu)

```bash
~/code/sttts/bin/speak.sh "Text"                    # Default: sohee, Deutsch
~/code/sttts/bin/speak.sh -v dylan "Hello"          # andere Stimme
~/code/sttts/bin/speak.sh -l English "Text"         # Sprache
~/code/sttts/bin/speak.sh -i "ruhig, sachlich" "Text" # Stil/Emotion
~/code/sttts/bin/speak.sh -s "Text"                 # LIVE-Streaming (Ton sofort)
~/code/sttts/bin/speak.sh -o out.wav "Text"         # nur speichern
echo "Text" | ~/code/sttts/bin/speak.sh             # stdin
```

Env: `SPEAK_URL`, `SPEAK_MODEL`, `SPEAK_TOKEN`, `SPEAK_VOICE`, `SPEAK_LANG`, `SPEAK_STYLE`.
Token kommt automatisch aus `~/.pi/agent/auth.json` (unii-Key).

## CLI: edge-tts (lokal, kein Token)

```bash
edge-tts --list-voices                                              # alle Stimmen
edge-tts --voice de-DE-TanjaNeural --text "Hallo Welt" --write-media out.mp3
edge-tts --voice de-DE-TanjaNeural --rate +20% --text "Schneller" --write-media out.mp3
edge-playback --voice de-DE-TanjaNeural --text "Sofort spielen"   # braucht mpv
```

Gotchas:
- Streaming nur über `hab@`. `tu@` und `edge-tts` puffern komplett.
- Sprache explizit setzen (`--lang de` / `--lang en`), sonst rät Qwen3-TTS (Auto).
- `kokoro` ist tot (TU, abgeschaltet 2026-11-24). TU-Default: `voxtral-4b-tts`.
- Stimmen live (hab/tu): `GET https://uniinfer.skale.dev/v1/audio/voices`.
- JSON-Bodies nie per String-Interpolation bauen (Umlaute!).

## API direkt (hab/tu)

```bash
# Gepuffert
curl -s -X POST https://uniinfer.skale.dev/v1/audio/speech \
  -H "Authorization: Bearer $UNII_KEY" \
  -d '{"model":"hab@qwen3-tts-customvoice","input":"Hallo","voice":"sohee",
       "language":"German","response_format":"wav"}' -o out.wav

# Live-Streaming
curl -sN -X POST https://uniinfer.skale.dev/v1/audio/speech \
  -H "Authorization: Bearer $UNII_KEY" \
  -d '{"model":"hab@qwen3-tts-customvoice","input":"…","voice":"sohee",
       "stream":true,"stream_format":"audio"}' | ffplay -autoexit -loglevel error -
```
