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
  return [];
}

function parseArgs(argv) {
  // Tiny no-deps parser.
  // - `--flag` => boolean
  // - `--key value`
  // - `--` => forward remaining args to yt-dlp
  const positional = [];
  const opts = {};
  let i = 0;
  while (i < argv.length) {
    const a = argv[i];
    if (a === "--") {
      opts.extra = argv.slice(i + 1);
      break;
    }
    if (!a.startsWith("--")) {
      positional.push(a);
      i += 1;
      continue;
    }
    const key = a.slice(2);
    const next = argv[i + 1];
    const isValue = next !== undefined && !next.startsWith("--");
    if (!isValue) {
      opts[key] = true;
      i += 1;
      continue;
    }
    if (opts[key] === undefined) opts[key] = next;
    else if (Array.isArray(opts[key])) opts[key].push(next);
    else opts[key] = [opts[key], next];
    i += 2;
  }
  return { positional, opts };
}

function toArray(v) {
  if (v === undefined) return [];
  if (Array.isArray(v)) return v;
  return [v];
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
    // Capture stdout + stderr to keep yt-dlp’s error context intact.
    const child = spawn(cmd, args, { cwd, stdio: ["ignore", "pipe", "pipe"] });
    let out = "";
    child.stdout.on("data", (d) => (out += d.toString()));
    child.stderr.on("data", (d) => (out += d.toString()));
    child.on("close", (code) => resolve({ code, out }));
  });
}

function isYouTubeUrl(url) {
  return /(^https?:\/\/)?(www\.)?(youtube\.com|youtu\.be)\//i.test(url);
}

function extractYouTubeId(input) {
  if (!input) return null;
  const raw = String(input).trim();
  if (/^[a-zA-Z0-9_-]{11}$/.test(raw)) return raw;
  const m = raw.match(/(?:v=|youtu\.be\/)([a-zA-Z0-9_-]{11})/);
  return m ? m[1] : null;
}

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
      .replace(/&#(\d+);/g, (_, dec) => String.fromCodePoint(Number(dec)))
      .replace(/&#x([0-9a-fA-F]+);/g, (_, hex) =>
        String.fromCodePoint(parseInt(hex, 16)),
      );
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
// youtube-transcript-plus returns offset in SECONDS; parseSrt/Vtt return ms.

function cleanSegmentsWithOffset(segments, { keepBrackets } = {}) {
  const cleaned = [];
  let prev = "";
  for (const seg of segments) {
    const rawText = typeof seg === "object" ? seg.text : seg;
    const offset =
      typeof seg === "object" && Number.isFinite(seg.offset)
        ? seg.offset
        : cleaned.length
          ? cleaned[cleaned.length - 1].offset
          : 0;
    const s = String(rawText || "")
      .replace(/\s+/g, " ")
      .trim();
    if (!s) continue;
    const withoutTags = s.replace(/<[^>]+>/g, "").trim();
    const withoutBrackets = keepBrackets
      ? withoutTags
      : withoutTags.replace(/\[[^\]]*\]/g, "").trim();
    const withoutCurlies = withoutBrackets
      .replace(/\{[^}]+\}/g, "")
      .replace(/♪/g, "")
      .trim();
    const t = withoutCurlies.replace(/\s+/g, " ").trim();
    if (!t) continue;
    if (t === prev) continue;
    if (prev && t.startsWith(prev)) {
      const newPart = t.slice(prev.length).trim();
      if (newPart) cleaned.push({ offset, text: newPart });
    } else if (prev && t.includes(prev)) {
      const idx = t.indexOf(prev);
      const newPart = (t.slice(0, idx) + t.slice(idx + prev.length)).trim();
      if (newPart) cleaned.push({ offset, text: newPart });
    } else {
      cleaned.push({ offset, text: t });
    }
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
  const transcript = await YoutubeTranscript.fetchTranscript(id, { lang });
  return transcript.map((e) => ({
    offset: Math.round((Number(e.offset) || 0) * 1000),
    text: decodeHtmlEntities(e.text),
  }));
}

async function fetchYtDlpSegments(url, lang, extra, cookieArgs = []) {
  const { tmpDir, subtitlePath } = await ytDlpSubtitlesToTemp({ url, lang, extra, cookieArgs });
  try {
    const raw = fs.readFileSync(subtitlePath, "utf8");
    const segs = subtitlePath.endsWith(".srt") ? parseSrt(raw) : parseVtt(raw);
    return segs.map((s) => ({ offset: s.offset, text: decodeHtmlEntities(s.text) }));
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

function slugifyForFile(input) {
  const base = String(input || "video")
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .replace(/[^a-zA-Z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .toLowerCase()
    .slice(0, 80);
  return base || "video";
}

function buildTranscriptFilename({ uploadDate, title, id, uploader }) {
  let datePart;
  if (uploadDate && /^\d{8}$/.test(uploadDate)) {
    datePart = `${uploadDate.slice(0, 4)}-${uploadDate.slice(4, 6)}-${uploadDate.slice(6, 8)}`;
  } else {
    const now = new Date();
    const yyyy = now.getFullYear();
    const mm = String(now.getMonth() + 1).padStart(2, "0");
    const dd = String(now.getDate()).padStart(2, "0");
    datePart = `${yyyy}-${mm}-${dd}`;
  }
  // Channel slug (truncated to 25 chars; falls back to video id when unknown).
  // The full video id stays in frontmatter for collision-proofing.
  const channelSource = uploader && uploader !== "Unknown" ? uploader : id || "unknown";
  const channelSlug = slugifyForFile(channelSource).slice(0, 25) || "unknown";
  const titleSlug = slugifyForFile(title || "video");
  return `${datePart}_${channelSlug}_${titleSlug}.md`;
}

async function getVideoMeta(url, cookieArgs = [], extra = []) {
  const ytdlp = resolveBin("yt-dlp", "/opt/homebrew/bin/yt-dlp");
  if (!ytdlp)
    throw new Error(
      "missing yt-dlp; install `yt-dlp` and ensure it is on PATH",
    );
  const args = [
    "--dump-json",
    "--no-download",
    ...cookieArgs,
    ...extra,
    url,
  ];
  const r = await run(ytdlp, args);
  if (r.code !== 0) throw new Error(r.out.trim() || "yt-dlp metadata failed");
  // yt-dlp may mix stderr progress info with stdout JSON;
  // extract the JSON object (starts with "{" ) from the combined output.
  let jsonStr = r.out.trim();
  const jsonStart = jsonStr.indexOf("{");
  if (jsonStart >= 0) {
    const jsonEnd = jsonStr.lastIndexOf("}") + 1;
    jsonStr = jsonStr.slice(jsonStart, jsonEnd);
  }
  let info;
  try {
    info = JSON.parse(jsonStr);
  } catch {
    return {};
  }
  return {
    uploadDate: info.upload_date || null,
    title: (info.title || null)?.slice(0, 200),
    id: info.id || null,
    viewCount: String(info.view_count || "0"),
    likeCount: String(info.like_count || "0"),
    uploader: info.uploader || "Unknown",
    duration: String(info.duration || "0"),
    webpageUrl: info.webpage_url || url,
    tags: info.tags || [],
    chapters: normalizeChapters(info.chapters),
  };
}

function formatDurationHMS(totalSeconds) {
  const s = Math.max(0, Math.round(Number(totalSeconds) || 0));
  const h = Math.floor(s / 3600);
  const m = Math.floor((s % 3600) / 60);
  const sec = s % 60;
  if (h > 0) return `${h}:${String(m).padStart(2, "0")}:${String(sec).padStart(2, "0")}`;
  return `${m}:${String(sec).padStart(2, "0")}`;
}

async function saveTranscriptToFile({ text, url, transcriptDir, meta, filename, sections }) {
  if (!meta) {
    try {
      meta = await getVideoMeta(url);
    } catch(e) {
      debug(`getVideoMeta failed: ${e.message}`);
      meta = { id: extractYouTubeId(url), title: null };
    }
  }
  const fname = filename || buildTranscriptFilename(meta);
  const dir = path.resolve(transcriptDir);
  debug(`Creating directory: ${dir}`);
  fs.mkdirSync(dir, { recursive: true });
  const fullPath = path.join(dir, fname);

  const frontmatter = [
    "---",
    `title: "${(meta.title || "video").replace(/"/g, '\\"')}"`,
    `date: ${meta.uploadDate ? `${meta.uploadDate.slice(0, 4)}-${meta.uploadDate.slice(4, 6)}-${meta.uploadDate.slice(6, 8)}` : new Date().toISOString().split("T")[0]}`,
    `id: ${meta.id}`,
    `url: ${meta.webpageUrl}`,
    `uploader: "${(meta.uploader || "").replace(/"/g, '\\"')}"`,
    `likes: ${meta.likeCount}`,
    `views: ${meta.viewCount}`,
    `duration: "${formatDurationHMS(meta.duration)}"`,
    `duration_seconds: ${Number(meta.duration) || 0}`,
    ...(meta.tags?.length ? [`tags:`, ...meta.tags.map((t) => `  - ${t}`)] : []),
    "---",
    "",
  ].join("\n");

  const chaptersSection = sections ? formatChapters(meta.chapters) : "";
  let body = "";
  if (chaptersSection) body += "\n" + chaptersSection + "\n";
  body += String(text || "").trimEnd() + "\n";
  fs.writeFileSync(fullPath, frontmatter + body, "utf8");
  debug(`Saved transcript to: ${fullPath}`);
  return fullPath;
}

function cleanSegments(segments, { keepBrackets } = {}) {
  // Retained for backward compatibility; cleanSegmentsWithOffset is preferred.
  return cleanSegmentsWithOffset(segments, { keepBrackets }).map((s) => s.text);
}

function toParagraph(segments, { keepBrackets } = {}) {
  return cleanSegmentsWithOffset(segments, { keepBrackets })
    .map((s) => s.text)
    .join(" ")
    .replace(/\s+/g, " ")
    .trim();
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

function parseSrt(text) {
  const lines = String(text).split(/\r?\n/);
  const segments = [];
  let currStart = 0;
  let currText = [];

  for (const line of lines) {
    const l = line.trim();
    if (!l) {
      if (currText.length > 0) {
        segments.push({ offset: currStart, text: currText.join(" ") });
        currText = [];
      }
      continue;
    }
    if (/^\d+$/.test(l)) continue;
    if (l.includes("-->")) {
      const [start] = l.split("-->");
      currStart = parseTime(start.trim());
      continue;
    }
    currText.push(l);
  }
  if (currText.length > 0) {
    segments.push({ offset: currStart, text: currText.join(" ") });
  }
  return segments;
}

function parseVtt(text) {
  const lines = String(text).split(/\r?\n/);
  const segments = [];
  let currStart = 0;
  for (const line of lines) {
    const l = line.trim();
    if (!l) continue;
    if (l === "WEBVTT" || l.startsWith("Kind:") || l.startsWith("Language:"))
      continue;
    if (/^(align|position|size|line):/i.test(l)) continue;
    if (l.includes("-->")) {
      currStart = parseTime(l.split("-->")[0].trim());
      continue;
    }
    // Remove inline timestamps like "<00:00:00.000>"
    const cleaned = l.replace(/<\d{2}:\d{2}:\d{2}\.\d{3}>/g, "").trim();
    if (cleaned) segments.push({ offset: currStart, text: cleaned });
  }
  return segments;
}

async function ytDlpSubtitlesToTemp({ url, lang, ytdlpPath, extra, cookieArgs = [] }) {
  const ytdlp = ytdlpPath || resolveBin("yt-dlp", "/opt/homebrew/bin/yt-dlp");
  if (!ytdlp)
    throw new Error(
      "missing yt-dlp; install `yt-dlp` and ensure it is on PATH",
    );

  const tmpDir = fs.mkdtempSync(path.join(os.tmpdir(), "vtd-subs-"));
  const outTemplate = path.join(tmpDir, "%(id)s.%(ext)s");

  const args = [];
  args.push(
    "--write-sub",
    "--write-auto-sub",
    "--skip-download",
    "--sub-lang",
    lang,
    "-o",
    outTemplate,
    ...cookieArgs,
  );
  if (extra?.length) args.push(...extra);
  args.push(url);

  const r = await run(ytdlp, args);
  if (r.code !== 0) {
    fs.rmSync(tmpDir, { recursive: true, force: true });
    throw new Error(r.out.trim() || "yt-dlp subtitle download failed");
  }

  const files = fs
    .readdirSync(tmpDir)
    .map((f) => path.join(tmpDir, f))
    .filter((f) => /\.(vtt|srt|ass|ttml)$/i.test(f))
    .sort((a, b) => fs.statSync(b).mtimeMs - fs.statSync(a).mtimeMs);

  if (files.length === 0) {
    fs.rmSync(tmpDir, { recursive: true, force: true });
    throw new Error(`no subtitles found (lang=${lang})`);
  }

  return { tmpDir, subtitlePath: files[0] };
}

async function downloadTranscript({
  url,
  lang,
  timestamps,
  sections,
  keepBrackets,
  extra,
  toFile,
  transcriptDir,
  meta,
  filename,
  silent,
  cookieArgs = [],
}) {
  if (!url) throw new Error("missing url");

  // Fetch metadata once: chapters drive sectioning, and meta drives filename + frontmatter.
  if (!meta) {
    try {
      meta = await getVideoMeta(url, cookieArgs, extra);
    } catch (e) {
      debug(`getVideoMeta failed: ${e.message}`);
      meta = { id: extractYouTubeId(url), title: null };
    }
  }

  // Fetch transcript segments with offsets normalized to milliseconds.
  // Preferred: youtube-transcript-plus (fast, no files). Fallback: yt-dlp subtitles.
  let segments = [];
  if (isYouTubeUrl(url)) {
    const id = extractYouTubeId(url);
    if (id) {
      try {
        segments = await fetchYoutubeSegments(id, lang);
      } catch (e) {
        debug(`youtube transcript fetch failed: ${e.message}; falling back to yt-dlp`);
      }
    }
  }
  if (segments.length === 0) {
    segments = await fetchYtDlpSegments(url, lang, extra, cookieArgs);
  }
  if (segments.length === 0) throw new Error("empty transcript");

  const cleaned = cleanSegmentsWithOffset(segments, { keepBrackets });
  if (cleaned.length === 0) throw new Error("empty transcript after cleaning");

  // Body format priority: --timestamps > --sections (chaptered) > single clean paragraph.
  const body = bodyFromCleaned(cleaned, {
    timestamps,
    sections,
    chapters: meta.chapters,
  });

  if (toFile) {
    const filePath = await saveTranscriptToFile({
      text: body,
      url,
      transcriptDir,
      meta,
      filename,
      sections,
    });
    if (!silent)
      process.stdout.write(
        `The transcript is extensive. It's saved to: ${filePath}\n`,
      );
    return filePath;
  } else {
    process.stdout.write(body + "\n");
    return null;
  }
}

async function cmdTranscript(opts) {
  try {
    await downloadTranscript(opts);
  } catch (e) {
    die(e.message);
  }
}

// ── List (batch) support: transcribe a youtube-curated ./lists/<name>.md ─────

function listSlugFrom(nameOrPath) {
  return (
    (path.basename(nameOrPath, ".md") || "list")
      .replace(/[^a-z0-9-]+/gi, "-")
      .toLowerCase()
      .slice(0, 60) || "list"
  );
}

function resolveListPath(name, invokedPwd) {
  if (!name) return null;
  if (path.isAbsolute(name) || name.includes(path.sep) || name.includes("/")) {
    return fs.existsSync(name) ? name : fs.existsSync(name + ".md") ? name + ".md" : null;
  }
  const base = path.join(invokedPwd, "lists", name);
  if (fs.existsSync(base)) return base;
  if (fs.existsSync(base + ".md")) return base + ".md";
  return null;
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
    const m = line.match(/\[([^\]]+)\]\((https?:\/\/[^\s)]+)\)/);
    if (!m) continue;
    entries.push({
      title: m[1].replace(/^\*\*|\*\*$/g, "").trim(),
      url: m[2],
      id: extractYouTubeId(m[2]) || "",
    });
  }
  return entries;
}

function findExistingTranscript(dir, videoId) {
  if (!videoId || !fs.existsSync(dir)) return null;
  const esc = videoId.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const re = new RegExp(`^${esc}__.*\\.md$`);
  const hit = fs.readdirSync(dir).filter((f) => re.test(f));
  return hit.length ? path.join(dir, hit[0]) : null;
}

async function cmdTranscriptList({ list, lang, timestamps, sections, keepBrackets, extra, force, limit, invokedPwd, cookieArgs = [] }) {
  const listPath = resolveListPath(list, invokedPwd);
  if (!listPath) die(`list not found: ${list} (looked in ./lists/${list}.md)`);
  const picks = parseListSection(fs.readFileSync(listPath, "utf8"), "Picks");
  if (!picks.length) die(`no '## Picks' entries found in ${listPath}`);

  const slug = listSlugFrom(listPath);
  const dir = path.join(invokedPwd, "transcripts", slug);
  fs.mkdirSync(dir, { recursive: true });

  const targets = limit ? picks.slice(0, Number(limit)) : picks;
  const total = targets.length;
  let done = 0,
    skipped = 0;
  const failed = [];
  const rows = [];

  for (let i = 0; i < total; i++) {
    const p = targets[i];
    const label = `[${i + 1}/${total}] ${p.title || p.url}`;
    const existing = force ? null : findExistingTranscript(dir, p.id);
    if (existing) {
      skipped++;
      process.stderr.write(`${label} — skipped (exists)\n`);
      rows.push({ ...p, status: "skipped", file: path.basename(existing) });
      continue;
    }
    process.stderr.write(`${label} …\n`);
    try {
      const titleSlug = slugifyForFile(p.title || "video").slice(0, 60);
      const fname = `${p.id || "noid"}__${titleSlug}.md`;
      const saved = await downloadTranscript({
        url: p.url,
        lang,
        timestamps,
        sections,
        keepBrackets,
        extra,
        toFile: true,
        transcriptDir: dir,
        filename: fname,
        silent: true,
        cookieArgs,
      });
      done++;
      process.stderr.write(`  ✓ ${path.basename(saved)}\n`);
      rows.push({ ...p, status: "done", file: path.basename(saved) });
    } catch (e) {
      const shortErr = (e.message || "")
        .split("\n")
        .map((s) => s.trim())
        .filter(Boolean)
        .pop() || "failed";
      failed.push({ ...p, error: shortErr });
      process.stderr.write(`  ✗ ${shortErr}\n`);
      rows.push({ ...p, status: `failed: ${shortErr}`, file: "" });
    }
  }

  const idx = [
    `# ${slug} — transcripts`,
    `_Generated ${new Date().toISOString().split("T")[0]} · ${done} done · ${skipped} skipped · ${failed.length} failed_`,
    "",
    "| # | Title | Status | File |",
    "|---|---|---|---|",
    ...rows.map((r, i) => `| ${i + 1} | ${r.title} | ${r.status} | ${r.file || "-"} |`),
  ];
  fs.writeFileSync(path.join(dir, "INDEX.md"), idx.join("\n") + "\n", "utf8");

  process.stderr.write(`\nDone: ${done} transcribed · ${skipped} skipped · ${failed.length} failed.\n`);
  if (failed.length) {
    process.stderr.write("Failures:\n");
    failed.forEach((f) => process.stderr.write(`  - ${f.title || f.url}: ${f.error}\n`));
  }
  process.stderr.write(`Index: ${path.join(dir, "INDEX.md")}\n`);
  if (failed.length) process.exit(1);
}

async function cmdSearch({
  query,
  limit,
  lang,
  timestamps,
  sections,
  keepBrackets,
  extra,
  toFile,
  transcriptDir,
  cookieArgs = [],
}) {
  if (!query) die("missing query");
  let searchLimit = limit ? Number(limit) : 1;

  // Auto-detect "top N" in query
  const topMatch = query.match(/top\s*(\d+)/i);
  if (topMatch && !limit) {
    searchLimit = Number(topMatch[1]);
  }

  const ytdlp = resolveBin("yt-dlp", "/opt/homebrew/bin/yt-dlp");
  if (!ytdlp) die("missing yt-dlp");

  // ytsearchN:query
  const searchArg = `ytsearch${searchLimit}:${query}`;
  const args = [
    "--dump-json",
    "--no-download",
    searchArg,
  ];

  console.error(`Searching for: "${query}" (limit: ${searchLimit})...`);

  const r = await run(ytdlp, args);
  if (r.code !== 0) die("search failed: " + r.out);

  // --dump-json prints one JSON object per video, each on its own line
  const lines = r.out
    .split("\n")
    .map((s) => s.trim())
    .filter(Boolean);

  if (lines.length === 0) {
    console.error("No videos found.");
    return;
  }

  console.error(`Found ${lines.length} videos. Processing...`);

  for (const raw of lines) {
    let info;
    try { info = JSON.parse(raw); } catch { continue; }
    const uploadDate = info.upload_date || null;
    const title = (info.title || null)?.slice(0, 200);
    const id = info.id;
    const meta = { uploadDate, title, id, uploader: info.uploader || "Unknown", chapters: normalizeChapters(info.chapters) };
    const url = `https://www.youtube.com/watch?v=${id}`;

    console.error(`Processing [${id}] ${title}...`);
    try {
      await downloadTranscript({
        url,
        lang,
        timestamps,
        sections,
        keepBrackets,
        extra,
        toFile: true, // Default to file for search results as per user intent
        transcriptDir,
        meta,
        cookieArgs,
      });
    } catch (e) {
      console.error(`Failed to process ${url}: ${e.message}`);
    }
  }
}

async function cmdChapters({ url, cookieArgs = [], extra = [] }) {
  if (!url) die("missing --url");
  let meta;
  try {
    meta = await getVideoMeta(url, cookieArgs, extra);
  } catch (e) {
    die(e.message);
  }
  if (!meta.chapters || meta.chapters.length === 0) {
    die("No chapters found for this video.");
  }
  process.stdout.write(formatChapters(meta.chapters));
}

async function cmdSubs({ url, lang, outputDir, extra, cookieArgs = [] }) {
  if (!url) die("missing --url");

  const { tmpDir, subtitlePath } = await ytDlpSubtitlesToTemp({
    url,
    lang,
    extra,
    cookieArgs,
  });

  try {
    const out = path.resolve(outputDir);
    fs.mkdirSync(out, { recursive: true });
    const dest = path.join(out, path.basename(subtitlePath));
    fs.copyFileSync(subtitlePath, dest);
    process.stdout.write(dest + "\n");
  } finally {
    fs.rmSync(tmpDir, { recursive: true, force: true });
  }
}

async function cmdDownload({ url, outputDir, extra, cookieArgs = [] }) {
  if (!url) die("missing --url");
  const ytdlp = resolveBin("yt-dlp", "/opt/homebrew/bin/yt-dlp");
  if (!ytdlp) die("missing yt-dlp; install `yt-dlp` and ensure it is on PATH");

  const out = path.resolve(outputDir);
  fs.mkdirSync(out, { recursive: true });

  const args = [];

  // `--print after_move:filepath` gives the final path after merges/remux.
  args.push(
    "-P",
    out,
    "-o",
    "%(title).200B (%(id)s).%(ext)s",
    "-S",
    "res,ext:mp4:m4a,tbr",
    "--print",
    "after_move:filepath",
    ...cookieArgs,
  );
  if (extra?.length) args.push(...extra);
  args.push(url);

  const r = await run(ytdlp, args);
  if (r.code !== 0) die(r.out.trim() || "yt-dlp download failed");

  const lines = r.out.split("\n").map((l) => l.trim());
  const filePath = lines.find((l) => l.startsWith("/") && fs.existsSync(l));
  if (!filePath)
    die(r.out.trim() || "could not determine downloaded file path");
  process.stdout.write(path.resolve(filePath) + "\n");
}

async function cmdAudio({ url, outputDir, extra, cookieArgs = [] }) {
  if (!url) die("missing --url");
  const ytdlp = resolveBin("yt-dlp", "/opt/homebrew/bin/yt-dlp");
  if (!ytdlp) die("missing yt-dlp; install `yt-dlp` and ensure it is on PATH");
  const ffmpeg = resolveBin("ffmpeg", "/opt/homebrew/bin/ffmpeg");
  if (!ffmpeg)
    die("missing ffmpeg; install `ffmpeg` (needed for audio extraction)");

  const out = path.resolve(outputDir);
  fs.mkdirSync(out, { recursive: true });

  const args = [];

  args.push(
    "--ffmpeg-location",
    ffmpeg,
    "-P",
    out,
    "-o",
    "%(title).200B (%(id)s).%(ext)s",
    "-x",
    "--audio-format",
    "mp3",
    "--print",
    "after_move:filepath",
    ...cookieArgs,
  );
  if (extra?.length) args.push(...extra);
  args.push(url);

  const r = await run(ytdlp, args);
  if (r.code !== 0) die(r.out.trim() || "yt-dlp audio failed");

  const lines = r.out.split("\n").map((l) => l.trim());
  const filePath = lines.find((l) => l.startsWith("/") && fs.existsSync(l));
  if (!filePath)
    die(r.out.trim() || "could not determine downloaded file path");
  process.stdout.write(path.resolve(filePath) + "\n");
}

async function cmdFormats({ url, extra, cookieArgs = [] }) {
  if (!url) die("missing --url");
  const ytdlp = resolveBin("yt-dlp", "/opt/homebrew/bin/yt-dlp");
  if (!ytdlp) die("missing yt-dlp; install `yt-dlp` and ensure it is on PATH");

  // Print raw yt-dlp format table; user picks `--format <id>` for downloads.
  const args = ["-F", ...cookieArgs];
  if (extra?.length) args.push(...extra);
  args.push(url);

  const r = await run(ytdlp, args);
  if (r.code !== 0) die(r.out.trim() || "yt-dlp formats failed");
  process.stdout.write(r.out);
}

function usage() {
  const rel = path.relative(process.cwd(), path.join(__dirname, "vtd.js"));
  return [
    "usage:",
    `  ${rel} transcript --url 'https://…' [--lang en] [--timestamps] [--sections] [--keep-brackets] [--no-file] [--transcript-dir .] [--cookies] [-- <yt-dlp extra…>]`,
    `  ${rel} transcript --list <name|file> [--lang en] [--limit N] [--force] [--sections] [--cookies]   # transcribe a youtube list's ## Picks`,
    `  ${rel} search     'query' [--limit 3] [--lang en] [--timestamps] [--transcript-dir .] [--cookies]`,
    `  ${rel} download   --url 'https://…' [--output-dir ~/Downloads] [--cookies] [-- <yt-dlp extra…>]`,
    `  ${rel} audio      --url 'https://…' [--output-dir ~/Downloads] [--cookies] [-- <yt-dlp extra…>]`,
    `  ${rel} subs       --url 'https://…' [--output-dir ~/Downloads] [--lang en] [--cookies] [-- <yt-dlp extra…>]`,
    `  ${rel} formats    --url 'https://…' [--cookies] [-- <yt-dlp extra…>]`,
    `  ${rel} chapters   --url 'https://…' [--cookies]`,
    `  ${rel} cookies    set <browser> [profile]     # persist ~/.config/vtd-skill/config.json`,
    `  ${rel} cookies    show                        # show current cookie config`,
    "",
    "  --cookies: read browser profile from config (~/.config/vtd-skill/config.json)",
    "              or pass a browser spec directly: --cookies chrome:Profile 1",
    "              use --cookies false to disable (overrides config)",
  ].join("\n");
}

async function main() {
  const { positional, opts } = parseArgs(process.argv.slice(2));
  const cmd = positional[0];

  if (!cmd || cmd === "help" || cmd === "-h" || cmd === "--help") {
    process.stdout.write(usage() + "\n");
    return;
  }

  const url = opts.url ? opts.url.replace(/['"`]+/g, "").trim() : undefined;
  const lang = opts.lang || "en";
  const outputDir = opts["output-dir"] || path.join(os.homedir(), "Downloads");

  const timestamps = Boolean(opts.timestamps);
  const sections = Boolean(opts.sections);
  const keepBrackets = Boolean(opts["keep-brackets"]);
  const extra = opts.extra || [];
  const invokedPwd = process.env.VTD_INVOKED_PWD || process.cwd();
  const transcriptDir =
    typeof opts["transcript-dir"] === "string"
      ? path.resolve(invokedPwd, opts["transcript-dir"])
      : path.join(invokedPwd, "transcripts");

  const toFileArg = opts["to-file"];
  let toFile = true; // Default

  if (opts["no-file"] || opts["no-to-file"]) {
    toFile = false;
  } else if (toFileArg !== undefined) {
    // Handle --to-file false / --to-file=false
    if (toFileArg === "false" || toFileArg === false) {
      toFile = false;
    } else {
      toFile = Boolean(toFileArg);
    }
  }

  // Always log where we intend to save if toFile is true, for debugging
  if (toFile) {
    // We can't log to stdout as it might break piping, so use stderr
    // But only if we want verbose feedback. For now, rely on final message.
    // However, we'll use our debug function.
    debug(`toFile=true. Target directory: ${transcriptDir}`);
  } else {
    debug(`toFile=false. Outputting to stdout.`);
  }

  const limit = opts.limit;

  // Resolve cookie args once: --cookies flag > config file > env > none.
  // Injects --cookies-from-browser into yt-dlp calls for age-restricted videos.
  const cookies = cookieArgs(opts);

  if (cmd === "transcript") {
    if (opts.list) {
      if (opts.list === true)
        die("transcript --list needs a name or path (e.g. --list rust-async)");
      await cmdTranscriptList({
        list: opts.list,
        lang,
        timestamps,
        sections,
        keepBrackets,
        extra,
        force: Boolean(opts.force),
        limit: opts.limit,
        invokedPwd,
        cookieArgs: cookies,
      });
      return;
    }
    await cmdTranscript({
      url,
      lang,
      timestamps,
      sections,
      keepBrackets,
      extra,
      toFile,
      transcriptDir,
      cookieArgs: cookies,
    });
    return;
  }
  if (cmd === "search") {
    const query = positional[1] || opts.query;
    await cmdSearch({
      query,
      limit,
      lang,
      timestamps,
      sections,
      keepBrackets,
      extra,
      toFile,
      transcriptDir,
      cookieArgs: cookies,
    });
    return;
  }
  if (cmd === "download") {
    await cmdDownload({ url, outputDir, extra, cookieArgs: cookies });
    return;
  }
  if (cmd === "audio") {
    await cmdAudio({ url, outputDir, extra, cookieArgs: cookies });
    return;
  }
  if (cmd === "subs") {
    await cmdSubs({ url, lang, outputDir, extra, cookieArgs: cookies });
    return;
  }
  if (cmd === "formats") {
    await cmdFormats({ url, extra, cookieArgs: cookies });
    return;
  }
  if (cmd === "chapters") {
    await cmdChapters({ url, cookieArgs: cookies, extra });
    return;
  }
  if (cmd === "cookies") {
    const sub = positional[1];
    if (sub === "show" || !sub) {
      const cfg = loadConfig();
      if (cfg.browser)
        console.log(`browser: ${cfg.browser}${cfg.profile ? ` profile: ${cfg.profile}` : ""}`);
      else
        console.log("no cookie config set. Use: vtd cookies set <browser> [profile]");
      return;
    }
    if (sub === "set") {
      const browser = positional[2];
      const profile = positional[3];
      if (!browser) die("usage: vtd cookies set <browser> [profile]");
      saveConfig({ browser, profile: profile || undefined });
      console.log(`Saved cookie config: browser=${browser}${profile ? ` profile=${profile}` : ""}`);
      console.log(`Config: ${CONFIG_FILE}`);
      return;
    }
    die(`unknown cookies subcommand: ${sub}\nusage: vtd cookies [set <browser> [profile] | show]`);
  }

  die(`unknown command: ${cmd}\n\n${usage()}`);
}

main().catch((e) => die(e?.stack || e?.message || String(e)));
