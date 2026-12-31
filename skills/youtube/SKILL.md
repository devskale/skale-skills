---
name: youtube
description: Search YouTube for long, recent, well-watched content and curate ranked lists you can refine and transcribe. Use when the user wants to find videos or build a watch list.
license: MIT
compatibility: "Network (Invidious, anonymous; yt-dlp as optional fallback)"
metadata:
  version: "2.4.0"
---

# YouTube Search + Curation

```bash
youtube "system design interviews"            # → saves ./lists/system-design-interviews.md
youtube "rl lectures" --captions --num 8      # only videos WITH transcripts
youtube "rust async" --preset fresh           # ranking preset
youtube "query" --anonymous                   # anonymous or nothing
youtube "query" --stdout                      # print only (don't save list)
```

Finds fresh, long, deep content, ranks it, and **saves a living `.md` list you curate**.
When the Picks are right: `vtd transcript --list <name>` transcribes them all →
[vtd skill](../video-transcript-downloader/SKILL.md).

**Anonymous first:** searches go through public **Invidious** instances. Only when none answers does
**`yt-dlp`** take over, with a note on stderr: then YouTube sees the user's IP and the query.
**User wants anonymity → always pass `--anonymous`**: it never contacts YouTube and fails instead.

## Install & Health

```bash
./install.sh                    # → ~/.local/bin/youtube (symlink only)
youtube hosts [--probe]         # Invidious instance health + latency
youtube --update | --selfcheck | --discover
```

## Search → List & Filters

```bash
youtube "<query>" [filters]      # saves ./lists/<slug>.md (or --save <name>)
```

| Flag | Default | What |
|---|---|---|
| `--num N` / `--pool N` | 8 / 30 | picks surfaced / candidates fetched+ranked |
| `--preset` | deep | `deep` · `trending` · `fresh` |
| `--rank X` | — | print only, sorted by `date` · `views` · `relevance` · `rating` (Invidious); no default filters |
| `--fresh SPEC` | 18m | max age: `3m` `1y` `2w` `14d` `all` |
| `--min-views N` | 1000 | view floor |
| `--min-duration` / `--max-duration` / `--any-length` | 1200 / — / off | seconds (`--any-length` includes shorts) |
| `--captions` | off | only videos with subtitles (`--backend ytdlp`: automatic ones count) |
| `--channel NAME\|UCID` / `--exclude-channel X` | — | scope or drop channel (repeatable) |
| `--region CC` / `--no-favs` | — / off | locale (Invidious only) / disable favourite-channel boost |
| `--anonymous` / `--backend X` | auto | anonymous only / `auto` (Invidious → yt-dlp), `ytdlp`, `invidious` |

## Refine, Channels & Playlists

**Lists are never rewritten:** the same search (or playlist import) again keeps the file and adds unknown
videos under `## New candidates <date>`. Move the good ones to `## Picks`; `vtd` transcribes only those.

Edit `./lists/<name>.md` directly to promote/drop; use CLI for bulk ops:

```bash
youtube exclude --channel "Name" --list <name>
youtube dedup --list <name>
youtube expand --like <url> | --channel <name> | --more "<q>" [search flags] [--list <name>]
youtube channel --block "Spam" | --fav "Two Minute Papers" | --list   # ~/.config/youtube-skill/channels.md
youtube playlist-import "https://www.youtube.com/playlist?list=PL…" [--save name]
```

## Gotchas

- **Never anonymous:** `playlist-import` and every transcript talk to YouTube directly ([references/privacy.md](references/privacy.md)).
- **First search is slow** (~15 s): it looks for working instances, later ones take a few seconds.
- **Age-restricted videos** (`🔒 age-restricted`) need `vtd … --cookies` (account-specific; ask the user which profile).
- **Fewer picks than `--num`?** Deep filters are strict — widen with `--fresh all`, `--any-length`, lower `--min-views`, larger `--pool`, or (not anonymous) `--backend ytdlp`.
- **Invidious leaks:** date/duration filters are re-checked client-side; `expand --like` resolves the creator's channel when `/videos/{id}` is blocked.
- Watch links are always `youtube.com/watch?v=ID` (ready for `vtd`).

## References

- [references/curation.md](references/curation.md) — section semantics, tag vocabulary, full refine loop. **Read when** curating a list.
- [references/privacy.md](references/privacy.md) — privacy matrix (`yt-dlp` vs Invidious vs cookies), proxy/Tor notes. **Read when** privacy matters.
