---
name: youtube
description: Search YouTube for long, recent, well-watched content and curate ranked lists you can refine and transcribe. Use when the user wants to find videos or build a watch list.
license: MIT
compatibility: "Network (yt-dlp default; Invidious fallback/anonymous opt-in)"
metadata:
  version: "2.3.1"
---

# YouTube Search + Curation

```bash
youtube "system design interviews"            # → saves ./lists/system-design-interviews.md
youtube "rl lectures" --captions --num 8      # only videos WITH transcripts
youtube "rust async" --preset fresh           # ranking preset
youtube "query" --stdout                      # print only (don't save list)
```

Finds fresh, long, deep content, ranks it, and **saves a living `.md` list you curate**.
When the Picks are right: `vtd transcript --list <name>` transcribes them all →
[vtd skill](../video-transcript-downloader/SKILL.md).

**Default backend (`auto`):** uses **`yt-dlp`** when installed (reliable, fast; your IP
queries YouTube) and falls back to **Invidious** (also used automatically for `--channel`
or when `YOUTUBE_HOSTS` is set). Pass `--backend invidious` for anonymous search.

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
| `--preset` | deep | `deep` · `trending` · `fresh` (`--rank` disables deep mode) |
| `--fresh SPEC` | 18m | max age: `3m` `1y` `2w` `14d` `all` |
| `--min-views N` | 1000 | view floor |
| `--min-duration` / `--max-duration` / `--any-length` | 1200 / — / off | seconds (`--any-length` includes shorts) |
| `--captions` | off | only videos with subtitles |
| `--channel NAME\|UCID` / `--exclude-channel X` | — | scope or drop channel (repeatable) |
| `--region CC` / `--no-favs` | — / off | locale / disable favourite-channel boost |
| `--backend X` | auto | `auto` (yt-dlp → Invidious), `ytdlp`, or `invidious` |

## Refine, Channels & Playlists

Edit `./lists/<name>.md` directly to promote/drop; use CLI for bulk ops:

```bash
youtube exclude --channel "Name" --list <name>
youtube dedup --list <name>
youtube expand --like <url> | --channel <name> | --more "<q>" [--list <name>]
youtube channel --block "Spam" | --fav "Two Minute Papers" | --list   # ~/.config/youtube-skill/channels.md
youtube playlist-import "https://www.youtube.com/playlist?list=PL…" [--save name]
```

## Gotchas

- **Privacy:** `yt-dlp` (default) queries YouTube from your IP; use `--backend invidious` for anonymous queries via public instances ([references/privacy.md](references/privacy.md)).
- **Age-restricted videos** (`🔒 age-restricted`) need `vtd … --cookies` (account-specific; ask the user which profile).
- **Fewer picks than `--num`?** Deep filters are strict — widen with `--fresh all`, `--any-length`, lower `--min-views`, or larger `--pool`.
- **Invidious leaks:** date/duration filters are re-checked client-side; `expand --like` resolves the creator's channel when `/videos/{id}` is blocked.
- Watch links are always `youtube.com/watch?v=ID` (ready for `vtd`).

## References

- [references/curation.md](references/curation.md) — section semantics, tag vocabulary, full refine loop. **Read when** curating a list.
- [references/privacy.md](references/privacy.md) — privacy matrix (`yt-dlp` vs Invidious vs cookies), proxy/Tor notes. **Read when** privacy matters.
