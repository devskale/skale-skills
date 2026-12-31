# Video Transcript Downloader — Options & Troubleshooting

## Options

| Flag | Default | Description |
|------|---------|-------------|
| `--url` | required | Video URL |
| `--list` | — | Transcribe all `## Picks` from a `youtube` list (`./lists/<name>.md` or path) |
| `--lang` | `en` | Subtitle language |
| `--timestamps` | off | Include `[MM:SS]` per line (overrides `--sections`) |
| `--sections` | off | Split body by chapters (`### MM:SS Title` + TOC) |
| `--keep-brackets` | off | Keep `[Music]`, `[Applause]`, etc. |
| `--no-file` | off | Print transcript to stdout instead of saving |
| `--transcript-dir` | `.` | Output directory for transcripts |
| `--output-dir` | `~/Downloads` | Output directory for video/audio/subtitles |
| `--limit` | `1` | Max results for `search` or `--list` |
| `--force` | off | Re-fetch even when transcript already exists |
| `--cookies` | off | Browser cookies for age-restricted videos (`'chrome:Profile 2'` or `false`) |
| `--` | — | Pass remaining arguments verbatim to `yt-dlp` |

## Age-Restricted Profile Selection

Not every signed-in Chrome profile passes YouTube's age gate — age verification is attached to the Google account, not the browser install. Probe profiles:

```bash
for p in "Default" "Profile 1" "Profile 2" "Profile 5"; do
  yt-dlp --cookies-from-browser "chrome:$p" --skip-download --write-auto-subs --sub-lang en \
    -o "/tmp/probe_$p" 'https://www.youtube.com/watch?v=VIDEO_ID' 2>&1 | grep -q 'Sign in' \
    && echo "$p: ✗ age gate" || echo "$p: ✓ works"
done
```

## HTTP 429 on Translated Captions

For non-English videos, original-language captions download reliably while translated captions (`--lang en`/`de` on a Spanish-original video) frequently hit HTTP 429 (YouTube rate limiting; PO-token providers do not help). Check available original tracks with `yt-dlp --list-subs` and request the original language.

## Troubleshooting

| Issue | Fix |
|-------|-----|
| Missing `yt-dlp` | `bash install.sh` (or `brew install yt-dlp`) |
| Missing `ffmpeg` | `brew install ffmpeg` / `sudo apt install ffmpeg` |
| No subtitles found | Try another `--lang` or check `yt-dlp --list-subs` |
| JS challenge failure | Append `-- --remote-components ejs:github` |
