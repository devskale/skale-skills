#!/usr/bin/env node
import { spawn } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);

function die(message, code = 1) {
  process.stderr.write(String(message).trimEnd() + "\n");
  process.exit(code);
}

function debug(message) {
  if (process.env.DEBUG || process.env.VTD_DEBUG) {
    process.stderr.write(`[DEBUG] ${message}\n`);
  }
}

// ── Cookie / browser-profile configuration ──────────────────────────
// Persisted in ~/.config/vtd-skill/config.json so age-restricted (and
// other auth-gated) YouTube videos become transcribable.
//
//   { "browser": "chrome", "profile": "Default" }
//
// The --cookies flag reads this and injects --cookies-from-browser into
// every yt-dlp invocation. youtube-transcript-plus (the preferred
// transcript path) can't use cookies, so age-restricted videos fall
// back to yt-dlp subtitles — which *do* carry the cookies.

const CONFIG_DIR = path.join(os.homedir(), ".config", "vtd-skill");
const CONFIG_FILE = path.join(CONFIG_DIR, "config.json");

function loadConfig() {
  try {
    if (fs.existsSync(CONFIG_FILE)) {
      return JSON.parse(fs.readFileSync(CONFIG_FILE, "utf8"));
    }
  } catch {
    debug(`could not read ${CONFIG_FILE}`);
  }
  return {};
}

function saveConfig(cfg) {
  fs.mkdirSync(CONFIG_DIR, { recursive: true });
  fs.writeFileSync(CONFIG_FILE, JSON.stringify(cfg, null, 2) + "\n", "utf8");
}

// Resolve the yt-dlp --cookies-from-browser argument.
// Priority: explicit --cookies flag (inline spec or no value → config/env) >
// config file > env var > none. Default is OFF: without the flag, no cookies
// are ever extracted — even with a config present (a stored profile must not
// silently attach the user's browser identity to every download).
//
// Forms accepted:
//   --cookies                 → read browser+profile from config/env
//   --cookies false           → disable (override config)
//   --cookies chrome          → browser only
//   --cookies chrome:Profile 1 → browser + profile (inline)
//
// Every resolved spec is announced on stderr (not just in debug mode):
// the attached identity must be visible in every run — the agent is expected
// to confirm the account with the user BEFORE invoking --cookies (see SKILL.md).
function cookieArgs(opts) {
  const announce = (spec) => {
    process.stderr.write(`🔒 cookies: ${spec} — this download runs under that browser identity\n`);
    return ["--cookies-from-browser", spec];
  };

  // Default off: flag never passed.
  if (opts.cookies === undefined) return [];

  // Explicit disable.
  if (opts.cookies === false || opts.cookies === "false") return [];

  // Inline spec: --cookies chrome:Profile 1
  if (typeof opts.cookies === "string" && opts.cookies !== "true") {
    debug(`cookies (inline): ${opts.cookies}`);
    return announce(opts.cookies);
  }

  // --cookies with no value (true): read from config/env.
  const cfg = loadConfig();
  const browser = cfg.browser || process.env.VTD_BROWSER;
  const profile = cfg.profile || process.env.VTD_PROFILE;
  if (browser) {
    const spec = profile ? `${browser}:${profile}` : browser;
    debug(`cookies (config): ${spec}`);
    return announce(spec);
  }
  die("--cookies: no browser configured. Run `vtd cookies set chrome \"Profile 2\"` or pass it: --cookies 'chrome:Profile 2'", 2);
}

// Flags per command. A flag that a command does not know is an error, never silently ignored.
const VALUE_FLAGS = ["url", "list", "query", "lang", "limit", "transcript-dir", "output-dir"];
const BROWSER_SPEC = /^(true|false|(brave|chrome|chromium|edge|firefox|opera|safari|vivaldi|whale)([+:].*)?)$/i;
const TEXT_FLAGS = ["lang", "timestamps", "sections", "keep-brackets", "no-file", "no-to-file", "to-file", "transcript-dir", "limit", "force", "cookies", "transcribe"];
const COMMAND_FLAGS = {
  transcript: ["url", "list", ...TEXT_FLAGS],
  search: ["query", ...TEXT_FLAGS],
  download: ["url", "output-dir", "cookies"],
  audio: ["url", "output-dir", "cookies"],
  subs: ["url", "output-dir", "lang", "cookies"],
  formats: ["url", "cookies"],
  chapters: ["url", "cookies"],
  cookies: [],
};

function parseArgs(argv) {
  // `--flag`, `--key value`, `--key=value`; everything after `--` goes to yt-dlp.
  const positional = [];
  const opts = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--") {
      opts.extra = argv.slice(i + 1);
      break;
    }
    if (a === "-h" || a === "--help") {
      opts.help = true;
      continue;
    }
    if (!a.startsWith("--")) {
      positional.push(a);
      continue;
    }
    const eq = a.indexOf("=");
    const key = eq < 0 ? a.slice(2) : a.slice(2, eq);
    const next = argv[i + 1];
    if (VALUE_FLAGS.includes(key)) {
      const value = eq < 0 ? next : a.slice(eq + 1);
      if (!value || (eq < 0 && value.startsWith("--"))) die(`--${key} needs a value`, 2);
      opts[key] = value;
      if (eq < 0) i++;
    } else if (eq >= 0) {
      opts[key] = a.slice(eq + 1);
    } else if ((key === "cookies" && BROWSER_SPEC.test(next || "")) || (key === "to-file" && /^(true|false)$/.test(next || ""))) {
      opts[key] = next;
      i++;
    } else {
      opts[key] = true;
    }
  }
  return { positional, opts };
}

function which(cmd) {
  // Avoid shelling out to `which`; keep it portable + fast.
  const envPath = process.env.PATH || "";
  const parts = envPath.split(path.delimiter);
  for (const p of parts) {
    const full = path.join(p, cmd);
    if (fs.existsSync(full)) return full;
  }
  return null;
}

function resolveBin(name, fallback) {
  // Preferred: venv outside the repo (VTD_ENV_DIR, set by the launcher) —
  // pi package updates run `git clean -fdx` and would wipe an in-repo .venv.
  const envBin = process.env.VTD_ENV_DIR
    ? path.join(process.env.VTD_ENV_DIR, process.platform === "win32" ? "Scripts" : "bin", name)
    : null;
  if (envBin && fs.existsSync(envBin)) return envBin;

  // Legacy fallback: in-repo .venv from older installs
  const localBin = path.resolve(__dirname, "../.venv/bin", name);
  if (fs.existsSync(localBin)) return localBin;

  return which(name) || (fallback && fs.existsSync(fallback) ? fallback : null);
}

function run(cmd, args, { cwd } = {}) {
  return new Promise((resolve) => {
    const child = spawn(cmd, args, { cwd, stdio: ["ignore", "pipe", "pipe"] });
    let out = "";
    let err = "";
    child.stdout.on("data", (d) => (out += d.toString()));
    child.stderr.on("data", (d) => (err += d.toString()));
    child.on("error", (e) => resolve({ code: 1, out, err: e.message }));
    child.on("close", (code) => resolve({ code, out, err }));
  });
}

// Every yt-dlp call goes through here. A watch link copied out of a playlist (…&list=…) means
// that one video; `-- --yes-playlist` still gets the whole list. `tries`: YouTube refuses about
// every second media download at random, a new call gets a new address.
async function ytDlp(args, { url, extra = [], cookieArgs = [], tries = 1 }) {
  const bin = resolveBin("yt-dlp", "/opt/homebrew/bin/yt-dlp");
  if (!bin) throw new Error("missing yt-dlp; install `yt-dlp` and ensure it is on PATH");
  const r = await run(bin, ["--no-playlist", ...args, ...cookieArgs, ...extra, "--", url]);
  if (r.code !== 0 && tries > 1 && /HTTP Error 403/.test(r.err)) {
    process.stderr.write("  download refused (403), trying again\n");
    return ytDlp(args, { url, extra, cookieArgs, tries: tries - 1 });
  }
  if (r.code !== 0) throw new Error(r.err.trim() || r.out.trim() || "yt-dlp failed");
  return r.out;
}

function isYouTubeUrl(url) {
  return /^(https?:\/\/)?((www|m|music)\.)?(youtube\.com|youtu\.be|youtube-nocookie\.com)\//i.test(url);
}

function extractYouTubeId(input) {
  const raw = String(input || "").trim();
  if (/^[a-zA-Z0-9_-]{11}$/.test(raw)) return raw;
  const m = raw.match(/(?:[?&]v=|youtu\.be\/|\/(?:shorts|live|embed)\/)([a-zA-Z0-9_-]{11})/);
  return m ? m[1] : null;
}

const fromCode = (code, raw) => (code <= 0x10ffff ? String.fromCodePoint(code) : raw);

function decodeHtmlEntities(input) {
  if (!input) return input;
  // Some transcripts come back double-encoded (e.g. "&amp;#39;").
  // Decode up to 2 passes; stop once stable.
  let text = input;
  for (let i = 0; i < 2; i++) {
    const decoded = text
      .replace(/&amp;/g, "&")
      .replace(/&lt;/g, "<")
      .replace(/&gt;/g, ">")
      .replace(/&quot;/g, '"')
      .replace(/&apos;/g, "'")
      .replace(/&nbsp;/g, " ")
      .replace(/&#(\d{1,7});/g, (raw, dec) => fromCode(Number(dec), raw))
      .replace(/&#x([0-9a-fA-F]{1,6});/g, (raw, hex) => fromCode(parseInt(hex, 16), raw));
    if (decoded === text) break;
    text = decoded;
  }
  return text;
}

function formatTimestamp(seconds) {
  const s = Math.max(0, Math.floor(seconds));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = Math.floor(s % 60);
  if (h > 0)
    return `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
  return `${m}:${String(sec).padStart(2, "0")}`;
}

function normalizeChapters(raw) {
  if (!Array.isArray(raw)) return [];
  return raw
    .map((ch) => ({
      start_time: Number(ch.start_time ?? ch.start ?? 0),
      title: String(ch.title || "").trim(),
    }))
    .filter((ch) => Number.isFinite(ch.start_time))
    .sort((a, b) => a.start_time - b.start_time);
}

function formatChapters(chapters) {
  if (!chapters || chapters.length === 0) return "";
  const lines = chapters.map((ch) => {
    const ts = formatTimestamp(ch.start_time);
    const title = ch.title || "(untitled)";
    return `- ${ts} ${title}`;
  });
  return "## Chapters\n" + lines.join("\n") + "\n";
}

// ── Segment cleaning (offset-preserving) ─────────────────────────────────────
// Offsets are normalized to MILLISECONDS everywhere internally.
// youtube-transcript-plus returns offset in SECONDS; parseCues returns ms.

// Captions that yt-dlp delivers can overlap: a line is shown again while the next one appears,
// or grows word by word. `overlapping` removes that. Only whole lines of three or more words
// count as a repetition, so short captions ("So" / "Some people") stay intact. YouTube's own
// auto captions (`rolling`) repeat every line, whatever its length.
function cleanSegmentsWithOffset(segments, { keepBrackets, overlapping, rolling } = {}) {
  const cleaned = [];
  let prev = "";
  for (const { text, offset } of segments) {
    let t = String(text || "").replace(/\s+/g, " ").replace(/<[^>]+>/g, "");
    if (!keepBrackets) t = t.replace(/\[[^\]]*\]/g, "");
    t = t.replace(/\{[^}]+\}/g, "").replace(/♪/g, "").replace(/\s+/g, " ").trim();
    if (!t) continue;
    const long = prev.split(" ").length >= 3;
    if (overlapping && t === prev && (rolling || long)) continue;
    const grown = overlapping && long && t.startsWith(prev + " ");
    cleaned.push({ offset, text: grown ? t.slice(prev.length + 1) : t });
    prev = t;
  }
  return cleaned;
}

function assignChapterIndex(offsetMs, chapters) {
  const offsetS = offsetMs / 1000;
  let idx = 0;
  for (let i = 0; i < chapters.length; i++) {
    if (chapters[i].start_time <= offsetS) idx = i;
    else break;
  }
  return idx;
}

// Build the output body from cleaned segments. Three mutually-exclusive modes:
//   timestamps === true  -> "[MM:SS] text" lines
//   sections === true && chapters -> sectioned: "### MM:SS Title\n\ntext"
//   otherwise            -> single clean paragraph (no time markers)
function bodyFromCleaned(cleaned, { timestamps, sections, chapters }) {
  if (timestamps) {
    return cleaned
      .map((s) => `[${formatTimestamp(s.offset / 1000)}] ${s.text}`)
      .join("\n");
  }
  if (sections && chapters && chapters.length > 0) {
    const buckets = chapters.map(() => []);
    for (const s of cleaned) {
      buckets[assignChapterIndex(s.offset, chapters)].push(s.text);
    }
    const parts = [];
    for (let i = 0; i < chapters.length; i++) {
      const text = buckets[i].join(" ").replace(/\s+/g, " ").trim();
      if (!text) continue;
      const ts = formatTimestamp(chapters[i].start_time);
      const title = chapters[i].title || "(untitled)";
      parts.push(`### ${ts} ${title}\n\n${text}`);
    }
    return parts.join("\n\n");
  }
  return cleaned.map((s) => s.text).join(" ").replace(/\s+/g, " ").trim();
}

// ── Segment fetchers (both return {offset(ms), text}) ────────────────────────

// The package lives in $VTD_ENV_DIR/node: package updates run `git clean -fdx`,
// which wipes a node_modules in here. Loaded only when needed, so a missing
// package costs the fast path and not the whole command.
async function loadYoutubeTranscript() {
  const envDir = process.env.VTD_ENV_DIR
    || path.join(os.homedir(), ".cache", "skale-skills", "video-transcript-downloader");
  const pkgDir = path.join(envDir, "node", "node_modules", "youtube-transcript-plus");
  if (!fs.existsSync(pkgDir)) {
    process.stderr.write("NOTE  youtube-transcript-plus is missing, using yt-dlp (fix: vtd --install)\n");
    throw new Error("youtube-transcript-plus is not installed");
  }
  const pkg = JSON.parse(fs.readFileSync(path.join(pkgDir, "package.json"), "utf8"));
  const entry = pkg.module || pkg.main || "index.js";
  return (await import(pathToFileURL(path.join(pkgDir, entry)).href)).YoutubeTranscript;
}

async function fetchYoutubeSegments(id, lang) {
  const YoutubeTranscript = await loadYoutubeTranscript();
  const transcript = await YoutubeTranscript.fetchTranscript(id, lang ? { lang } : {});
  return transcript.map((e) => ({
    offset: Math.round((Number(e.offset) || 0) * 1000),
    text: decodeHtmlEntities(e.text),
  }));
}

async function fetchYtDlpSegments(url, lang, extra, cookieArgs = []) {
  const { tmpDir, subtitlePath } = await ytDlpSubtitlesToTemp({ url, lang, extra, cookieArgs });
  try {
    const raw = fs.readFileSync(subtitlePath, "utf8");
    return {
      segments: parseCues(raw).map((s) => ({ offset: s.offset, text: decodeHtmlEntities(s.text) })),
      rolling: INLINE_TIME.test(raw),
    };
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

// The track to fetch: the wanted language, or without --lang the one the video is spoken in.
// Translated captions are the last choice, YouTube often refuses them (429).
// Returns { code: name of the track, ytdlp: its name in yt-dlp }.
function pickLanguage(meta, wanted) {
  const manual = meta.subtitles || [];
  const auto = meta.autoCaptions || [];
  const base = (l) => l.toLowerCase().split("-")[0];
  const spoken = meta.language || auto.find((l) => l.endsWith("-orig"))?.slice(0, -5);
  const lang = wanted || spoken || manual.find((l) => base(l) === "en") || manual[0];
  if (!lang) return { code: wanted, ytdlp: wanted || "en" };
  const hit = manual.find((l) => l === lang)
    || manual.find((l) => base(l) === lang || l === base(lang))
    || (auto.includes(lang) ? null : manual.find((l) => base(l) === base(lang)));
  if (hit) return { code: hit, ytdlp: hit };
  const track = [`${lang}-orig`, lang, `${base(lang)}-orig`, base(lang)].find((l) => auto.includes(l)) || lang;
  return { code: track.replace(/-orig$/, ""), ytdlp: track };
}

// Letters of every script stay, so titles and lists in Japanese or Russian keep distinct names.
// Limited in bytes too: file systems allow 255 per name.
function slugifyForFile(input, chars = 80, bytes = 120) {
  const slug = String(input || "")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .normalize("NFC")
    .replace(/[^\p{L}\p{M}\p{N}]+/gu, "-")
    .toLowerCase();
  let out = "";
  for (const c of [...slug.replace(/^-+/, "")].slice(0, chars)) {
    if (Buffer.byteLength(out + c) > bytes) break;
    out += c;
  }
  return out.replace(/-+$/, "");
}

const isoDate = (d) => (/^\d{8}$/.test(d || "") ? `${d.slice(0, 4)}-${d.slice(4, 6)}-${d.slice(6, 8)}` : null);

function today() {
  const n = new Date();
  return `${n.getFullYear()}-${String(n.getMonth() + 1).padStart(2, "0")}-${String(n.getDate()).padStart(2, "0")}`;
}

function transcriptBaseName({ uploadDate, title, id, uploader }) {
  const channel = slugifyForFile(uploader, 25, 50) || slugifyForFile(id, 25) || "unknown";
  return `${isoDate(uploadDate) || today()}_${channel}_${slugifyForFile(title) || id || "video"}`;
}

// What a transcript on disk is about. Files from before 1.4.0 name no language: they were
// fetched with the old default, English.
function readTranscriptHead(file) {
  const head = fs.readFileSync(file, "utf8").split(/^---$/m)[1] || "";
  const field = (k) => head.match(new RegExp(`^${k}: "?(.*?)"?$`, "m"))?.[1];
  return { id: field("id"), language: field("language") || "en" };
}

// Where a transcript goes. A name taken by another video gets the id as suffix, one taken by
// another language the language, so nothing is replaced. `existing` = this very transcript is there.
function transcriptTarget(dir, base, { id, language }) {
  const lang = language || "en";
  const fileOf = (name) => path.join(dir, `${name}.md`);
  const headOf = (name) => (fs.existsSync(fileOf(name)) ? readTranscriptHead(fileOf(name)) : null);
  const mine = (head) => (head.id || "") === (id || "");

  let name = base;
  let head = headOf(name);
  if (head && !mine(head)) head = headOf((name = `${base}_${id || "other"}`));
  // language unknown: a transcript of this video is the one
  if (head && mine(head) && !language) return { file: fileOf(name), existing: true };
  if (head && mine(head) && head.language !== lang) head = headOf((name = `${name}_${lang}`));
  if (head && !(mine(head) && head.language === lang)) throw new Error(`${fileOf(name)} holds another transcript; move it away first`);
  return { file: fileOf(name), existing: Boolean(head) };
}

function metaFromInfo(info, url) {
  return {
    uploadDate: info.upload_date || null,
    title: (info.title || null)?.slice(0, 200),
    id: info.id || null,
    viewCount: info.view_count,
    likeCount: info.like_count,
    uploader: info.uploader || info.channel || null,
    duration: info.duration || null,
    webpageUrl: info.webpage_url || url,
    tags: info.tags || [],
    chapters: normalizeChapters(info.chapters),
    language: info.language || null,
    subtitles: Object.keys(info.subtitles || {}).filter((l) => l !== "live_chat"),
    autoCaptions: Object.keys(info.automatic_captions || {}),
  };
}

async function getVideoMeta(url, cookieArgs = [], extra = []) {
  const out = await ytDlp(["--dump-json", "--no-download", "--playlist-items", "1:2"], { url, extra, cookieArgs });
  const lines = out.split("\n").filter((l) => l.startsWith("{"));
  if (lines.length > 1)
    throw new PlaylistError(`${url} holds several videos. Pick one with \`-- --playlist-items 1\`; for a YouTube playlist: \`youtube playlist-import\`, then \`vtd transcript --list <name>\`.`);
  return metaFromInfo(JSON.parse(lines[0] || "{}"), url);
}

class PlaylistError extends Error {}

function formatDurationHMS(totalSeconds) {
  const s = Math.max(0, Math.round(Number(totalSeconds) || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
  return `${m}:${String(sec).padStart(2, "0")}`;
}

function writeTranscript({ file, text, meta, language, sections, source }) {
  const q = (v) => JSON.stringify(String(v)); // a JSON string is valid YAML, whatever is in it
  const known = (key, v) => (v === undefined || v === null || v === "" ? [] : [`${key}: ${v}`]);
  const frontmatter = [
    "---",
    `title: ${q(meta.title || "video")}`,
    `date: ${isoDate(meta.uploadDate) || today()}`,
    ...known("id", meta.id),
    ...known("url", meta.webpageUrl),
    ...known("language", language),
    ...known("source", source),
    ...(meta.uploader ? [`uploader: ${q(meta.uploader)}`] : []),
    ...known("likes", meta.likeCount),
    ...known("views", meta.viewCount),
    ...(meta.duration ? [`duration: "${formatDurationHMS(meta.duration)}"`, `duration_seconds: ${Number(meta.duration)}`] : []),
    ...(meta.tags?.length ? ["tags:", ...meta.tags.map((t) => `  - ${q(t)}`)] : []),
    "---",
    "",
  ].join("\n");
  const chapters = sections ? formatChapters(meta.chapters) : "";
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, `${frontmatter}${chapters ? `\n${chapters}\n` : ""}${text.trimEnd()}\n`, "utf8");
}

function parseTime(str) {
  if (!str) return 0;
  const [hms, msStr] = str.replace(",", ".").split(".");
  const parts = hms.split(":").map(Number);
  let s = 0;
  if (parts.length === 3) s = parts[0] * 3600 + parts[1] * 60 + parts[2];
  else if (parts.length === 2) s = parts[0] * 60 + parts[1];
  return s * 1000 + (msStr ? Number(msStr) : 0);
}

const INLINE_TIME = /<\d{2}:\d{2}:\d{2}\.\d{3}>/;

// WebVTT and SRT: text is only what stands between a time line and the next empty line. Cue
// numbers, NOTE and STYLE blocks are outside of that. (YouTube's cues contain lines with a
// single space, those do not end a cue.)
function parseCues(text) {
  const segments = [];
  let start = null;
  for (const line of String(text).split(/\r?\n/)) {
    if (line.includes("-->")) start = parseTime(line.split("-->")[0].trim());
    else if (line === "") start = null;
    else if (start !== null && line.trim()) segments.push({ offset: start, text: line.trim() });
  }
  return segments;
}

async function ytDlpSubtitlesToTemp({ url, lang, extra = [], cookieArgs = [] }) {
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "vtd-subs-"));
  try {
    await ytDlp(
      ["--write-sub", "--write-auto-sub", "--skip-download", "--sub-format", "vtt/srt/best", "--sub-lang", lang,
        "-o", path.join(tmpDir, "%(id)s.%(ext)s")],
      { url, extra, cookieArgs },
    );
    const files = fs.readdirSync(tmpDir).filter((f) => /\.(vtt|srt|ass|ttml)$/i.test(f));
    if (files.length === 0) throw new NoSubtitlesError(`no subtitles found (lang=${lang})`);
    return { tmpDir, subtitlePath: path.join(tmpDir, files[0]) };
  } catch (e) {
    fs.rmSync(tmpDir, { recursive: true, force: true });
    throw e;
  }
}

// ── Speech recognition (--transcribe): videos without captions ───────────────
// TinyASR on the user's own server, see `server/stt-tiny` in the sttts repo. Only on request:
// the sound of the video leaves this machine.

const STT_URL = (process.env.VTD_STT_URL || "https://grill.kontext.one/audio/v1").replace(/\/+$/, "");
const STT_LANGUAGES = ["de", "en"];
const STT_MAX_MB = 30;

class NoSubtitlesError extends Error {}

async function sttKey() {
  if (process.env.VTD_STT_KEY) return process.env.VTD_STT_KEY;
  const credgoo = which("credgoo") || path.join(os.homedir(), ".local", "bin", "credgoo");
  const r = await run(credgoo, ["ubugrill-tts"]);
  const key = r.code === 0 ? r.out.trim().split("\n").pop() : "";
  if (!key) throw new Error("--transcribe needs the key of the speech server: `credgoo --add ubugrill-tts <key>` or $VTD_STT_KEY");
  return key;
}

// Words → one segment per sentence, or after 15 seconds without an end.
function segmentsFromWords(words) {
  const segments = [];
  let open = null;
  for (const { word, start, end } of words) {
    if (open) open.text += ` ${word}`;
    else segments.push((open = { offset: Math.round(start * 1000), text: word }));
    if (/[.?!…]["»”]?$/.test(word) || end * 1000 - open.offset > 15000) open = null;
  }
  return segments;
}

async function recognizeSpeech({ url, meta, lang, extra, cookieArgs }) {
  const base = (l) => l?.toLowerCase().split("-")[0];
  const spoken = base(meta.language);
  if (spoken && lang && base(lang) !== spoken) throw new Error(`no captions in ${lang}, and the video is spoken in ${spoken}: speech recognition does not translate`);
  const language = spoken || base(lang) || "auto";
  if (language !== "auto" && !STT_LANGUAGES.includes(language)) throw new Error(`no captions, and speech recognition knows only ${STT_LANGUAGES.join(" and ")}, not ${language}`);
  const ffmpeg = resolveBin("ffmpeg", "/opt/homebrew/bin/ffmpeg");
  if (!ffmpeg) throw new Error("missing ffmpeg; --transcribe needs it");
  const key = await sttKey(); // before the download

  note(`no captions: the sound goes to ${new URL(STT_URL).host} for speech recognition`);
  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "vtd-audio-"));
  try {
    await ytDlp(["-f", "bestaudio/best", "-o", path.join(tmpDir, "in.%(ext)s")], { url, extra, cookieArgs, tries: 3 });
    const source = fs.readdirSync(tmpDir).find((f) => f.startsWith("in."));
    if (!source) throw new Error("no sound could be downloaded");
    const sound = path.join(tmpDir, "sound.ogg");
    const rate = Number(meta.duration) > 9000 ? "16k" : "24k"; // the server takes 30 MB
    const r = await run(ffmpeg, ["-nostdin", "-v", "error", "-i", path.join(tmpDir, source), "-vn", "-ac", "1", "-ar", "16000", "-c:a", "libopus", "-b:a", rate, sound]);
    if (r.code !== 0) throw new Error(`no usable sound: ${lastLine(r.err)}`);
    if (fs.statSync(sound).size > STT_MAX_MB * 1e6) throw new Error(`too long for speech recognition (over ${STT_MAX_MB} MB)`);

    const form = new FormData();
    form.append("file", new Blob([fs.readFileSync(sound)]), "sound.ogg");
    form.append("model", "tinyasr");
    form.append("language", language);
    form.append("response_format", "verbose_json");
    let res;
    let body;
    try {
      res = await fetch(`${STT_URL}/audio/transcriptions`, { method: "POST", headers: { Authorization: `Bearer ${key}` }, body: form });
      body = await res.text();
    } catch (e) {
      throw new Error(`speech server not reachable: ${e.cause?.message || e.message}`);
    }
    let result = {};
    try {
      result = JSON.parse(body);
    } catch {
      debug(`speech server answered: ${body.slice(0, 200)}`);
    }
    if (!res.ok || !result.words) throw new Error(`speech server: ${result.error?.message || `HTTP ${res.status}`}`);
    return { segments: segmentsFromWords(result.words), language: result.language };
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

// Returns { file, kept } or, without toFile, { text }. `baseName(meta)` names the file.
async function downloadTranscript({
  url, lang, timestamps, sections, keepBrackets, extra, toFile, transcriptDir, meta, force, transcribe,
  baseName = transcriptBaseName, cookieArgs = [],
}) {
  // Metadata first: it holds the languages, the chapters and what the file is called.
  if (!meta) {
    try {
      meta = await getVideoMeta(url, cookieArgs, extra);
    } catch (e) {
      if (e instanceof PlaylistError) throw e;
      note(`no metadata for ${url} (${lastLine(e.message)}) — title, date and language are unknown`);
      meta = { id: extractYouTubeId(url), webpageUrl: url };
    }
  }
  let { code: language, ytdlp: track } = pickLanguage(meta, lang);
  if (!lang && language && !/^en\b/i.test(language)) note(`language: ${language} (the video's own; --lang picks another)`);

  let target = null;
  if (toFile) {
    target = transcriptTarget(path.resolve(transcriptDir), baseName(meta), { id: meta.id, language });
    if (target.existing && !force) return { file: target.file, kept: true };
  }

  // Preferred: youtube-transcript-plus (fast, no files, but cannot send cookies).
  let segments = [];
  let overlap = {};
  let source;
  const id = isYouTubeUrl(url) || extractYouTubeId(url) === url ? extractYouTubeId(url) : null;
  if (id && !cookieArgs.length) {
    try {
      segments = await fetchYoutubeSegments(id, language);
    } catch (e) {
      debug(`youtube transcript fetch failed: ${e.message}; falling back to yt-dlp`);
    }
  }
  if (segments.length === 0) {
    try {
      const fetched = await fetchYtDlpSegments(url, track, extra, cookieArgs);
      segments = fetched.segments;
      overlap = { overlapping: true, rolling: fetched.rolling };
    } catch (e) {
      // only when there are none: a refused request (429, login) is not a reason to recognize speech
      if (!(e instanceof NoSubtitlesError)) throw e;
      if (!transcribe) throw new Error(`${e.message}; --transcribe recognizes the speech (German, English)`);
      ({ segments, language } = await recognizeSpeech({ url, meta, lang, extra, cookieArgs }));
      source = "speech recognition (tinyasr)";
    }
  }
  const cleaned = cleanSegmentsWithOffset(segments, { keepBrackets, ...overlap });
  if (cleaned.length === 0) throw new Error("empty transcript");

  // Body format priority: --timestamps > --sections (chaptered) > single clean paragraph.
  if (sections && !timestamps && !meta.chapters?.length) note("--sections: this video has no chapters");
  const text = bodyFromCleaned(cleaned, { timestamps, sections, chapters: meta.chapters });
  if (!toFile) return { text };
  writeTranscript({ file: target.file, text, meta, language, sections, source });
  return { file: target.file, kept: false };
}

const note = (message) => process.stderr.write(`NOTE  ${message}\n`);
const lastLine = (text) => String(text || "").split("\n").map((l) => l.trim()).filter(Boolean).pop() || "failed";

function printResult({ file, kept, text }) {
  if (text !== undefined) process.stdout.write(text + "\n");
  else if (kept) process.stdout.write(`This transcript exists already and was kept (--force writes it anew): ${file}\n`);
  else process.stdout.write(`The transcript is extensive. It's saved to: ${file}\n`);
}

// ── List (batch) support: transcribe a youtube-curated ./lists/<name>.md ─────

function listSlugFrom(nameOrPath) {
  return slugifyForFile(path.basename(nameOrPath, ".md"), 60, 180) || "list";
}

function resolveListPath(name, invokedPwd) {
  const base = /[\\/]/.test(name) ? path.resolve(invokedPwd, name) : path.join(invokedPwd, "lists", name);
  return [base, `${base}.md`].find((f) => fs.existsSync(f) && fs.statSync(f).isFile()) || null;
}

function parseListSection(text, section) {
  const want = section.toLowerCase();
  let inSection = false;
  const entries = [];
  for (const line of text.split("\n")) {
    const h = line.match(/^##\s+(.+?)\s*$/);
    if (h) {
      inSection = h[1].toLowerCase().includes(want);
      continue;
    }
    if (!inSection) continue;
    // Titles may contain brackets ("Rust [4K]"); a bare link is an entry too.
    const m = line.replace(/^\s*[-*]\s+\[[ xX]\]\s+/, "").match(/\[(.+?)\]\((https?:\/\/[^\s)]+)\)/);
    const url = m ? m[2] : line.match(/https?:\/\/[^\s)>]+/)?.[0];
    if (!url) continue;
    entries.push({ title: m ? m[1].replace(/^\*\*|\*\*$/g, "").trim() : url, url, id: extractYouTubeId(url) });
  }
  return entries;
}

// Already there? Without --lang any language counts, with --lang only that one.
function findExistingTranscript(dir, videoId, lang) {
  if (!videoId || !fs.existsSync(dir)) return null;
  const base = (l) => l.split("-")[0];
  const same = (have) => have === lang || base(have) === lang || have === base(lang);
  const hit = fs.readdirSync(dir)
    .filter((f) => f.startsWith(`${videoId}__`) && f.endsWith(".md"))
    .find((f) => !lang || same(readTranscriptHead(path.join(dir, f)).language));
  return hit ? path.join(dir, hit) : null;
}

// YouTube answers too many requests with 429. A batch therefore pauses between videos, tries a
// refused one once more after a longer wait, and stops when three in a row stay refused: going
// on would only prolong the block, and the next run resumes where this one ended.
const PAUSE = Number(process.env.VTD_PAUSE ?? 2); // seconds
const RETRY_WAIT = PAUSE * 15;
const sleep = (seconds) => new Promise((resolve) => setTimeout(resolve, seconds * 1000));
const isRateLimited = (e) => /\b429\b|too many requests/i.test(e.message || "");

async function retryWhenRateLimited(task) {
  try {
    return await task();
  } catch (e) {
    if (!isRateLimited(e)) throw e;
    process.stderr.write(`  too many requests (429), next try in ${RETRY_WAIT} s\n`);
    await sleep(RETRY_WAIT);
    return task();
  }
}

async function cmdTranscriptList({ list, lang, timestamps, sections, keepBrackets, extra, force, limit, invokedPwd, transcriptDir, transcribe, cookieArgs = [] }) {
  const listPath = resolveListPath(list, invokedPwd);
  if (!listPath) die(`list not found: ${list} (looked for ${/[\\/]/.test(list) ? list : `./lists/${list}.md`})`);
  const picks = parseListSection(fs.readFileSync(listPath, "utf8"), "Picks");
  if (!picks.length) die(`no '## Picks' entries found in ${listPath}`);

  const slug = listSlugFrom(listPath);
  const dir = path.join(transcriptDir, slug);
  fs.mkdirSync(dir, { recursive: true });

  const targets = limit ? picks.slice(0, limit) : picks;
  const total = targets.length;
  let done = 0,
    skipped = 0;
  const failed = [];
  const rows = [];
  let refused = 0; // 429 in a row
  let fetched = false;

  for (let i = 0; i < total; i++) {
    const p = targets[i];
    const label = `[${i + 1}/${total}] ${p.title || p.url}`;
    const existing = force ? null : findExistingTranscript(dir, p.id, lang);
    if (existing) {
      skipped++;
      process.stderr.write(`${label} — skipped (exists)\n`);
      rows.push({ ...p, status: "skipped", file: path.basename(existing) });
      continue;
    }
    if (fetched) await sleep(PAUSE);
    fetched = true;
    process.stderr.write(`${label} …\n`);
    try {
      const { file: saved, kept } = await retryWhenRateLimited(() => downloadTranscript({
        url: p.url,
        lang,
        timestamps,
        sections,
        keepBrackets,
        extra,
        toFile: true,
        transcriptDir: dir,
        baseName: (meta) => `${p.id || slugifyForFile(meta.id) || "noid"}__${slugifyForFile(p.title, 60) || "video"}`,
        force,
        transcribe,
        cookieArgs,
      }));
      refused = 0;
      if (kept) skipped++;
      else done++;
      process.stderr.write(`  ✓ ${path.basename(saved)}${kept ? " (exists, kept)" : ""}\n`);
      rows.push({ ...p, status: kept ? "skipped" : "done", file: path.basename(saved) });
    } catch (e) {
      const shortErr = lastLine(e.message);
      failed.push({ ...p, error: shortErr });
      process.stderr.write(`  ✗ ${shortErr}\n`);
      rows.push({ ...p, status: `failed: ${shortErr}`, file: "" });
      refused = isRateLimited(e) ? refused + 1 : 0;
      if (refused === 3) {
        process.stderr.write("\nStopped: YouTube refuses more requests for now. Run the same command later, it goes on from here.\n");
        break;
      }
    }
  }

  // The index always shows the whole list, also what this run did not get to.
  for (const p of picks.slice(rows.length)) {
    const existing = findExistingTranscript(dir, p.id, lang);
    rows.push({ ...p, status: existing ? "exists" : "open", file: existing ? path.basename(existing) : "" });
  }
  const open = rows.filter((r) => r.status === "open").length;

  const idx = [
    `# ${slug} — transcripts`,
    `_Generated ${today()} · ${done} done · ${skipped} skipped · ${failed.length} failed · ${open} open_`,
    "",
    "| # | Title | Status | File |",
    "|---|---|---|---|",
    ...rows.map((r, i) => `| ${i + 1} | ${r.title.replace(/\|/g, "\\|")} | ${r.status.replace(/\|/g, "\\|")} | ${r.file || "-"} |`),
  ];
  fs.writeFileSync(path.join(dir, "INDEX.md"), idx.join("\n") + "\n", "utf8");

  process.stderr.write(`\nDone: ${done} transcribed · ${skipped} skipped · ${failed.length} failed · ${open} open.\n`);
  if (failed.length) {
    process.stderr.write("Failures:\n");
    failed.forEach((f) => process.stderr.write(`  - ${f.title || f.url}: ${f.error}\n`));
  }
  process.stderr.write(`Index: ${path.join(dir, "INDEX.md")}\n`);
  if (failed.length) process.exit(1);
}

async function cmdSearch({ query, limit, ...options }) {
  // "top N" in the query sets the count
  const count = limit || Number(query.match(/top\s*(\d+)/i)?.[1]) || 1;
  console.error(`Searching for: "${query}" (limit: ${count})...`);
  let found;
  try {
    const out = await ytDlp(["--dump-json", "--no-download"], { url: `ytsearch${count}:${query}` });
    found = out.split("\n").filter((l) => l.startsWith("{")).map((l) => JSON.parse(l));
  } catch (e) {
    die("search failed: " + e.message);
  }
  if (found.length === 0) die("No videos found.");
  console.error(`Found ${found.length} videos. Processing...`);

  let failed = 0;
  for (const info of found) {
    const url = `https://www.youtube.com/watch?v=${info.id}`;
    console.error(`Processing [${info.id}] ${info.title}...`);
    try {
      const result = await downloadTranscript({ ...options, url, meta: metaFromInfo(info, url) });
      if (result.text !== undefined) process.stdout.write(`# ${info.title}\n${url}\n\n`);
      printResult(result);
    } catch (e) {
      failed++;
      console.error(`Failed to process ${url}: ${lastLine(e.message)}`);
    }
  }
  if (failed) die(`${failed} of ${found.length} transcripts failed.`);
}

async function cmdChapters({ url, cookieArgs, extra }) {
  const meta = await getVideoMeta(url, cookieArgs, extra);
  if (!meta.chapters.length) die("No chapters found for this video.");
  process.stdout.write(formatChapters(meta.chapters));
}

async function cmdSubs({ url, lang, outputDir, extra, cookieArgs }) {
  const track = pickLanguage(await getVideoMeta(url, cookieArgs, extra), lang).ytdlp;
  const { tmpDir, subtitlePath } = await ytDlpSubtitlesToTemp({ url, lang: track, extra, cookieArgs });
  try {
    fs.mkdirSync(outputDir, { recursive: true });
    const dest = path.join(outputDir, path.basename(subtitlePath));
    fs.copyFileSync(subtitlePath, dest);
    process.stdout.write(dest + "\n");
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

async function downloadFiles(args, { url, outputDir, extra, cookieArgs }) {
  fs.mkdirSync(outputDir, { recursive: true });
  // `--print after_move:filepath` gives the final path after merges/remux.
  const out = await ytDlp(
    ["-P", outputDir, "-o", "%(title).200B (%(id)s).%(ext)s", ...args, "--print", "after_move:filepath"],
    { url, extra, cookieArgs, tries: 3 },
  );
  const files = out.split("\n").map((l) => l.trim()).filter((l) => path.isAbsolute(l) && fs.existsSync(l));
  if (!files.length) die(out.trim() || "could not determine downloaded file path");
  process.stdout.write(files.join("\n") + "\n");
}

const cmdDownload = (o) => downloadFiles(["-S", "res,ext:mp4:m4a,tbr"], o);

async function cmdAudio(o) {
  const ffmpeg = resolveBin("ffmpeg", "/opt/homebrew/bin/ffmpeg");
  if (!ffmpeg) die("missing ffmpeg; install `ffmpeg` (needed for audio extraction)");
  await downloadFiles(["--ffmpeg-location", ffmpeg, "-x", "--audio-format", "mp3"], o);
}

// Raw yt-dlp format table; the user picks `--format <id>` for downloads.
async function cmdFormats({ url, extra, cookieArgs }) {
  process.stdout.write(await ytDlp(["-F"], { url, extra, cookieArgs }));
}

function usage() {
  return `usage:
  vtd transcript --url 'https://…' [--lang de] [--timestamps] [--sections] [--keep-brackets] [--no-file] [--transcript-dir ./transcripts] [--force] [--transcribe] [--cookies] [-- <yt-dlp extra…>]
  vtd transcript --list <name|file> [--limit N] [--lang de] [--force] [--sections] [--transcribe] [--cookies]   # transcribe a youtube list's ## Picks
  vtd search     'query' [--limit 3] [same flags as transcript --url]
  vtd download   --url 'https://…' [--output-dir ~/Downloads] [--cookies] [-- <yt-dlp extra…>]
  vtd audio      --url 'https://…' [--output-dir ~/Downloads] [--cookies] [-- <yt-dlp extra…>]
  vtd subs       --url 'https://…' [--output-dir ~/Downloads] [--lang de] [--cookies] [-- <yt-dlp extra…>]
  vtd formats    --url 'https://…' [--cookies] [-- <yt-dlp extra…>]
  vtd chapters   --url 'https://…' [--cookies]
  vtd cookies    set <browser> [profile]     # persist ~/.config/vtd-skill/config.json
  vtd cookies    show                        # show current cookie config

  --lang:    default is the language the video is spoken in
  --force:   replace a transcript that exists already
  --transcribe: no captions? Send the sound to the own speech server (German, English)
  --cookies: read browser profile from config (~/.config/vtd-skill/config.json)
             or pass a browser spec directly: --cookies 'chrome:Profile 1'
             use --cookies false to disable (overrides config)`;
}

function cmdCookies([sub, browser, profile]) {
  if (sub === "show" || !sub) {
    const cfg = loadConfig();
    if (cfg.browser)
      console.log(`browser: ${cfg.browser}${cfg.profile ? ` profile: ${cfg.profile}` : ""}`);
    else
      console.log("no cookie config set. Use: vtd cookies set <browser> [profile]");
    return;
  }
  if (sub !== "set") die(`unknown cookies subcommand: ${sub}\nusage: vtd cookies [set <browser> [profile] | show]`, 2);
  if (!browser) die("usage: vtd cookies set <browser> [profile]", 2);
  saveConfig({ browser, profile: profile || undefined });
  console.log(`Saved cookie config: browser=${browser}${profile ? ` profile=${profile}` : ""}`);
  console.log(`Config: ${CONFIG_FILE}`);
}

async function main() {
  const { positional, opts } = parseArgs(process.argv.slice(2));
  const [cmd, ...rest] = positional;
  if (!cmd || cmd === "help" || opts.help) {
    process.stdout.write(usage() + "\n");
    return;
  }
  if (!Object.hasOwn(COMMAND_FLAGS, cmd)) die(`unknown command: ${cmd}\n\n${usage()}`, 2);
  for (const key of Object.keys(opts))
    if (key !== "extra" && !COMMAND_FLAGS[cmd].includes(key)) die(`vtd ${cmd} does not know --${key} (see vtd --help)`, 2);
  if (cmd === "cookies") return cmdCookies(rest);

  if (cmd === "search") {
    opts.query ??= rest.join(" ");
    if (!opts.query) die("missing query", 2);
  } else {
    if (!opts.url && !opts.list) opts.url = rest.shift(); // `vtd transcript https://…`
    if (rest.length) die(`unexpected argument: ${rest[0]} (quote the URL?)`, 2);
    if (!opts.url && !opts.list) die("missing --url", 2);
    if (opts.url && opts.list) die("use either --url or --list", 2);
  }
  if (opts.limit !== undefined) {
    if (!/^[1-9]\d*$/.test(opts.limit)) die(`--limit ${opts.limit}: need a whole number from 1`, 2);
    if (opts.url) die("--limit goes with --list or search", 2);
  }

  const invokedPwd = process.env.VTD_INVOKED_PWD || process.cwd();
  const toFile = !(opts["no-file"] || opts["no-to-file"] || opts["to-file"] === "false");
  if (opts.list && !toFile) die("--no-file does not work with --list: a batch always writes files", 2);

  const options = {
    url: opts.url?.replace(/['"`]+/g, "").trim(),
    lang: opts.lang,
    timestamps: Boolean(opts.timestamps),
    sections: Boolean(opts.sections),
    keepBrackets: Boolean(opts["keep-brackets"]),
    force: Boolean(opts.force),
    transcribe: Boolean(opts.transcribe),
    limit: opts.limit && Number(opts.limit),
    extra: opts.extra || [],
    toFile,
    transcriptDir: path.resolve(invokedPwd, opts["transcript-dir"] || "transcripts"),
    outputDir: path.resolve(invokedPwd, opts["output-dir"] || path.join(os.homedir(), "Downloads")),
    // --cookies flag > config file > env > none
    cookieArgs: cookieArgs(opts),
  };
  if (opts.list) return cmdTranscriptList({ ...options, list: opts.list, invokedPwd });
  if (cmd === "transcript") return printResult(await downloadTranscript(options));
  if (cmd === "search") return cmdSearch({ ...options, query: opts.query });
  await { download: cmdDownload, audio: cmdAudio, subs: cmdSubs, formats: cmdFormats, chapters: cmdChapters }[cmd](options);
}

main().catch((e) => die(process.env.VTD_DEBUG ? e?.stack : e?.message || String(e)));
