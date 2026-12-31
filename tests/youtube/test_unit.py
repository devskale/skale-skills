#!/usr/bin/env python3
"""Network-independent unit tests for the youtube skill's core logic.

Covers the parts that give the skill its intelligence but that the live
test.sh smoke test can't reach deterministically: age/duration/views parsing,
deep-mode filtering (passes_filters) and ranking (score_video), and the
list-artifact parsing helpers.

Run:  python3 tests/youtube/test_unit.py
      (or via test.sh section [13])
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
        self.assertEqual(search.slugify("Über café"), "ber-caf")  # non-ascii stripped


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
        import subprocess as real_sp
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
        import subprocess as real_sp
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
                body = open("lists/deeptech-physics.md").read()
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


class TestBackendSelection(unittest.TestCase):
    def test_auto_prefers_ytdlp_when_installed(self):
        self.assertEqual(search._resolve_backend("auto", has_ytdlp=True), "ytdlp")

    def test_auto_falls_back_to_invidious_without_ytdlp(self):
        self.assertEqual(search._resolve_backend("auto", has_ytdlp=False), "invidious")

    def test_auto_uses_invidious_for_channel_and_hosts_override(self):
        self.assertEqual(search._resolve_backend("auto", has_channel=True, has_ytdlp=True), "invidious")
        self.assertEqual(search._resolve_backend("auto", has_hosts_env=True, has_ytdlp=True), "invidious")

    def test_explicit_flags_always_win(self):
        self.assertEqual(search._resolve_backend("invidious", has_ytdlp=True), "invidious")
        self.assertEqual(search._resolve_backend("ytdlp", has_hosts_env=True, has_ytdlp=False), "ytdlp")


if __name__ == "__main__":
    unittest.main()
