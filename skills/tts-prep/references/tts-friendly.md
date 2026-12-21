# Texte für TTS trimmen — Schreiben fürs Ohr, nicht fürs Auge

Quellen: moknah.io (8 Tipps), opentexttospeech.com (Skript-Guide). Das LLM wendet diese Regeln an, wenn es den Text für TTS aufbereitet.

## Die 8 Regeln (kurz)

1. **Kurze Sätze** — max. ~20 Wörter, ein Gedanke pro Satz. Lange verschachtelte Sätze verwirren KI-Stimmen bei Pausen und Betonung.
2. **So schreiben, wie man spricht** — einfache, vertraute Wörter. Keine langen Aufzählungen in einem Satz.
3. **Zahlen und Symbole ausschreiben** — „fünfundvierzig Euro" statt „45 €", „zum Beispiel" statt „z. B.", „drei Viertel" statt „3/4", „10 bis 15 Minuten" statt „10-15 Min."
4. **Zeichensetzung steuert Rhythmus** — Komma = kurzer Atemzug, Punkt = längere Pause. Jeder Satz endet mit Satzzeichen. Absätze geben der Stimme natürliche Neuanfänge.
5. **Aussprache klären** — Fremde Namen, Markennamen, seltene Begriffe so schreiben, wie sie klingen sollen. Akronyme: buchstabiert mit Leerzeichen („E U") oder zusammengeschrieben als Wort („NASA").
6. **Passende Stimme** — ruhig für Erklärungen/Sachtexte, lebendig für Geschichten/Werbung.
7. **Laut vorlesen prüfen** — wo du selbst stolperst, stolpert auch die Stimme. Formulierung korrigieren, nicht mit Stimmeinstellungen retten.
8. **Erst kurze Passage testen** — vor der ganzen Serie ein kurzes Stück mit mehreren Stimmen/Tempi probieren.

## Was rausfliegt (nie vorlesen)

- URLs, Zeitstempel, Kanalnamen
- „Like and subscribe", „Glocke drücken"
- Emojis, Sonderzeichen, Aufzählungszeichen als „Punkt eins, Punkt zwei"
- Roh-HTML, Markdown-Syntax (#, *, `)

## Struktur für TTS

```
[Einleitung]      — 1–2 Sätze, was kommt, Stimmung setzen
[Hauptteil]       — kurze Sätze, natürliche Übergänge, thematisch gruppiert
[Abschluss]       — 1 Satz Ausblick oder Abschied
```

Bei Serien: jeder Teil einzeln speakbar (eigene Einleitung + Abschluss), am Ende Hinweis auf nächsten Teil.

## Länge als Orientierung (für das LLM, kein hartes Limit)

| Länge | Ca. Dauer | Wortzahl (DE) |
|-------|-----------|---------------|
| kurz  | 1–2 Min   | 150–250       |
| mittel| 3–5 Min   | 400–700       |
| lang  | 8–12 Min  | 1000–1600     |

## Checkliste vor dem Sprechen

- [ ] Jeder Satz endet mit Satzzeichen
- [ ] Keine URLs, Emojis, Sonderzeichen
- [ ] Zahlen und Abkürzungen ausgeschrieben
- [ ] Namen und Akronyme lautschriftlich geklärt
- [ ] Kurze Sätze, ein Gedanke pro Satz
- [ ] Erst kurze Passage getestet
