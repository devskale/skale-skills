# Hacker News lesen für TTS

Quelle: `fetch-url "https://news.ycombinator.com/"` liefert die HN-Frontseite als Text.

Was das LLM mit dem Rohtext macht:

1. **Liest** alle Stories, Titel, Scores, Kommentaranzahl.
2. **Ordnet** nach Relevanz (nicht nach Position auf der Seite).
3. **Gruppiert** thematisch (z. B. KI, Sicherheit, Hardware, Web).
4. **Schreibt** eine Einleitung und einen Abschluss für das Radio-Format.
5. **Produziert** Text in der gewählten Länge (kurz / mittel / lang).

Kein Regex, kein Clustering, kein hardcoded Sortieren. Das LLM entscheidet alles.

Beispiel-Aufruf:

```bash
fetch-url "https://news.ycombinator.com/" | tts-prep --lang de --length mittel --speak
```
