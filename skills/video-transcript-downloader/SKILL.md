---
disable-model-invocation: true
name: video-transcript-downloader
description: Bash skill — download videos, audio, subtitles, or clean transcripts from YouTube and any yt-dlp-supported site. Use when asked to download a video, rip audio, or get a transcript.
license: MIT
compatibility: "Node 18+ (youtube-transcript-plus) or yt-dlp on PATH; network for downloads"
metadata:
  version: "1.5.0"
---

# Video Transcript Downloader

```bash
vtd transcript --url 'https://www.youtube.com/watch?v=...'
vtd transcript --list rust-async                # transcribe a youtube list's ## Picks
vtd search "top 3 AI videos"                    # search + auto-download transcripts
vtd download --url 'https://...' --output-dir ~/Downloads
vtd audio --url 'https://...' --output-dir ~/Downloads
vtd chapters --url 'https://...'                # fast stdout chapters (no transcript fetch)
```

Install: `bash install.sh` (Linux/macOS) or `install.bat` (Windows). Needs `node`, `yt-dlp`, `ffmpeg` (for audio).

## Transcripts

Saves `./transcripts/YYYY-MM-DD_channel_title.md` with YAML frontmatter (`title`, `date`, `id`, `url`, `language`, `uploader`, `views`, `duration`, `tags`) and **clean prose** (no timestamps). Report the saved file path when done.

- **Language:** without `--lang` the one the video is spoken in.
- **Nothing is replaced:** an existing transcript is kept (`--force` writes it anew); another language or a video of the same name gets its own file.

```bash
vtd transcript --url 'https://...' --timestamps           # [MM:SS] per line
vtd transcript --url 'https://...' --sections             # split by chapter + TOC
vtd transcript --url 'https://...' --lang en              # another language than the video's own
vtd transcript --url 'https://...' --no-file              # print to stdout
vtd transcript --url 'https://...' --transcript-dir ./t/  # custom output dir (from your directory)
```

YouTube tries `youtube-transcript-plus` first, then `yt-dlp` subtitles; non-YouTube uses `yt-dlp`.

## Videos without captions (`--transcribe`)

```bash
vtd transcript --url 'https://...' --transcribe           # also with --list and search
```

Captions come first. Only if there are none, the **sound is uploaded** to the own speech server (TinyASR, German and English, about 20 s per 10 min); the file then says `source: speech recognition`. Without the flag nothing is uploaded; names and technical terms may be misheard. Key: credgoo `ubugrill-tts`.

## Batch from a `youtube` list

```bash
vtd transcript --list rust-async [--limit 5] [--force]    # ./lists/<name>.md, or a path
```

- Transcribes **`## Picks` only** (`## Excluded` never; `## Candidates`/`## Maybe` ignored).
- Writes `./transcripts/<list-name>/<videoID>__<title>.md` + `INDEX.md` (always the whole list).
- Resumable: skips already-downloaded transcripts (with `--lang` only those in that language); one failure doesn't abort the batch (non-zero exit if any failed).
- Pauses 2 s between videos; on 429 one more try after 30 s, after three refused videos in a row it stops. Run it again later to go on.

## Age-restricted videos (`--cookies`)

> **Agent rule (hard):** before ANY invocation with `--cookies`, **ask the user which browser
> profile / account** to use — never silently run with the persisted config profile. A cookies
> download runs AS that identity (YouTube logs it on the account). An inline spec
> (`--cookies 'chrome:Profile 2'`) from the user counts as the answer.

```bash
vtd cookies set chrome "Profile 2"                        # persist in ~/.config/vtd-skill/config.json
vtd transcript --url 'https://...' --cookies              # or --cookies 'chrome:Profile 2' / false
```

## Download / Audio / Subtitles / Formats

```bash
vtd subs --url 'https://...' --lang en --output-dir ~/Downloads
vtd formats --url 'https://...'
vtd download --url 'https://...' -- --format 137+140      # pass raw args to yt-dlp after --
```

## Gotchas

- **Translated captions frequently 429** on YouTube — leave out `--lang` to get the original language.
- **Age-gate verification is per Google account**, not per Chrome install; if one profile fails, probe another ([references/options.md](references/options.md)).
- **Links with `&list=`** mean that one video; `-- --yes-playlist` downloads all of them.
- `--cookies` uses `yt-dlp` subtitles directly (`youtube-transcript-plus` cannot send cookies); combine with `-- --remote-components ejs:github` when JS challenge solving is needed.

## References

- [references/options.md](references/options.md) — full flag table, Chrome profile age-gate probe script, 429 troubleshooting. **Read when** tuning flags or debugging age-gated / rate-limited captions.
