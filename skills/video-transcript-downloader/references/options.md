# Video Transcript Downloader — Options & Troubleshooting

## Options

| Flag | Default | Description |
|------|---------|-------------|
| `--url` | required | Video URL (may stand without the flag: `vtd transcript 'https://…'`) |
| `--list` | — | Transcribe all `## Picks` from a `youtube` list (`./lists/<name>.md` or path) |
| `--lang` | the video's own | Subtitle language |
| `--timestamps` | off | Include `[MM:SS]` per line (overrides `--sections`) |
| `--sections` | off | Split body by chapters (`### MM:SS Title` + TOC) |
| `--keep-brackets` | off | Keep `[Music]`, `[Applause]`, etc. |
| `--no-file` | off | Print transcript to stdout instead of saving |
| `--transcript-dir` | `./transcripts` | Output directory for transcripts (`--list` adds a folder per list) |
| `--output-dir` | `~/Downloads` | Output directory for video/audio/subtitles |
| `--limit` | `search`: 1, `--list`: all | Max videos |
| `--force` | off | Replace a transcript that already exists |
| `--transcribe` | off | No captions: send the sound to the speech server (German, English; up to about 4 h) |
| `--cookies` | off | Browser cookies for age-restricted videos (`'chrome:Profile 2'` or `false`) |
| `--query` | — | Search words (may stand without the flag) |
| `--` | — | Pass remaining arguments verbatim to `yt-dlp` |

`--flag=value` works too. A flag the command does not know, a missing value or a bad `--limit` is an error (exit 2).
Exit 1: nothing found, or at least one transcript of a batch or search failed.

`VTD_PAUSE` (seconds, default 2) sets the pause between the videos of a `--list`; the wait after a 429 is 15 times that.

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

For non-English videos, original-language captions download reliably while translated captions (`--lang en`/`de` on a Spanish-original video) frequently hit HTTP 429 (YouTube rate limiting; PO-token providers do not help). `vtd` takes the original language when `--lang` is left out; `yt-dlp --list-subs` shows all tracks.

## Troubleshooting

| Issue | Fix |
|-------|-----|
| Missing `yt-dlp` | `bash install.sh` (or `brew install yt-dlp`) |
| Missing `ffmpeg` | `brew install ffmpeg` / `sudo apt install ffmpeg` |
| No subtitles found | Try another `--lang` or check `yt-dlp --list-subs` |
| No captions at all | `--transcribe` |
| `--transcribe` needs a key | `credgoo --add ubugrill-tts <key>` or `VTD_STT_KEY`; another server: `VTD_STT_URL` (OpenAI-compatible, `verbose_json` with `words`) |
| HTTP 403 while downloading | YouTube refuses at random; `vtd` tries three times, then run it again |
| JS challenge failure | Append `-- --remote-components ejs:github` |
