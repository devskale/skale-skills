---
disable-model-invocation: true
name: video-transcript-downloader
description: Bash skill — download videos, audio, subtitles, or clean transcripts from YouTube and any yt-dlp-supported site. Use when asked to download a video, rip audio, or get a transcript.
license: MIT
compatibility: "Node 18+ (youtube-transcript-plus) or yt-dlp on PATH; network for downloads"
metadata:
  version: "1.3.3"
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

Default saves `./YYYY-MM-DD_title.md` with YAML frontmatter (`title`, `date`, `url`, `uploader`, `views`, `duration`) and **clean prose** (no timestamps). Report the saved file path when done.

```bash
vtd transcript --url 'https://...' --timestamps           # [MM:SS] per line
vtd transcript --url 'https://...' --sections             # split by chapter + TOC
vtd transcript --url 'https://...' --lang de              # subtitle language
vtd transcript --url 'https://...' --no-file              # print to stdout
vtd transcript --url 'https://...' --transcript-dir ./t/  # custom output dir
```

YouTube tries `youtube-transcript-plus` first, then `yt-dlp` subtitles; non-YouTube uses `yt-dlp`.

## Batch from a `youtube` list

```bash
vtd transcript --list rust-async [--limit 5] [--force]    # reads ./lists/<name>.md
```

- Transcribes **`## Picks` only** (`## Excluded` never; `## Candidates`/`## Maybe` ignored).
- Writes `./transcripts/<list-name>/<videoID>__<title>.md` + `INDEX.md`.
- Resumable: skips already-downloaded transcripts; one failure doesn't abort the batch (non-zero exit if any failed).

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

- **Translated captions frequently 429** on YouTube — request the video's original language (`yt-dlp --list-subs`).
- **Age-gate verification is per Google account**, not per Chrome install; if one profile fails, probe another ([references/options.md](references/options.md)).
- `--cookies` uses `yt-dlp` subtitles directly (`youtube-transcript-plus` cannot send cookies); combine with `-- --remote-components ejs:github` when JS challenge solving is needed.

## References

- [references/options.md](references/options.md) — full flag table, Chrome profile age-gate probe script, 429 troubleshooting. **Read when** tuning flags or debugging age-gated / rate-limited captions.
