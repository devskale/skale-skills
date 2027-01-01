#!/usr/bin/env python3
"""Offline behaviour tests for vtd: whole command runs of scripts/vtd.js against a fake yt-dlp
and a fake youtube-transcript-plus, with a HOME of their own (no browser cookies, no network).

Run:  python3 tests/video-transcript-downloader/test_unit.py   (or via test.sh)
"""

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2] / "skills" / "video-transcript-downloader"
WATCH = "https://www.youtube.com/watch?v="

# Answers from $FAKE/videos.json and logs every call to $FAKE/log.
FAKE_YTDLP = r'''#!/usr/bin/env python3
import json, os, re, sys
a, d = sys.argv[1:], os.environ["FAKE"]
open(d + "/log", "a").write(json.dumps(a) + "\n")
videos = json.load(open(d + "/videos.json"))
url = a[-1]
print("WARNING: {noise} on stderr", file=sys.stderr)
m = re.search(r"(?:v=|shorts/|^)([\w-]{11})(?:&|$)", url)
vid = m[1] if m else "vidvidvid00"
def info(i):
    return {"id": i, "title": "Title " + i, "uploader": "Chan", "upload_date": "20260101", "view_count": 5,
            "like_count": 1, "duration": 61, "language": "en", "webpage_url": "https://www.youtube.com/watch?v=" + i, **videos.get(i, {})}
if "--dump-json" in a:
    many = url.startswith("ytsearch") or "playlist?" in url or ("&list=" in url and "--no-playlist" not in a)
    for i in ["vidvidvid00", "vidvidvid01"] if many else [vid]:
        print(json.dumps(info(i)))
elif "--write-sub" in a:
    text = info(vid).get("vtt")
    if text == "": sys.exit(0)  # there are none
    if text is None: sys.exit("ERROR: no subtitles")
    tries = open(d + "/log").read().count("--write-sub")
    if tries <= info(vid).get("refuse", 0): sys.exit("ERROR: HTTP Error 429: Too Many Requests")
    lang = a[a.index("--sub-lang") + 1]
    open(a[a.index("-o") + 1].replace("%(id)s", vid).replace("%(ext)s", lang + ".vtt"), "w").write(text)
elif open(d + "/log").read().count("\n") <= info(vid).get("forbid", 0):
    sys.exit("ERROR: unable to download video data: HTTP Error 403: Forbidden")
elif "-f" in a and "--print" not in a:
    import wave
    w = wave.open(a[a.index("-o") + 1].replace("%(ext)s", "wav"), "wb")
    w.setnchannels(1); w.setsampwidth(2); w.setframerate(8000); w.writeframes(b"\1\0" * 8000); w.close()
elif "--print" in a:
    f = os.path.join(a[a.index("-P") + 1], "v.mp4"); open(f, "w").close(); print(f)
'''
# The fast path: captions of the video, or "text <lang>"; "fast": false = it fails.
FAKE_PACKAGE = r'''import fs from "node:fs";
export const YoutubeTranscript = { async fetchTranscript(id, { lang } = {}) {
  const v = JSON.parse(fs.readFileSync(process.env.FAKE + "/videos.json"))[id] || {};
  if (v.fast === false) throw new Error("no fast path");
  return (v.captions || [`text ${lang}`]).map((text, i) => ({ offset: i * 60, text }));
} };
'''


class Vtd(unittest.TestCase):
    def setUp(self):
        self.t = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.t)
        self.cwd = self.t / "cwd"
        (self.cwd / "lists").mkdir(parents=True)
        (self.t / "home").mkdir()
        # a copy, so that a wrongly resolved path cannot write into the repo
        shutil.copytree(SKILL / "scripts", self.t / "skill" / "scripts")
        shutil.copy(SKILL / "package.json", self.t / "skill")
        ytdlp = self.t / "env" / "bin" / "yt-dlp"
        ytdlp.parent.mkdir(parents=True)
        ytdlp.write_text(FAKE_YTDLP)
        ytdlp.chmod(0o755)
        pkg = self.t / "env" / "node" / "node_modules" / "youtube-transcript-plus"
        pkg.mkdir(parents=True)
        (pkg / "package.json").write_text('{"type": "module", "main": "i.js"}')
        (pkg / "i.js").write_text(FAKE_PACKAGE)
        self.videos({})

    def videos(self, videos):
        (self.t / "videos.json").write_text(json.dumps(videos))

    def run_vtd(self, *args, rc=0, **more):
        env = {"PATH": os.environ["PATH"], "HOME": str(self.t / "home"), "FAKE": str(self.t),
               "VTD_ENV_DIR": str(self.t / "env"), "VTD_INVOKED_PWD": str(self.cwd), "VTD_PAUSE": "0.01", **more}
        r = subprocess.run(["node", "scripts/vtd.js", *args], cwd=self.t / "skill", env=env,
                           capture_output=True, text=True, timeout=30)
        self.assertEqual(r.returncode, rc, r.stdout + r.stderr)
        self.assertNotIn("    at ", r.stderr, "stack trace")
        return r

    def text(self, vid="aaaaaaaaaaa", *args):
        return self.run_vtd("transcript", "--url", WATCH + vid, "--no-file", *args).stdout.strip()

    def calls(self):
        log = self.t / "log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def files(self, sub="transcripts"):
        return sorted(p.name for p in (self.cwd / sub).glob("*.md") if p.name != "INDEX.md")

    def pick_list(self, name, *lines):
        (self.cwd / "lists" / f"{name}.md").write_text("## Picks\n" + "\n".join(lines) + "\n## Excluded\n- [no](" + WATCH + "nnnnnnnnnnn)\n")


class TestText(Vtd):
    def test_short_captions_stay_intact(self):
        self.videos({"aaaaaaaaaaa": {"captions": ["So", "Some people say", "a", "that is a cat", "no", "no"]}})
        self.assertEqual(self.text(), "So Some people say a that is a cat no no")

    def test_noise_is_removed_unless_wanted(self):
        self.videos({"aaaaaaaaaaa": {"captions": ["[Music] <i>Hi</i> ♪", "it&amp;#39;s&nbsp;", "&#9999999;"]}})
        self.assertEqual(self.text(), "Hi it's &#9999999;")
        self.assertEqual(self.text("aaaaaaaaaaa", "--keep-brackets"), "[Music] Hi it's &#9999999;")

    def test_timestamps_and_sections(self):
        self.videos({"aaaaaaaaaaa": {"captions": ["one", "two"], "chapters": [
            {"start_time": 0, "title": "A"}, {"start_time": 50, "title": "B"}]}})
        self.assertEqual(self.text("aaaaaaaaaaa", "--timestamps"), "[0:00] one\n[1:00] two")
        self.assertEqual(self.text("aaaaaaaaaaa", "--sections"), "### 0:00 A\n\none\n\n### 0:50 B\n\ntwo")
        self.assertIn("- 0:50 B", self.run_vtd("chapters", "--url", WATCH + "aaaaaaaaaaa").stdout)

    def test_ytdlp_captions_only_cue_text(self):
        self.videos({"aaaaaaaaaaa": {"fast": False, "vtt": (
            "WEBVTT\n\nNOTE made by X\n\nSTYLE\n::cue { color: red }\n\n1\n00:01.000 --> 00:02.000\nHello\n\n"
            "2\n00:03.000 --> 00:04.000\n42\n")}})
        self.assertEqual(self.text(), "Hello 42")

    def test_ytdlp_rolling_captions_come_once(self):
        self.videos({"aaaaaaaaaaa": {"fast": False, "vtt": (
            "WEBVTT\n\n00:00:00.000 --> 00:00:01.000 align:start\n \nwell<00:00:00.500><c> then</c>\n\n"
            "00:00:01.000 --> 00:00:01.010\nwell then\n \n\n"
            "00:00:01.010 --> 00:00:02.000\nwell then\nnext<00:00:01.500><c> line</c>\n")}})
        self.assertEqual(self.text(), "well then next line")


class TestLanguage(Vtd):
    GERMAN = {"language": "de", "automatic_captions": {"en": [], "de": [], "de-orig": []}}

    def test_default_is_the_language_of_the_video(self):
        self.videos({"aaaaaaaaaaa": self.GERMAN})
        self.assertEqual(self.text(), "text de")
        self.assertEqual(self.text("aaaaaaaaaaa", "--lang", "en"), "text en")

    def test_ytdlp_gets_the_original_track(self):
        self.videos({"aaaaaaaaaaa": {**self.GERMAN, "fast": False, "vtt": "WEBVTT\n\n00:01.000 --> 00:02.000\nHallo\n"}})
        self.assertEqual(self.text(), "Hallo")
        call = self.calls()[-1]
        self.assertEqual(call[call.index("--sub-lang") + 1], "de-orig")

    def test_written_captions_before_automatic_ones(self):
        self.videos({"aaaaaaaaaaa": {"language": "en", "subtitles": {"en-GB": []}, "automatic_captions": {"en": []}}})
        self.assertEqual(self.text(), "text en-GB")

    def test_unknown_language_falls_back_to_english(self):
        self.videos({"aaaaaaaaaaa": {"language": None, "subtitles": {"ar": [], "en": [], "live_chat": []}}})
        self.assertEqual(self.text(), "text en")


class TestFiles(Vtd):
    def save(self, vid, *args):
        return self.run_vtd("transcript", "--url", WATCH + vid, *args).stdout

    def test_second_language_gets_its_own_file(self):
        self.save("aaaaaaaaaaa")
        self.save("aaaaaaaaaaa", "--lang", "de")
        self.assertEqual(self.files(), ["2026-01-01_chan_title-aaaaaaaaaaa.md", "2026-01-01_chan_title-aaaaaaaaaaa_de.md"])

    def test_existing_transcript_is_kept_without_force(self):
        self.save("aaaaaaaaaaa")
        file = self.cwd / "transcripts" / self.files()[0]
        file.write_text(file.read_text() + "my notes\n")
        self.assertIn("kept", self.save("aaaaaaaaaaa"))
        self.assertIn("my notes", file.read_text())
        self.save("aaaaaaaaaaa", "--force")
        self.assertNotIn("my notes", file.read_text())
        self.assertEqual(len(self.files()), 1)

    def test_titles_in_other_scripts_and_same_titles(self):
        self.videos({"jjjjjjjjjj1": {"title": "機械学習"}, "jjjjjjjjjj2": {"title": "深層学習"},
                     "sssssssssS1": {"title": "Same"}, "sssssssssS2": {"title": "Same"}, "llllllllll1": {"title": "習" * 200}})
        for vid in ("jjjjjjjjjj1", "jjjjjjjjjj2", "sssssssssS1", "sssssssssS2", "llllllllll1"):
            self.save(vid)
        self.assertEqual(len(self.files()), 5)
        self.assertIn("2026-01-01_chan_機械学習.md", self.files())
        self.assertIn("2026-01-01_chan_same_sssssssssS2.md", self.files())

    def test_frontmatter_is_valid(self):
        tags, title = ["a: b", "#x", "*y", 'say "hi"'], 'A "b" \\ c'
        self.videos({"aaaaaaaaaaa": {"tags": tags, "title": title, "language": "de"}})
        self.save("aaaaaaaaaaa")
        head = (self.cwd / "transcripts" / self.files()[0]).read_text().split("---\n")[1]
        self.assertEqual(json.loads(re.search("^title: (.*)$", head, re.M)[1]), title)
        self.assertEqual([json.loads(t) for t in re.findall("^  - (.*)$", head, re.M)], tags)
        for line in (f"url: {WATCH}aaaaaaaaaaa", "language: de", "views: 5", 'duration: "1:01"'):
            self.assertIn(line + "\n", head)

    def test_link_from_a_playlist_is_one_video(self):
        self.save("aaaaaaaaaaa&list=PLx")
        self.assertEqual(self.files(), ["2026-01-01_chan_title-aaaaaaaaaaa.md"])
        self.run_vtd("download", "--url", WATCH + "aaaaaaaaaaa&list=PLx")
        self.assertIn("--no-playlist", self.calls()[-1])

    def test_a_real_playlist_is_refused(self):
        r = self.run_vtd("transcript", "--url", "https://www.youtube.com/playlist?list=PLx", rc=1)
        self.assertIn("several videos", r.stderr)

    def test_refused_download_is_tried_again(self):
        for refused, rc in ((2, 0), (3, 1)):
            self.videos({"aaaaaaaaaaa": {"forbid": refused}})
            (self.t / "log").unlink(missing_ok=True)
            self.run_vtd("audio", "--url", WATCH + "aaaaaaaaaaa", "--output-dir", "out", rc=rc)
            self.assertEqual(len(self.calls()), 3)

    def test_relative_directories_start_where_the_user_is(self):
        out = self.run_vtd("download", "--url", WATCH + "aaaaaaaaaaa", "--output-dir", "./out", "--", "-f", "137").stdout
        self.assertEqual(out.strip(), str(self.cwd / "out" / "v.mp4"))
        self.assertIn("137", self.calls()[-1])
        self.save("aaaaaaaaaaa", "--transcript-dir", "t")
        self.assertEqual(len(self.files("t")), 1)


class TestList(Vtd):
    def test_brackets_shorts_and_excluded(self):
        self.pick_list("b", f"- [**Rust [4K] talk**]({WATCH}aaaaaaaaaa1) — C",
                       "- [ ] [**Short**](https://www.youtube.com/shorts/sssssssssss) — C")
        self.assertIn("2 transcribed", self.run_vtd("transcript", "--list", "b").stderr)
        self.assertEqual(self.files("transcripts/b"), ["aaaaaaaaaa1__rust-4k-talk.md", "sssssssssss__short.md"])
        self.assertIn("2 skipped", self.run_vtd("transcript", "--list", "lists/b.md").stderr)

    def test_other_language_is_not_skipped(self):
        self.pick_list("b", f"- [A]({WATCH}aaaaaaaaaa1)")
        self.run_vtd("transcript", "--list", "b")
        for done in ("1 transcribed", "1 skipped"):
            self.assertIn(done, self.run_vtd("transcript", "--list", "b", "--lang", "de").stderr)
        self.assertEqual(self.files("transcripts/b"), ["aaaaaaaaaa1__a.md", "aaaaaaaaaa1__a_de.md"])

    def test_lists_in_other_scripts_have_their_own_folder(self):
        for name in ("機械学習", "深層学習"):
            self.pick_list(name, f"- [A]({WATCH}aaaaaaaaaa1)")
            self.run_vtd("transcript", "--list", name)
            self.assertEqual(len(self.files(f"transcripts/{name}")), 1)

    def test_one_failure_does_not_stop_the_rest(self):
        self.videos({"aaaaaaaaaa1": {"fast": False}})
        self.pick_list("b", f"- [A | x]({WATCH}aaaaaaaaaa1)", f"- [B]({WATCH}aaaaaaaaaa2)")
        r = self.run_vtd("transcript", "--list", "b", rc=1)
        self.assertIn("1 transcribed · 0 skipped · 1 failed", r.stderr)
        self.assertIn("| 1 | A \\| x | failed: ERROR: no subtitles | - |", (self.cwd / "transcripts/b/INDEX.md").read_text())


    def refuse(self, times, videos):
        """yt-dlp refuses the first `times` requests for captions with 429."""
        vtt = "WEBVTT\n\n00:01.000 --> 00:02.000\nsubs\n"
        ids = [f"aaaaaaaaaa{i}" for i in range(videos)]
        self.videos({i: {"fast": False, "vtt": vtt, "refuse": times} for i in ids})
        self.pick_list("b", *(f"- [V{i}]({WATCH}{i})" for i in ids))

    def test_refused_video_is_tried_again(self):
        self.refuse(1, 2)
        r = self.run_vtd("transcript", "--list", "b")
        self.assertIn("429", r.stderr)
        self.assertIn("2 transcribed · 0 skipped · 0 failed", r.stderr)

    def test_batch_stops_when_youtube_keeps_refusing(self):
        self.refuse(6, 5)
        r = self.run_vtd("transcript", "--list", "b", rc=1)
        self.assertIn("Stopped", r.stderr)
        self.assertIn("3 failed · 2 open", r.stderr)
        self.assertIn("5 transcribed", self.run_vtd("transcript", "--list", "b").stderr)

    def test_index_shows_the_whole_list(self):
        self.pick_list("b", *(f"- [V{i}]({WATCH}aaaaaaaaaa{i})" for i in range(3)))
        index = self.cwd / "transcripts/b/INDEX.md"
        self.run_vtd("transcript", "--list", "b", "--limit", "2")
        self.assertIn("| 3 | V2 | open | - |", index.read_text())
        self.run_vtd("transcript", "--list", "b")
        self.run_vtd("transcript", "--list", "b", "--limit", "1")
        self.assertIn("| 3 | V2 | exists | aaaaaaaaaa2__v2.md |", index.read_text())


class TestSearch(Vtd):
    def test_files_have_full_frontmatter(self):
        self.run_vtd("search", "top 2 foo")
        self.assertEqual(self.calls()[0][-1], "ytsearch2:top 2 foo")
        self.assertEqual(len(self.files()), 2)
        self.assertIn(f"url: {WATCH}vidvidvid00\n", (self.cwd / "transcripts" / self.files()[0]).read_text())

    def test_no_file(self):
        self.assertIn("text en", self.run_vtd("search", "foo", "--no-file").stdout)
        self.assertEqual(self.files(), [])

    def test_failures_are_reported(self):
        self.videos({"vidvidvid00": {"fast": False}})
        self.assertIn("1 of 2 transcripts failed", self.run_vtd("search", "foo", rc=1).stderr)


class TestArguments(Vtd):
    def test_forms_that_work(self):
        self.assertEqual(self.text("aaaaaaaaaaa", "--lang=de"), "text de")
        self.assertEqual(self.run_vtd("transcript", "--no-file", WATCH + "aaaaaaaaaaa").stdout, "text en\n")
        self.run_vtd("search", "--timestamps", "my query")
        self.assertEqual(self.calls()[-1][-1], "ytsearch1:my query")

    def test_mistakes_are_errors(self):
        url = WATCH + "aaaaaaaaaaa"
        self.pick_list("b", f"- [A]({url})")
        for args, message in (
            (["transcript", "--url", url, "--bogus"], "--bogus"),
            (["download", "--url", url, "--lang", "de"], "does not know --lang"),
            (["transcript", "--url"], "--url needs a value"),
            (["transcript"], "missing --url"),
            (["transcript", "--list", "b", "--limit", "abc"], "--limit abc"),
            (["transcript", "--list", "b", "--no-file"], "--no-file"),
            (["nonsense"], "unknown command"),
        ):
            with self.subTest(args=args):
                self.assertIn(message, self.run_vtd(*args, rc=2).stderr)
        self.assertEqual(self.calls(), [])


class TestCookies(Vtd):
    """The identity of a browser is attached only on request, and always announced."""

    def cookies(self, *args):
        before = len(self.calls())
        self.videos({"aaaaaaaaaaa": {"vtt": "WEBVTT\n\n00:01.000 --> 00:02.000\nsubs\n"}})
        r = self.run_vtd("transcript", "--no-file", "--url", WATCH + "aaaaaaaaaaa", *args)
        used = {c[c.index("--cookies-from-browser") + 1] if "--cookies-from-browser" in c else None for c in self.calls()[before:]}
        self.assertEqual(len(used), 1, "all calls run under the same identity")
        spec = used.pop()
        self.assertEqual(f"cookies: {spec} — " in r.stderr, spec is not None)
        # the fast path cannot send cookies
        self.assertEqual(r.stdout, "subs\n" if spec else "text en\n")
        return spec

    def test_without_configuration_it_stops(self):
        self.assertIn("no browser configured", self.run_vtd("transcript", "--url", WATCH + "aaaaaaaaaaa", "--cookies", rc=2).stderr)
        self.assertEqual(self.calls(), [])

    def test_configuration_and_inline(self):
        self.run_vtd("cookies", "set", "chrome", "Profile 2")
        self.assertIn("Profile 2", self.run_vtd("cookies", "show").stdout)
        self.assertIsNone(self.cookies())
        self.assertIsNone(self.cookies("--cookies", "false"))
        self.assertEqual(self.cookies("--cookies"), "chrome:Profile 2")
        self.assertEqual(self.cookies("--cookies", "firefox"), "firefox")
        self.assertEqual(self.cookies("--cookies=chrome:Profile 5"), "chrome:Profile 5")


class TestTranscribe(Vtd):
    """Speech recognition for videos without captions, against a fake speech server."""

    WORDS = [{"word": w, "start": i * 30, "end": i * 30 + 1} for i, w in enumerate(["Hallo", "Welt.", "Ende"])]

    def setUp(self):
        super().setUp()
        self.videos({"aaaaaaaaaaa": {"fast": False, "vtt": "", "language": "de"}})
        self.requests, self.answer = requests, answer = [], [200, {"language": "de", "words": self.WORDS}]

        class Server(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                requests.append((self.path, self.headers["Authorization"], body))
                self.send_response(answer[0])
                self.end_headers()
                self.wfile.write(b"  " + json.dumps(answer[1]).encode())

            def log_message(self, *_):
                pass

        server = HTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.env = {"VTD_STT_URL": f"http://127.0.0.1:{server.server_port}/v1", "VTD_STT_KEY": "k3y"}

    def go(self, *args, rc=0, **env):
        return self.run_vtd("transcript", "--url", WATCH + "aaaaaaaaaaa", *args, rc=rc, **{**self.env, **env})

    def test_only_on_request(self):
        self.assertIn("--transcribe", self.go(rc=1).stderr)
        self.assertEqual(self.requests, [])

    def test_captions_come_first(self):
        self.videos({})
        self.go("--transcribe")
        self.assertEqual(self.requests, [])

    def test_refused_captions_are_no_missing_captions(self):
        self.videos({"aaaaaaaaaaa": {"fast": False, "vtt": "x", "refuse": 9}})
        self.assertIn("429", self.go("--transcribe", rc=1).stderr)
        self.assertEqual(self.requests, [])

    def test_sound_goes_to_the_server(self):
        r = self.go("--transcribe")
        path, auth, body = self.requests[0]
        self.assertEqual((path, auth), ("/v1/audio/transcriptions", "Bearer k3y"))
        self.assertIn(b"OggS", body)
        self.assertRegex(body, rb'name="language"\r\n\r\nde\r\n')
        self.assertIn("127.0.0.1", r.stderr)
        text = (self.cwd / "transcripts" / self.files()[0]).read_text()
        self.assertIn("source: speech recognition (tinyasr)\n", text)
        self.assertTrue(text.endswith("---\nHallo Welt. Ende\n"), text)
        self.assertIn("kept", self.go("--transcribe").stdout)

    def test_timestamps(self):
        self.assertEqual(self.go("--transcribe", "--timestamps", "--no-file").stdout, "[0:00] Hallo Welt.\n[1:00] Ende\n")

    def test_unknown_language_is_detected(self):
        self.videos({"aaaaaaaaaaa": {"fast": False, "vtt": "", "language": None}})
        self.go("--transcribe")
        self.assertRegex(self.requests[0][2], rb'name="language"\r\n\r\nauto\r\n')
        self.assertIn("language: de\n", (self.cwd / "transcripts" / self.files()[0]).read_text())
        self.assertIn("kept", self.go("--transcribe").stdout)

    def test_list(self):
        self.pick_list("b", f"- [A]({WATCH}aaaaaaaaaaa)")
        self.assertIn("1 transcribed", self.run_vtd("transcript", "--list", "b", "--transcribe", **self.env).stderr)

    def test_what_cannot_work_is_refused_before_the_upload(self):
        self.assertIn("does not translate", self.go("--transcribe", "--lang", "en", rc=1).stderr)
        self.assertIn("ubugrill-tts", self.go("--transcribe", rc=1, VTD_STT_KEY="", PATH=self.without_credgoo()).stderr)
        self.videos({"aaaaaaaaaaa": {"fast": False, "vtt": "", "language": "ja"}})
        self.assertIn("only de and en", self.go("--transcribe", rc=1).stderr)
        self.assertEqual(self.requests, [])

    def without_credgoo(self):
        tools = self.t / "tools"
        tools.mkdir()
        for name in ("node", "ffmpeg", "python3"):
            (tools / name).symlink_to(shutil.which(name))
        return f"{tools}:/usr/bin:/bin"

    def test_server_errors_are_shown(self):
        for status in (422, 200):
            self.answer[:] = [status, {"error": {"message": "no speech found"}}]
            self.assertIn("speech server: no speech found", self.go("--transcribe", rc=1).stderr)
        self.assertIn("not reachable", self.go("--transcribe", rc=1, VTD_STT_URL="http://127.0.0.1:9/v1").stderr)
        self.assertEqual(self.files(), [])


class TestMissingPackage(Vtd):
    def test_falls_back_to_ytdlp(self):
        shutil.rmtree(self.t / "env" / "node")
        self.videos({"aaaaaaaaaaa": {"vtt": "WEBVTT\n\n00:01.000 --> 00:02.000\nsubs\n"}})
        r = self.run_vtd("transcript", "--no-file", "--url", WATCH + "aaaaaaaaaaa")
        self.assertEqual(r.stdout, "subs\n")
        self.assertIn("youtube-transcript-plus is missing", r.stderr)


if __name__ == "__main__":
    unittest.main()
