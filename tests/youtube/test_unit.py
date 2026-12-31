#!/usr/bin/env python3
"""Network-independent unit tests for the youtube skill's core logic.

Helpers (parsing, filters, ranking, instance health) plus whole command runs
(TestCli) against a fake Invidious and a fake yt-dlp.

Run:  python3 tests/youtube/test_unit.py
      (or via test.sh)
"""

import os
import sys
import json
import time
import unittest
from unittest import mock as unittest_mock  # noqa: F401 — used via unittest.mock

# Make scripts/search.py importable regardless of cwd.
_HERE = os.path.dirname(os.path.abspath(__file__))
_SEARCH = os.path.join(_HERE, "..", "..", "skills", "youtube", "scripts", "search.py")
sys.path.insert(0, os.path.dirname(_SEARCH))

import search  # noqa: E402

NOW = 1_800_000_000.0  # fixed "now" so recency math is deterministic
DAY = 86_400.0


class TestFormatting(unittest.TestCase):
    def test_duration(self):
        self.assertEqual(search.format_duration(59), "0:59")
        self.assertEqual(search.format_duration(1200), "20:00")
        self.assertEqual(search.format_duration(3661), "1:01:01")
        self.assertEqual(search.format_duration("bad"), "?")

    def test_views(self):
        self.assertEqual(search.format_views(500), "500 views")
        self.assertEqual(search.format_views(42_000), "42K views")
        self.assertEqual(search.format_views(2_300_000), "2.3M views")
        self.assertEqual(search.format_views("x"), "N/A")

    def test_age(self):
        self.assertEqual(search.format_age(NOW - 3600, NOW), "today")
        self.assertEqual(search.format_age(NOW - 5 * DAY, NOW), "5d ago")
        self.assertEqual(search.format_age(NOW - 90 * DAY, NOW), "3mo ago")
        self.assertEqual(search.format_age(NOW - 700 * DAY, NOW), "1.9yr ago")
        self.assertEqual(search.format_age("bad", NOW), "unknown age")


class TestParseAgeSpec(unittest.TestCase):
    def test_units(self):
        self.assertEqual(search.parse_age_spec("3m"), 3 * 2_592_000)
        self.assertEqual(search.parse_age_spec("1y"), 31_536_000)
        self.assertEqual(search.parse_age_spec("2w"), 2 * 604_800)
        self.assertEqual(search.parse_age_spec("14d"), 14 * DAY)

    def test_no_limit(self):
        for s in ("all", "any", "0", "off", ""):
            self.assertIsNone(search.parse_age_spec(s))

    def test_bad(self):
        with self.assertRaises(ValueError):
            search.parse_age_spec("nope")


class TestSlugify(unittest.TestCase):
    def test_basic(self):
        self.assertEqual(search.slugify("System Design Interviews"), "system-design-interviews")
        self.assertEqual(search.slugify("  Rust  Async  "), "rust-async")
        self.assertEqual(search.slugify(""), "search")
        self.assertEqual(search.slugify("Käse_Öl"), "käse-öl")
        self.assertEqual(search.slugify("機械学習 入門"), "機械学習-入門")


class TestPassesFilters(unittest.TestCase):
    def _video(self, **kw):
        base = {
            "viewCount": 5000,
            "lengthSeconds": 1800,
            "published": NOW - 30 * DAY,
            "authorId": "UCabc",
            "author": "Some Channel",
        }
        base.update(kw)
        return base

    def test_passes_all(self):
        v = self._video()
        self.assertTrue(search.passes_filters(v, NOW, 1000, 18 * 30 * DAY, 1200, None, {}, []))

    def test_too_few_views(self):
        v = self._video(viewCount=100)
        self.assertFalse(search.passes_filters(v, NOW, 1000, None, 0, None, {}, []))

    def test_too_short(self):
        v = self._video(lengthSeconds=300)
        self.assertFalse(search.passes_filters(v, NOW, 1000, None, 1200, None, {}, []))

    def test_too_long(self):
        v = self._video(lengthSeconds=4000)
        self.assertFalse(search.passes_filters(v, NOW, 1000, None, 0, 3600, {}, []))

    def test_too_old(self):
        v = self._video(published=NOW - 700 * DAY)
        self.assertFalse(search.passes_filters(v, NOW, 1000, 365 * DAY, 0, None, {}, []))

    def test_unknown_published_age_not_filtered(self):
        # Invidious sometimes omits `published`; age filter must not drop it.
        v = self._video(published=None)
        self.assertTrue(search.passes_filters(v, NOW, 1000, 30 * DAY, 0, None, {}, []))

    def test_blocked_by_ucid(self):
        v = self._video(authorId="UCblocked")
        self.assertFalse(search.passes_filters(v, NOW, 1000, None, 0, None, {"UCblocked": "X"}, []))

    def test_exclude_channel_by_ucid(self):
        v = self._video(authorId="UCxyz")
        self.assertFalse(search.passes_filters(v, NOW, 1000, None, 0, None, {}, ["UCxyz"]))

    def test_exclude_channel_by_name_substring(self):
        v = self._video(author="Tutorial Purge Daily")
        self.assertFalse(search.passes_filters(v, NOW, 1000, None, 0, None, {}, ["tutorial purge"]))


class TestScoreVideo(unittest.TestCase):
    WEIGHTS = search.PRESETS["deep"]  # (0.35, 0.25, 0.15, 0.25)

    def _video(self, **kw):
        base = {
            "viewCount": 100_000,
            "lengthSeconds": 3600,
            "published": NOW - 30 * DAY,
            "authorId": "UCabc",
            "author": "C",
        }
        base.update(kw)
        return base

    def test_recent_scores_higher_than_old(self):
        recent = search.score_video(self._video(published=NOW - 5 * DAY), 0, 10, NOW, self.WEIGHTS, {})
        old = search.score_video(self._video(published=NOW - 700 * DAY), 0, 10, NOW, self.WEIGHTS, {})
        self.assertGreater(recent, old)

    def test_fav_boost(self):
        base = search.score_video(self._video(), 0, 10, NOW, self.WEIGHTS, {})
        boosted = search.score_video(self._video(), 0, 10, NOW, self.WEIGHTS, {"UCabc": "C"})
        self.assertAlmostEqual(boosted, base * search.FAV_BOOST)

    def test_higher_rank_scores_lower(self):
        top = search.score_video(self._video(), 0, 10, NOW, self.WEIGHTS, {})
        bottom = search.score_video(self._video(), 9, 10, NOW, self.WEIGHTS, {})
        self.assertGreater(top, bottom)

    def test_score_in_unit_range(self):
        s = search.score_video(self._video(), 0, 10, NOW, self.WEIGHTS, {})
        self.assertGreaterEqual(s, 0.0)
        self.assertLessEqual(s, 1.0)

    def test_no_published_recency_is_zero(self):
        v = self._video(published=None)
        # Recency contributes 0; the rest still sums to a positive score.
        self.assertGreater(search.score_video(v, 0, 10, NOW, self.WEIGHTS, {}), 0.0)


class TestListParsing(unittest.TestCase):
    def test_video_id_from_url(self):
        self.assertEqual(search.video_id_from_url("https://www.youtube.com/watch?v=abc123XYZ"), "abc123XYZ")
        self.assertEqual(search.video_id_from_url("https://youtu.be/abc123XYZ"), "abc123XYZ")
        self.assertEqual(search.video_id_from_url("abc123XYZ"), "abc123XYZ")

    def test_entry_line_roundtrip(self):
        v = {
            "title": "Deep Dive",
            "videoId": "abc123XYZ",
            "author": "C",
            "authorId": "UCabc",
            "lengthSeconds": 3600,
            "viewCount": 50_000,
            "published": NOW - 10 * DAY,
        }
        line = search.entry_line(v, NOW, score=0.81)
        self.assertIn("youtube.com/watch?v=abc123XYZ", line)
        self.assertIn("ucid:UCabc", line)
        self.assertIn("★0.81", line)

    def test_parse_list_entries_extracts_id_and_ucid(self):
        text = (
            "# t\n"
            "- [**A**](https://www.youtube.com/watch?v=abc123XYZ) — C · 20:00 · 50K views · 10d ago ★0.81 ucid:UCabc\n"
            "- [**B**](https://youtu.be/def456UVW) — D · 5:00\n"
            "## Header (no url)\n"
        )
        entries = list(search.parse_list_entries(text))
        self.assertEqual(len(entries), 2)
        self.assertEqual(entries[0][2], "abc123XYZ")
        self.assertEqual(entries[0][3], "UCabc")
        self.assertEqual(entries[1][2], "def456UVW")
        self.assertEqual(entries[1][3], "")


class TestInstanceSelfHeal(unittest.TestCase):
    """Cache merge / promote / evict — network-free via a temp cache file."""

    def setUp(self):
        import tempfile
        self._orig = (search.CACHE_FILE, search.STATS_FILE)
        tmp1 = tempfile.NamedTemporaryFile(suffix=".json", delete=False); tmp1.close()
        tmp2 = tempfile.NamedTemporaryFile(suffix=".json", delete=False); tmp2.close()
        search.CACHE_FILE, search.STATS_FILE = tmp1.name, tmp2.name
        self._tmps = (tmp1.name, tmp2.name)

    def tearDown(self):
        search.CACHE_FILE, search.STATS_FILE = self._orig
        for p in self._tmps:
            os.unlink(p)

    def test_cache_roundtrip_and_ttl(self):
        search.save_cached_instances(["a.example", "b.example"])
        self.assertEqual(search.load_cached_instances(), ["a.example", "b.example"])
        # Simulate a stale cache (past TTL).
        import json as _json
        with open(search.CACHE_FILE) as f:
            c = _json.load(f)
        c["ts"] = 0
        with open(search.CACHE_FILE, "w") as f:
            _json.dump(c, f)
        self.assertEqual(search.load_cached_instances(), [])

    def test_get_instances_merges_cache_with_known(self):
        # A stale-or-dead cache must never shadow the known pool.
        search.save_cached_instances(["dead.example"])
        merged = search.get_instances()
        self.assertEqual(merged[0], "dead.example")  # cache first
        for h in search.KNOWN_INSTANCES:
            self.assertIn(h, merged)

    def test_promote_moves_to_front(self):
        search.save_cached_instances(["a.example", "b.example"])
        search.promote_instance("b.example")
        self.assertEqual(search.load_cached_instances(), ["b.example", "a.example"])
        # Promoting an uncached host prepends it.
        search.promote_instance("c.example")
        self.assertEqual(search.load_cached_instances()[0], "c.example")

    def test_evict_drops_dead_hosts(self):
        search.save_cached_instances(["a.example", "b.example"])
        search.evict_instances(["a.example"])
        self.assertEqual(search.load_cached_instances(), ["b.example"])
        # Evicting unknown hosts is a no-op.
        search.evict_instances(["nope.example"])
        self.assertEqual(search.load_cached_instances(), ["b.example"])

    def test_probe_instance_rejects_dead_host(self):
        self.assertFalse(search._probe_instance("nonexistent.invalid", timeout=2))


class TestInstanceStats(unittest.TestCase):
    """Self-maintaining server list: health history ranks + prunes."""

    def setUp(self):
        import tempfile
        self._orig = (search.STATS_FILE, search.CACHE_FILE)
        tmp1 = tempfile.NamedTemporaryFile(suffix=".json", delete=False); tmp1.close()
        tmp2 = tempfile.NamedTemporaryFile(suffix=".json", delete=False); tmp2.close()
        search.STATS_FILE, search.CACHE_FILE = tmp1.name, tmp2.name
        self._tmps = (tmp1.name, tmp2.name)

    def tearDown(self):
        search.STATS_FILE, search.CACHE_FILE = self._orig
        for p in self._tmps:
            os.unlink(p)

    def test_record_and_rank_by_recency(self):
        search._record_stat("old.example", ok=True)
        search._record_stat("new.example", ok=True)
        # Backdate old.example's success so new.example ranks first.
        stats = search.load_stats()
        stats["old.example"]["last_ok"] -= 10 * 86400
        search.save_stats(stats)
        ranked = search._ranked_good_hosts()
        self.assertEqual(ranked[0], "new.example")
        self.assertIn("old.example", ranked)

    def test_rank_drops_stale_successes(self):
        search._record_stat("ancient.example", ok=True)
        stats = search.load_stats()
        stats["ancient.example"]["last_ok"] -= 40 * 86400  # > STATS_RANK_DAYS
        search.save_stats(stats)
        self.assertEqual(search._ranked_good_hosts(), [])

    def test_prune_forgets_rotted_hosts(self):
        search._record_stat("rotted.example", ok=True)
        stats = search.load_stats()
        stats["rotted.example"]["last_ok"] -= 60 * 86400  # > STATS_KEEP_OK_DAYS
        search.save_stats(stats)
        search._record_stat("fresh.example", ok=True)  # triggers prune
        self.assertNotIn("rotted.example", search.load_stats())

    def test_failures_recorded_then_forgotten(self):
        search._record_stat("flaky.example", ok=False)
        stats = search.load_stats()
        # A host that never succeeded has no ranking value — pruned instantly.
        self.assertNotIn("flaky.example", stats)

    def test_get_instances_ranks_stats_above_static_pool(self):
        # Warm cache → get_instances() skips the discovery path (no network).
        search.save_cached_instances(["cached.example"])
        search._record_stat("proven.example", ok=True)
        order = search.get_instances()
        self.assertLess(order.index("cached.example"), order.index("proven.example"))
        self.assertLess(order.index("proven.example"), order.index("iv.catgirl.cloud"))


class TestRegistryMeta(unittest.TestCase):
    """Registry metadata (uptime/api/region): cache roundtrip, sort key, no-registry fallback."""

    def setUp(self):
        import tempfile
        self._orig = (search.REGISTRY_META_FILE,)
        tmp = tempfile.NamedTemporaryFile(suffix=".json", delete=False); tmp.close()
        search.REGISTRY_META_FILE = tmp.name
        self._tmp = tmp.name

    def tearDown(self):
        search.REGISTRY_META_FILE, = self._orig
        os.unlink(self._tmp)

    def _write_cache(self, hosts: dict, ts: float) -> None:
        with open(search.REGISTRY_META_FILE, "w") as f:
            json.dump({"ts": ts, "hosts": hosts}, f)

    def test_fresh_cache_served_without_network(self):
        # A fresh cached entry is returned as-is (no network access happens).
        self._write_cache({"a.example": {"uptime": 99.0, "api": True, "region": "DE"}},
                          ts=time.time())
        meta = search.load_registry_meta()
        self.assertEqual(meta, {"a.example": {"uptime": 99.0, "api": True, "region": "DE"}})

    def test_stale_cache_refreshed_from_registry(self):
        # Stale cache + mocked registry fetch → new data, persisted with fresh ts.
        self._write_cache({"old.example": {"uptime": 1.0, "api": False, "region": "XX"}},
                          ts=time.time() - search.REGISTRY_META_TTL - 60)
        entries = [
            ["api-host", {"type": "https", "uri": "https://api.example",
                          "api": True, "region": "DE",
                          "monitor": {"uptime": 97.5}}],
            ["noapi-host", {"type": "https", "uri": "https://noapi.example",
                            "api": False, "region": "US",
                            "monitor": {"uptime": 99.9}}],
            ["onion-host", {"type": "onion", "uri": "http://xyz.onion", "api": True}],
        ]
        with unittest.mock.patch.object(search, "_get_json", return_value=entries):
            meta = search.load_registry_meta()
        self.assertIn("api.example", meta)
        self.assertIn("noapi.example", meta)  # https api:false kept — only onion dropped
        self.assertNotIn("xyz.onion", meta)
        self.assertEqual(meta["noapi.example"]["api"], False)
        self.assertEqual(meta["api.example"]["uptime"], 97.5)
        self.assertEqual(meta["api.example"]["api"], True)
        self.assertEqual(meta["api.example"]["region"], "DE")
        # Persisted for the next call.
        with open(search.REGISTRY_META_FILE) as f:
            persisted = json.load(f)
        self.assertIn("api.example", persisted["hosts"])

    def test_registry_failure_falls_back_to_stale_copy(self):
        self._write_cache({"stale.example": {"uptime": 50.0, "api": None, "region": "CL"}},
                          ts=time.time() - search.REGISTRY_META_TTL - 60)
        with unittest.mock.patch.object(search, "_get_json",
                                        side_effect=OSError("network down")):
            meta = search.load_registry_meta()
        self.assertEqual(meta, {"stale.example": {"uptime": 50.0, "api": None, "region": "CL"}})

    def test_sort_key_api_first_then_uptime(self):
        self._write_cache({
            "up-noapi.example": {"uptime": 99.9, "api": False, "region": "US"},
            "low-api.example": {"uptime": 90.0, "api": True, "region": "DE"},
            "high-api.example": {"uptime": 97.0, "api": True, "region": "JP"},
        }, ts=time.time())
        hosts = ["up-noapi.example", "low-api.example", "high-api.example"]
        ranked = sorted(hosts, key=search._registry_sort_key)
        # api:true hosts first (higher uptime first), api:false last despite 99.9%.
        self.assertEqual(ranked,
                         ["high-api.example", "low-api.example", "up-noapi.example"])

    def test_sort_key_unknown_host_ranks_neutral(self):
        self._write_cache({}, ts=time.time())
        # Unknown host: no api flag, no uptime → sorts after api-enabled, before nothing
        key = search._registry_sort_key("mystery.example")
        self.assertEqual(key[0], 1)
        self.assertEqual(key[1], 0.0)


class TestYtdlpBackend(unittest.TestCase):
    """yt-dlp backend: normalization, date parsing, flat parsing, wiring."""

    def test_parse_upload_date_timestamp_wins(self):
        self.assertEqual(search._parse_upload_date(1792600000), 1792600000)

    def test_parse_upload_date_ymd(self):
        ts = search._parse_upload_date("20260423")
        self.assertIsInstance(ts, int)
        self.assertTrue(ts > 1700000000)

    def test_parse_upload_date_garbage(self):
        self.assertIsNone(search._parse_upload_date(None))
        self.assertIsNone(search._parse_upload_date("yesterday"))
        self.assertIsNone(search._parse_upload_date(0))

    def test_to_video_mapping(self):
        d = {"id": "abc123", "title": "Deep Dive", "channel": "Chan", "channel_id": "UCx",
             "view_count": 1234, "duration": 1800}
        v = search._ytdlp_to_video(d)
        self.assertEqual(v["videoId"], "abc123")
        self.assertEqual(v["author"], "Chan")
        self.assertEqual(v["authorId"], "UCx")
        self.assertEqual(v["viewCount"], 1234)
        self.assertEqual(v["lengthSeconds"], 1800)
        self.assertIsNone(v["published"])          # flat: no date
        self.assertFalse(v["isAgeLimited"])

    def test_to_video_enrichment_overrides(self):
        v = search._ytdlp_to_video(
            {"id": "x", "view_count": 5, "duration": 10},
            enrich={"timestamp": 1792600000, "age_limit": 18})
        self.assertEqual(v["published"], 1792600000)
        self.assertTrue(v["isAgeLimited"])

    def test_to_video_availability_need_auth_marks_restricted(self):
        v = search._ytdlp_to_video({"id": "x", "availability": "need_auth"})
        self.assertTrue(v["isAgeLimited"])

    def test_ytdlp_flat_parses_dump_lines(self):
        lines = "\n".join([
            json.dumps({"id": "a", "title": "A", "view_count": 10, "duration": 30}),
            "not json at all",
            json.dumps({"id": "b", "title": "B", "view_count": 20, "duration": 40}),
        ])
        class _P:
            returncode = 0
            stdout = lines
            stderr = ""
        unittest.mock.patch("subprocess.run", lambda cmd, **kw: _P()).start()
        self.addCleanup(unittest.mock.patch.stopall)
        out = search._ytdlp_flat("query", 10)
        self.assertEqual([d["id"] for d in out], ["a", "b"])  # bad line skipped

    def test_ytdlp_search_hard_filters_then_returns_pool(self):
        # 3 videos, only #2 passes the hard filter → enrichment cap respected,
        # but the FULL pool is returned for the shared pipeline.
        flat = [
            {"id": "small", "title": "s", "view_count": 1, "duration": 5},
            {"id": "good", "title": "g", "view_count": 9000, "duration": 1800},
            {"id": "tiny", "title": "t", "view_count": 2, "duration": 5},
        ]
        flat_lines = "\n".join(json.dumps(d) for d in flat)
        class _P:
            returncode = 0
            stdout = flat_lines
            stderr = ""
        def fake_run(cmd, **kw):
            assert cmd[0] == "yt-dlp"
            # flat search vs enrich single-video: both get _P; enrich result unused here
            return _P()
        unittest.mock.patch("subprocess.run", fake_run).start()
        # enrich must NOT hit the network-mocked subprocess with garbage → patch it out
        unittest.mock.patch.object(search, "_ytdlp_enrich", lambda ids, **kw: {}).start()
        self.addCleanup(unittest.mock.patch.stopall)
        hard = lambda v: v["viewCount"] >= 1000 and v["lengthSeconds"] >= 1200
        out = search.ytdlp_search("q", 10, hard)
        self.assertEqual(len(out), 3)                 # full pool returned
        self.assertEqual(out[1]["videoId"], "good")  # order preserved


class TestFailLoud(unittest.TestCase):
    """Failure reporting: names hosts + reasons, gives actionable next steps."""

    def _capture(self, **kw):
        import io
        import contextlib
        buf = io.StringIO()
        with contextlib.redirect_stderr(buf):
            search.report_search_failure(**kw)
        return buf.getvalue()

    def test_report_names_dead_and_filtered(self):
        out = self._capture(
            dead=["dead.example"],
            errors={"dead.example": "HTTPError: HTTP Error 403"},
            filtered_hosts=[("alive.example", 12)],
        )
        self.assertIn("✗ dead.example — HTTPError: HTTP Error 403", out)
        self.assertIn("⚠ alive.example — 12 fetched, 0 survived", out)
        self.assertIn("--fresh all", out)
        self.assertIn("youtube --discover", out)  # both failure classes present

    def test_report_filtered_only_skips_discover_advice(self):
        out = self._capture(dead=[], errors={}, filtered_hosts=[("alive.example", 7)])
        self.assertIn("0 passed your filters", out)
        self.assertNotIn("--discover", out)  # instances are healthy; widening is the fix

    def test_report_dead_only_points_at_discover(self):
        out = self._capture(dead=["a.example", "b.example"], errors={}, filtered_hosts=[])
        self.assertIn("2 instance(s) never answered", out)
        self.assertNotIn("0 passed your filters", out)  # no widening hint — nothing was filtered


class TestAgeRestriction(unittest.TestCase):
    def _video(self, **kw):
        base = {
            "title": "T", "videoId": "abc123XYZ", "author": "C", "authorId": "UCabc",
            "lengthSeconds": 3600, "viewCount": 50_000, "published": NOW - 10 * DAY,
        }
        base.update(kw)
        return base

    def test_entry_line_marks_age_restricted(self):
        v = self._video(isAgeLimited=True)
        line = search.entry_line(v, NOW, score=0.5)
        self.assertIn("🔒 age-restricted", line)

    def test_entry_line_clean_for_normal(self):
        v = self._video()
        line = search.entry_line(v, NOW, score=0.5)
        self.assertNotIn("age-restricted", line)
        self.assertNotIn("🔒", line)

    def test_flags_field_detected(self):
        v = self._video(flags=["age-restricted"])
        self.assertTrue(search._is_age_restricted(v))

    def test_age_restricted_field_variants(self):
        self.assertTrue(search._is_age_restricted(self._video(isAgeLimited=True)))
        self.assertTrue(search._is_age_restricted(self._video(ageLimited=True)))
        self.assertFalse(search._is_age_restricted(self._video()))


class TestPlaylistImport(unittest.TestCase):
    """playlist-import: target normalization, entry lines, end-to-end with
    mocked yt-dlp subprocess."""

    def test_target_from_playlist_url(self):
        self.assertEqual(search._playlist_target("https://www.youtube.com/playlist?list=PLabc123"),
                         "https://www.youtube.com/playlist?list=PLabc123")

    def test_target_from_watch_url_with_list_param(self):
        self.assertEqual(search._playlist_target("https://www.youtube.com/watch?v=X&list=PLabc123&t=5"),
                         "https://www.youtube.com/playlist?list=PLabc123")

    def test_target_from_bare_id(self):
        self.assertEqual(search._playlist_target("PLunPKX4o0PQDumbiN-V4GZVW5uvHvq-Bl"),
                         "https://www.youtube.com/playlist?list=PLunPKX4o0PQDumbiN-V4GZVW5uvHvq-Bl")

    def test_target_rejects_plain_garbage(self):
        with self.assertRaises(ValueError):
            search._playlist_target("rust async")
        with self.assertRaises(ValueError):
            search._playlist_target("")

    def test_entry_line_format(self):
        d = {"id": "abc123", "title": "Entropy & Compression", "channel": "3Blue1Brown",
             "channel_id": "UCYO_jab", "duration": 1940, "view_count": 1_600_000}
        line = search._playlist_entry_line(d)
        self.assertIn("[**Entropy & Compression**](https://www.youtube.com/watch?v=abc123)", line)
        self.assertIn("— 3Blue1Brown · 32:20 · 1.6M views ucid:UCYO_jab", line)

    def test_entry_line_survives_missing_fields(self):
        line = search._playlist_entry_line({"id": "x"})
        self.assertIn("watch?v=x", line)
        self.assertIn("ucid:?", line)

    def _mock_dump(self, monkey_stdout: str, returncode: int = 0,
                   stderr: str = "") -> None:
        class _P:
            pass
        p = _P()
        p.returncode = returncode
        p.stdout = monkey_stdout
        p.stderr = stderr
        def _fake_run(cmd, **kwargs):
            assert cmd[0] == "yt-dlp", "playlist-import must call yt-dlp"
            return p
        unittest.mock.patch("subprocess.run", _fake_run).start()
        self.addCleanup(unittest.mock.patch.stopall)

    def test_import_end_to_end_writes_list(self):
        import tempfile
        import contextlib
        import io
        entry = json.dumps({
            "id": "-n6-9IgiqHo", "title": "History of General Relativity",
            "channel": "Institute for Advanced Study", "channel_id": "UC8aRaZ6",
            "duration": 2835, "view_count": 23000, "url": "https://www.youtube.com/watch?v=-n6-9IgiqHo",
            "playlist_title": "deeptech&physics", "playlist_uploader": "Hans Waldherr",
            "playlist_id": "PLCtvg0SUrK7M",
        })
        with tempfile.TemporaryDirectory() as td:
            orig = os.getcwd()
            os.chdir(td)
            try:
                self._mock_dump(entry + "\n")
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = search.cmd_playlist_import(["https://www.youtube.com/playlist?list=PLCtvg0SUrK7M"])
                self.assertEqual(rc, 0)
                self.assertTrue(os.path.exists("lists/deeptech-physics.md"))
                with open("lists/deeptech-physics.md") as fh:
                    body = fh.read()
                self.assertIn("## Picks", body)
                self.assertIn("playlist:PLCtvg0SUrK7M", body)
                self.assertIn("History of General Relativity", body)
                self.assertIn("ucid:UC8aRaZ6", body)
            finally:
                os.chdir(orig)

    def test_import_ytdlp_failure_is_loud(self):
        import tempfile
        import contextlib
        import io
        with tempfile.TemporaryDirectory() as td:
            orig = os.getcwd()
            os.chdir(td)
            try:
                self._mock_dump("", returncode=1, stderr="ERROR: Private playlist")
                buf = io.StringIO()
                with contextlib.redirect_stdout(buf):
                    rc = search.cmd_playlist_import(["PLprivate0000000000000000"])
                self.assertEqual(rc, 1)  # loud failure, no partial file
                self.assertFalse(os.path.exists("lists"))
            finally:
                os.chdir(orig)


class TestBackendOrder(unittest.TestCase):
    def test_auto_prefers_anonymous(self):
        self.assertEqual(search._backend_order("auto", has_ytdlp=True), ["invidious", "ytdlp"])
        self.assertEqual(search._backend_order("auto", has_ytdlp=False), ["invidious"])

    def test_pinned_hosts_and_channels_stay_anonymous(self):
        for kw in ({"has_channel": True}, {"has_hosts_env": True}):
            self.assertEqual(search._backend_order("auto", has_ytdlp=True, **kw), ["invidious"])

    def test_explicit_backend_stands_alone(self):
        for backend in ("invidious", "ytdlp"):
            self.assertEqual(search._backend_order(backend, has_ytdlp=True), [backend])


def _vid(n, views=50_000, minutes=40, days=10, author="Chan", ucid=None, title=None):
    return {"videoId": f"video{n:05d}", "title": title or f"Talk {n}", "author": author,
            "authorId": ucid or f"UC{author}", "viewCount": views, "lengthSeconds": minutes * 60,
            "published": time.time() - days * DAY}


class TestCli(unittest.TestCase):
    """Whole runs of main(). self.hosts: host -> videos (None = dead); self.ytdlp: videos or None."""

    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.lists = os.path.join(os.path.realpath(tmp.name), "lists")
        self.channels = os.path.join(tmp.name, "channels.md")
        self.hosts, self.ytdlp, self.urls, self.ytdlp_calls = {}, None, [], []
        self.addCleanup(os.chdir, os.getcwd())
        os.chdir(tmp.name)
        for name, value in (("LISTS_DIR", self.lists), ("CHANNELS_FILE", self.channels),
                            ("CACHE_FILE", tmp.name + "/c"), ("STATS_FILE", tmp.name + "/s"),
                            ("REGISTRY_META_FILE", tmp.name + "/r"), ("_get_json", self._get_json),
                            ("get_instances", lambda: list(self.hosts)),
                            ("load_cached_instances", lambda: list(self.hosts))):
            patch = unittest_mock.patch.object(search, name, value)
            patch.start()
            self.addCleanup(patch.stop)
        for target, value in (("subprocess.run", self._run), ("shutil.which", lambda _n: "/bin/yt-dlp")):
            patch = unittest_mock.patch(target, value)
            patch.start()
            self.addCleanup(patch.stop)
        patch = unittest_mock.patch.dict(os.environ)
        patch.start()
        self.addCleanup(patch.stop)
        os.environ.pop("YOUTUBE_HOSTS", None)

    def _get_json(self, url, timeout=15, ua=None):
        self.urls.append(url)
        for host, videos in self.hosts.items():
            if url.startswith(host if "://" in host else f"https://{host}/"):
                if videos is None:
                    raise OSError("down")
                return videos
        raise OSError("unknown host")

    def _run(self, cmd, **_kw):
        self.ytdlp_calls.append(cmd)
        videos = {v["videoId"]: v for v in self.ytdlp or []}
        def dump(v, full):
            d = {"id": v["videoId"], "title": v["title"], "channel": v["author"], "channel_id": v["authorId"],
                 "view_count": v["viewCount"], "duration": v["lengthSeconds"], "playlist_title": "pl", "playlist_id": "PL1"}
            if full:
                d.update(timestamp=v["published"], automatic_captions=v.get("subs", {"en": 1}), subtitles={"live_chat": 1})
            return json.dumps(d)
        if "--flat-playlist" in cmd:
            m = search.re.match(r"ytsearch(\d+):", cmd[-1])
            out = [dump(v, False) for v in list(videos.values())[:int(m.group(1)) if m else None]]
        else:
            v = videos[cmd[-1].split("v=")[1]]
            out = [dump(v, True)] if v["published"] else []
        return unittest_mock.Mock(returncode=0 if out else 1, stdout="\n".join(out), stderr="")

    def run_cli(self, *argv):
        import contextlib
        import io
        self.urls.clear()
        self.ytdlp_calls.clear()
        out, err = io.StringIO(), io.StringIO()
        with unittest_mock.patch.object(sys, "argv", ["youtube", *argv]), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            try:
                rc = search.main()
            except SystemExit as e:
                rc = e.code
        return rc, out.getvalue(), err.getvalue()

    def ids(self, *argv):
        return [int(n) for n in search.re.findall(r"v=video(\d+)", self.run_cli(*argv, "--stdout")[1])]

    def read(self, name):
        with open(os.path.join(self.lists, name + ".md"), encoding="utf-8") as f:
            return f.read()

    # ── anonymity ──
    def test_anonymous_first_and_ytdlp_untouched(self):
        self.hosts, self.ytdlp = {"a": [_vid(1)]}, [_vid(2)]
        self.assertEqual(self.ids("q"), [1])
        self.assertEqual(self.ytdlp_calls, [])

    def test_outage_falls_back_loudly(self):
        self.hosts, self.ytdlp = {"a": None}, [_vid(2)]
        rc, out, err = self.run_cli("q", "--stdout")
        self.assertEqual(rc, 0)
        self.assertIn("video00002", out)
        self.assertIn("NOT anonymous", err)

    def test_anonymous_only_never_reaches_ytdlp(self):
        self.hosts, self.ytdlp = {"a": None}, [_vid(2)]
        for argv in (["q", "--anonymous"], ["q", "--backend", "invidious"], ["q", "--anonymous", "--backend", "ytdlp"],
                     ["q", "--backend", "ytdlp", "--anonymous"], ["q", "--anonymous", "--backend", "auto"]):
            rc, out, _err = self.run_cli(*argv)
            self.assertEqual((rc, out, self.ytdlp_calls), (1, "", []), argv)

    def test_strict_filters_do_not_cost_anonymity(self):
        self.hosts, self.ytdlp = {"a": [_vid(1, views=1)]}, [_vid(2)]
        self.assertEqual(self.run_cli("q")[0], 1)
        self.assertEqual(self.ytdlp_calls, [])

    def test_dead_instances_do_not_stall(self):
        self.hosts, self.ytdlp = {h: None for h in "abcdef"}, [_vid(2)]
        with unittest_mock.patch.object(search, "ANONYMOUS_BUDGET_S", -1):
            self.assertEqual(self.ids("q"), [2])
            self.assertEqual(self.urls, [])
            self.run_cli("q", "--anonymous")
        self.assertEqual(len({u.split("/")[2] for u in self.urls}), 6)  # no reserve: all are tried

    # ── lists belong to the person ──
    def test_repeated_search_keeps_the_curated_list(self):
        self.hosts = {"a": [_vid(1), _vid(2)]}
        self.run_cli("my topic")
        path = os.path.join(self.lists, "my-topic.md")
        curated = "# mine\n\n## Picks\n- [**Hand**](https://youtu.be/handpicked1) — Me · #lecture\n" \
                  "## Excluded\n- [x](https://www.youtube.com/watch?v=video00001)"
        with open(path, "w", encoding="utf-8") as f:
            f.write(curated)
        _rc, out, _err = self.run_cli("my topic")
        text = self.read("my-topic")
        self.assertTrue(text.startswith(curated + "\n"))
        self.assertEqual(text.count("video00001"), 1)
        self.assertRegex(text, r"## New candidates \d{4}-\d\d-\d\d\n- .*video00002")
        self.assertIn("1 new added at the end, 1 already in it", out)
        self.run_cli("my topic")
        self.assertEqual(self.read("my-topic"), text)  # nothing new: untouched

    def test_playlist_import_keeps_the_curated_list(self):
        self.ytdlp = [_vid(1), _vid(2)]
        os.makedirs(self.lists)
        with open(os.path.join(self.lists, "pl.md"), "w", encoding="utf-8") as f:
            f.write("KEEP\n- https://www.youtube.com/watch?v=video00001\n")
        self.assertEqual(self.run_cli("playlist-import", "PLabcdefghijkl", "--save", "pl")[0], 0)
        self.assertTrue(self.read("pl").startswith("KEEP\n"))
        self.assertEqual((self.read("pl").count("video00001"), self.read("pl").count("video00002")), (1, 1))

    def test_queries_in_other_scripts_get_their_own_list(self):
        self.hosts = {"a": [_vid(1)]}
        for query in ("機械学習 入門", "машинное обучение", "Käse Öl"):
            self.run_cli(query)
        self.assertEqual(len(os.listdir(self.lists)), 3)

    def test_exclude_looks_at_the_channel_only(self):
        self.hosts = {"a": [_vid(1, author="Lex Fridman"), _vid(2, author="Clips", title="Lex Fridman (best) — of ·")]}
        self.run_cli("t")
        out = self.run_cli("exclude", "--channel", "lex fridman", "--list", "t")[1]
        self.assertIn("1 × Lex Fridman", out)
        self.assertNotIn("video00001", self.read("t"))
        self.assertIn("video00002", self.read("t"))

    def test_dedup_knows_every_link_form(self):
        os.makedirs(self.lists)
        forms = ("watch?v=", "watch?app=desktop&v=", "shorts/", "live/", "embed/")
        with open(os.path.join(self.lists, "u.md"), "w", encoding="utf-8") as f:
            f.writelines(f"- [a](https://www.youtube.com/{form}abcdefghijk)\n" for form in forms)
        self.assertIn("Removed 4 duplicates", self.run_cli("dedup", "--list", "u")[1])

    # ── options work or are named ──
    def test_rank_sorts_with_both_backends(self):
        videos = [_vid(1, views=10, days=3), _vid(2, views=30, days=1), _vid(3, views=20, days=2)]
        self.hosts, self.ytdlp = {"a": videos}, videos
        for backend in ("invidious", "ytdlp"):
            self.assertEqual(self.ids("q", "--rank", "views", "--backend", backend), [2, 3, 1])
            self.assertEqual(self.ids("q", "--rank", "date", "--num", "2", "--backend", backend), [2, 3])
        self.assertEqual(self.ids("q", "--rank", "views", "--min-views", "20"), [2, 3])  # given filter counts
        self.assertIn("--rank rating is not available", self.run_cli("q", "--rank", "rating", "--backend", "ytdlp")[2])

    def test_ytdlp_captions_and_region(self):
        self.ytdlp = [_vid(1), {**_vid(2), "subs": {}}]
        self.assertEqual(self.ids("q", "--captions", "--backend", "ytdlp"), [1])
        self.assertIn("--region has no effect", self.run_cli("q", "--region", "AT", "--backend", "ytdlp")[2])

    def test_ytdlp_checks_the_age_of_every_hit(self):
        self.ytdlp = [_vid(n, days=3000 if n >= 25 else 10) for n in range(40)]
        self.assertEqual(sorted(self.ids("q", "--pool", "40", "--num", "40", "--backend", "ytdlp")), list(range(25)))

    def test_unknown_date_is_named(self):
        self.ytdlp = [_vid(1), {**_vid(2), "published": None}]
        self.assertIn("1 of 2 videos have no known date", self.run_cli("q", "--backend", "ytdlp")[2])

    def test_explicit_min_duration_beats_any_length(self):
        self.hosts = {"a": [_vid(1, minutes=2), _vid(2, minutes=6)]}
        self.assertEqual(self.ids("q", "--any-length"), [1, 2])
        self.assertEqual(self.ids("q", "--any-length", "--min-duration", "300"), [2])
        self.assertNotIn("duration=", self.urls[0])  # the instance must not cut at 20 minutes

    def test_blocked_channel_stays_out_everywhere(self):
        self.hosts = {"a": [_vid(1), _vid(2, author="Spam"), _vid(3, views=3, minutes=1)]}
        with open(self.channels, "w", encoding="utf-8") as f:
            f.write("# Blocked channels\nUCSpam | Spam\n")
        self.assertEqual(self.ids("q"), [1])
        self.assertEqual(self.ids("q", "--rank", "relevance"), [1, 3])
        os.makedirs(self.lists)
        for flags, want in (([], ["1"]), (["--any-length", "--min-views", "0"], ["1", "3"])):
            with open(os.path.join(self.lists, "l.md"), "w", encoding="utf-8") as f:
                f.write("# l\n")
            self.run_cli("expand", "--more", "x", "--list", "l", *flags)
            self.assertEqual(search.re.findall(r"v=video0000(\d)", self.read("l")), want)
        self.assertEqual(self.run_cli("expand", "--channel", "x", "--any-length")[0], 2)

    def test_bad_values_are_usage_errors(self):
        for argv in (["--fresh", "3months"], ["--num", "0"], ["--num", "-2"], ["--pool", "x"], ["--min-views", "-1"]):
            rc, _out, err = self.run_cli("q", *argv)
            self.assertEqual((rc, self.urls), (2, []), argv)
            self.assertIn(argv[0], err)

    def test_host_with_scheme_works_for_channels(self):
        self.hosts = {"http://localhost:1": [{"authorId": "UCx", "author": "X"}]}
        self.assertIn("Favourited X (UCx)", self.run_cli("channel", "--fav", "x")[1])

    # ── several hosts ──
    def test_hosts_top_up_and_short_count_is_named(self):
        self.hosts = {"dead": None, "a": [_vid(1), _vid(2, days=900)], "b": [_vid(1), _vid(3), _vid(4)]}
        rc, out, err = self.run_cli("q", "--num", "3", "--stdout")
        self.assertEqual(sorted(search.re.findall(r"v=video0000(\d)", out)), ["1", "3", "4"])
        self.assertNotIn("Note:", err)
        err = self.run_cli("q", "--num", "5", "--stdout")[2]
        self.assertIn("only 3/5 passed", err)
        self.assertIn("--fresh", err)

    def test_hosts_probe(self):
        self.hosts = {"a": [_vid(1)], "b": None}
        with unittest_mock.patch.object(search, "KNOWN_INSTANCES", []):
            out = self.run_cli("hosts", "--probe")[1]
        self.assertRegex(out, r"✓ a .*alive")
        self.assertRegex(out, r"✗ b .*dead")
        self.assertIn("1/2 alive", out)


if __name__ == "__main__":
    unittest.main()
