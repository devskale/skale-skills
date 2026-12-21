# Struktur: Radioartikel, YouTube-Artikel, Serie für TTS

Wie man Texte für TTS aufbereitet, damit sie gut klingen — gelesen vom LLM, gesprochen vom Modell.

## Radioartikel (Nachrichten, z. B. HN Daily)

```
[Einleitung]      — 1–2 Sätze, was heute kommt, Stimmung setzen
[Hauptteil]       — 3–5 Themen, jeder: was passiert ist, warum es wichtig ist
                  — LLM ordnet nach Relevanz, nicht nach Position im Quelltext
[Abschluss]       — 1 Satz Ausblick oder Abschied
```

Regeln:
- Keine Aufzählungszeichen vorlesen ("Punkt eins, Punkt zwei") — natürliche Übergänge schreiben.
- Zahlen und Symbole ausschreiben oder weglassen, die beim Vorlesen stören.
- Kurze Sätze. Atempausen durch Satzbau, nicht durch Markup.

## YouTube-Artikel (Thema recherchiert, z. B. Relativitätstheorie)

```
[Einleitung]      — Was das Thema ist, warum es schwer ist, was wir klären
[Kernidee]        — Die eine zentrale Aussage in 2–3 Sätzen
[Erklärung]       — Schritt für Schritt, Analogien, keine Formeln vorlesen
[Beispiel]        — Ein konkretes Beispiel aus dem Alltag
[Fazit]           — Was man mitnehmen kann, wo es weitergeht
```

Regeln:
- Keine URLs vorlesen.
- Keine Zeitstempel, keine Kanalnamen, keine "like and subscribe"-Floskeln.
- Komplexe Begriffe beim ersten Mal erklären.

## Serie (mehrere Teile)

```
Teil 1: [Titel]   — Einleitung + Grundlagen
Teil 2: [Titel]   — Vertiefung, baut auf Teil 1 auf
Teil 3: [Titel]   — Anwendung / Ausblick
```

Regeln:
- Jeder Teil ist einzeln speakbar (selbstständige Einleitung + Abschluss).
- Am Ende jedes Teils: kurzer Hinweis auf den nächsten Teil.
- LLM entscheidet, wie viele Teile sinnvoll sind (nicht hardcoded).

## Längen

| Länge | Ca. Dauer | Wortzahl (DE) | Wann |
|-------|-----------|---------------|------|
| kurz  | 1–2 Min   | 150–250       | Schnell-Update, 1–2 Themen |
| mittel| 3–5 Min   | 400–700       | HN Daily, 3–5 Themen |
| lang  | 8–12 Min  | 1000–1600     | Deep-Dive, Thema recherchiert |
| serie | 3–6 Teile | je Teil wie oben | Schweres Thema, aufgesplittet |

Wortzahl ist eine Orientierung für das LLM, kein hartes Limit.
