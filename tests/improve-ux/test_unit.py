"""improve-ux: whole runs of the command against throwaway folders and fake tools (offline)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
SCRIPT = REPO / "skills" / "improve-ux" / "scripts" / "improve_ux.py"
SITES = REPO / "skills" / "improve-ux" / "references" / "SITES.md"


class Run(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp()).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.data = self.tmp / "data" / "skale-skills" / "improve-ux"
        self.cache = self.tmp / "cache" / "skale-skills" / "improve-ux"
        self.proj = self.project("proj")
        self.tool("curl", 'case "$*" in *dead.example*) printf 000;; *shy.example*) printf 403;; *) printf 200;; esac')

    def project(self, name: str) -> Path:
        d = self.tmp / name
        (d / ".git").mkdir(parents=True)
        return d

    def tool(self, name: str, body: str) -> None:
        p = self.bin / name
        p.write_text(f"#!/bin/sh\n{body}\n")
        p.chmod(0o755)

    def ux(self, *args: str, want: int = 0, cwd: "Path | None" = None) -> str:
        """stdout + stderr of one run; fails unless it exits with `want`."""
        env = {"HOME": str(self.tmp), "PATH": f"{self.bin}:/usr/bin:/bin", "LANG": "en_US.UTF-8",
               "XDG_CACHE_HOME": str(self.tmp / "cache"), "XDG_DATA_HOME": str(self.tmp / "data")}
        r = subprocess.run([sys.executable, str(SCRIPT), *args], capture_output=True, text=True, env=env,
                           cwd=cwd or self.proj, timeout=30, check=False)
        out = r.stdout + r.stderr
        self.assertEqual(r.returncode, want, out)
        return out

    def ledger(self, name: str) -> dict:
        return json.loads((self.data / "targets" / f"{name}.json").read_text())

    def findings(self, name: str) -> list:
        return [f for p in self.ledger(name)["passes"] for f in p["findings"]]


class Ledger(Run):
    def test_add_set_show(self) -> None:
        self.ux("ledger", "init", "Checkout page", "--stack", "React")
        self.assertIn("F1", self.ux("ledger", "add", "button 32px", "--severity", "blocker", "--citation", "WCAG 2.5.5"))
        self.ux("ledger", "add", "slow drawer")
        self.ux("ledger", "set", "f1", "fixed", "--fix", "44px")
        f1, f2 = self.findings("checkout-page")
        self.assertEqual((f1["status"], f1["fix"], f1["citation"], f2["id"], f2["status"]),
                         ("fixed", "44px", "WCAG 2.5.5", "F2", "open"))
        out = self.ux("ledger", "show")
        self.assertLess(out.index("slow drawer"), out.index("button 32px"))
        self.assertIn("1 open item", out)
        self.ux("ledger", "set", "F1", "F2", "open")
        self.assertIn("2 open item", self.ux("ledger", "show", "Checkout page"))
        self.assertIn("F9", self.ux("ledger", "set", "F1", "F9", "fixed", want=1))
        self.assertEqual({f["status"] for f in self.findings("checkout-page")}, {"open"})
        self.ux("ledger", "init", "Checkout page", want=1)

    def test_finding_never_lands_in_another_project(self) -> None:
        self.ux("ledger", "init", "other", cwd=self.project("elsewhere"))
        self.assertIn("proj F1", self.ux("ledger", "add", "mine"))
        self.assertEqual(self.findings("other"), [])
        self.assertEqual(len(self.findings("proj")), 1)

    def test_same_folder_name_elsewhere_is_refused(self) -> None:
        self.ux("ledger", "add", "first")
        twin = self.tmp / "x" / "proj"
        (twin / ".git").mkdir(parents=True)
        self.assertIn("belongs to another folder", self.ux("ledger", "add", "second", cwd=twin, want=1))
        self.assertEqual(len(self.findings("proj")), 1)

    def test_subfolder_uses_the_project_ledger(self) -> None:
        sub = self.proj / "src" / "ui"
        sub.mkdir(parents=True)
        self.ux("ledger", "add", "from above")
        self.ux("ledger", "add", "from below", cwd=sub)
        self.assertEqual(len(self.findings("proj")), 2)

    def test_two_ledgers_of_one_folder_need_a_name(self) -> None:
        self.ux("ledger", "init", "a")
        self.ux("ledger", "init", "b")
        self.assertIn("name one", self.ux("ledger", "add", "x", want=1))
        self.ux("ledger", "add", "x", "--target", "b")
        self.assertEqual((len(self.findings("a")), len(self.findings("b"))), (0, 1))

    def test_mistyped_options_write_nothing(self) -> None:
        for args in (["add", "small", "--citaton", "WCAG"], ["add", "small", "--sev", "major"], ["add", "a", "b"],
                     ["add", "x", "--severity", "huge"], ["add", " "], ["init", "--stak", "React", "foo"], ["add"],
                     ["set", "F1"], ["bogus"], []):
            self.ux("ledger", *args, want=2)
        self.assertFalse((self.data / "targets").exists())

    def test_names_in_every_script(self) -> None:
        for name, file in (("äöü Übersicht", "äöü-übersicht"), ("日本", "日本")):
            self.ux("ledger", "init", name)
            self.assertEqual(self.ledger(file)["target"], name)
        self.ux("ledger", "init", "--", "!!", want=2)

    def test_open_duplicate_is_refused(self) -> None:
        self.ux("ledger", "add", "same")
        self.assertIn("F1", self.ux("ledger", "add", "same", "--status", "fixed", want=1))
        self.ux("ledger", "set", "F1", "fixed")
        self.assertIn("F2", self.ux("ledger", "add", "same"))

    def test_cap_counts_kept_changes_only(self) -> None:
        for i in range(8):
            self.assertNotIn("cap", self.ux("ledger", "add", f"finding {i}"))
        self.assertNotIn("cap", self.ux("ledger", "set", *[f"F{i}" for i in range(1, 8)], "fixed"))
        self.assertIn("8 kept changes", self.ux("ledger", "set", "F8", "fixed"))
        self.assertIn("8 kept changes", self.ux("ledger", "show"))
        self.assertNotIn("cap", self.ux("ledger", "add", "next", "--scope", "second pass"))

    def test_missing_and_damaged(self) -> None:
        self.ux("ledger", "init", "other", cwd=self.project("elsewhere"))
        self.assertIn("there are: other", self.ux("ledger", "show", want=1))
        p = self.data / "targets" / "other.json"
        p.write_text("{broken")
        self.assertIn("nothing was changed", self.ux("ledger", "add", "x", "--target", "other", want=1))
        self.assertEqual(p.read_text(), "{broken")


class Migration(Run):
    def test_old_cache_data_is_copied_once_and_stays(self) -> None:
        (self.cache / "targets").mkdir(parents=True)
        old = {"target": "proj", "stack": None, "passes": [{"date": "2026-09-12", "scope": "s", "findings": [
            {"id": "F4", "severity": "minor", "issue": "old one", "status": "open"}]}]}
        (self.cache / "targets" / "proj.json").write_text(json.dumps(old))
        (self.cache / "ratings.json").write_text(json.dumps(
            {"sites": {"www.hover.dev": {"uses": 2, "helped": 1}, "hover.dev": {"uses": 1, "helped": 1, "note": "n"}}}))
        out = self.ux("ledger", "show")
        self.assertIn("old one", out)
        self.assertIn("now live in", out)
        self.assertIn("F5", self.ux("ledger", "add", "new one"))
        self.assertEqual(json.loads((self.cache / "targets" / "proj.json").read_text()), old)
        self.assertIn("2/3  hover.dev  — n", self.ux("rate", "--top"))


class Ratings(Run):
    def test_rate_and_order(self) -> None:
        self.ux("rate", "once.example", "--helped")
        for _ in range(9):
            self.ux("rate", "https://www.Often.example/page", "--helped", "--note", "good")
        self.assertIn("did not help", self.ux("rate", "never.example"))
        out = self.ux("rate", "--top")
        self.assertIn("9/9  often.example  — good", out)
        self.assertLess(out.index("often"), out.index("once"))
        self.assertLess(out.index("once"), out.index("never"))
        self.assertNotIn("once", self.ux("rate", "--top", "1"))

    def test_bad_input(self) -> None:
        for args in ([], ["not a site"], ["nodot"], ["a.example", "--bogus"], ["--top", "abc"], ["--top", "0"],
                     ["a.example", "--top"]):
            self.ux("rate", *args, want=2)
        self.assertFalse((self.data / "ratings.json").exists())

    def test_damaged_file_is_kept(self) -> None:
        self.data.mkdir(parents=True)
        (self.data / "ratings.json").write_text("{broken")
        self.assertIn("nothing was changed", self.ux("rate", "a.example", want=1))
        self.assertEqual((self.data / "ratings.json").read_text(), "{broken")

    def test_unlisted_site_is_said(self) -> None:
        self.assertIn("in no list yet", self.ux("rate", "a.example"))
        self.assertNotIn("in no list yet", self.ux("rate", "ui.shadcn.com"))

    def test_sites_lists_shipped_and_own_best_first(self) -> None:
        self.ux("add", "https://own.example", "tables | charts", "--group", "Brand new")
        self.ux("rate", "own.example", "--helped")
        lines = self.ux("sites").splitlines()
        self.assertIn("1/1  https://own.example  [Brand new]  tables | charts", lines[0])
        self.assertIn("ui.shadcn.com", self.ux("sites", "shadcn"))
        self.ux("sites", "zzzz", want=1)


class Add(Run):
    def setUp(self) -> None:
        super().setUp()
        self.file = self.tmp / "s.md"
        shutil.copy(SITES, self.file)

    def rows(self, group: str) -> str:
        return self.file.read_text().split(f"## {group}\n")[1].split("\n## ")[0]

    def test_default_is_the_own_list(self) -> None:
        before = SITES.read_bytes()
        self.ux("add", "https://new.example", "focus")
        self.assertEqual(SITES.read_bytes(), before)
        self.assertIn("new.example", (self.data / "sites.md").read_text())
        self.ux("add", "https://www.new.example/other", "again", want=1)
        self.ux("add", "https://ui.shadcn.com/x", "shipped already", want=1)

    def test_group(self) -> None:
        self.ux("add", "https://part.example", "f", "--group", "real-world", "--file", str(self.file))
        self.assertRegex(self.rows("Systems & real-world patterns"), r"\|-+\|-+\|\n\| \[part\.example\]")
        self.ux("add", "https://new.example", "f", "--group", "Brand new group", "--file", str(self.file))
        self.assertIn("new.example", self.rows("Brand new group"))
        before = self.file.read_text()
        self.ux("add", "https://two.example", "f", "--group", "s", "--file", str(self.file), want=2)
        self.ux("add", "https://two.example", "f", "--group", "Ratings protocol", "--file", str(self.file), want=2)
        self.assertEqual(self.file.read_text(), before)

    def test_similar_host_is_another_site(self) -> None:
        self.ux("add", "https://dcn.com", "f")           # part of ui.shadcn.com
        self.ux("add", "https://github.com/a/b", "f")    # another GitHub repo is listed
        self.ux("add", "https://github.com/jakubkrehel/skills/tree/main", "f", want=1)

    def test_reachability(self) -> None:
        self.assertIn("--force", self.ux("add", "https://dead.example", "f", want=1))
        self.ux("add", "https://dead.example", "f", "--force")
        self.assertIn("blocks scripts (403)", self.ux("add", "https://shy.example", "f"))

    def test_bad_input(self) -> None:
        for args in (["notaurl", "f"], ["https://a.example"], ["https://a.example", " "], [],
                     ["https://a.example", "f", "--fil", "x"], ["https://a.example", "f", "--file", "/nowhere.md"]):
            self.ux("add", *args, want=2)
        self.assertFalse(self.data.exists())


class Discover(Run):
    def search(self, *urls: str) -> None:
        self.tool("web-search", "echo '%s'" % json.dumps([{"title": "T|x", "href": u} for u in urls]))

    def test_candidates_once_then_all(self) -> None:
        self.search("https://a.example/1", "https://a.example/2", "https://ui.shadcn.com", "https://www.medium.com/x")
        out = self.ux("discover")
        self.assertIn("1 candidate(s)", out)
        self.assertIn("https://a.example/1  T/x  (reachable)", out)
        out = self.ux("discover")
        self.assertIn("0 candidate(s), 1 shown in an earlier run", out)
        self.assertIn("https://a.example/1", self.ux("discover", "--all"))

    def test_failed_searches_give_the_reason(self) -> None:
        self.tool("web-search", "echo 'key rejected' >&2; exit 1")
        out = self.ux("discover", want=1)
        self.assertIn("key rejected", out)
        self.assertIn("all 6 searches failed", out)
        self.tool("web-search", """echo '[{"error": "quota used up"}]'""")
        self.assertIn("quota used up", self.ux("discover", want=1))
        self.tool("web-search", """case "$*" in *table*) echo nope >&2; exit 1;; *) echo '[{"href": "https://b.example"}]';; esac""")
        out = self.ux("discover")
        self.assertIn("nope", out)
        self.assertIn("https://b.example", out)

    def test_x_needs_peep(self) -> None:
        self.search("https://a.example")
        self.assertIn("peep", self.ux("discover", "--x", want=1))
        self.tool("peep", """echo '[{"url": "https://x.com/p/1", "text": "see https://fromx.example/a"}]'""")
        self.assertIn("https://fromx.example/a", self.ux("discover", "--x"))

    def test_bad_input(self) -> None:
        self.search("https://a.example")
        for args in (["--bogus"], ["-n", "0"], ["-n"], ["extra"]):
            self.ux("discover", *args, want=2)


class Axe(Run):
    def violations(self, *impacts: str) -> None:
        lib = self.cache
        lib.mkdir(parents=True)
        for v in SCRIPT.read_text().splitlines():
            if v.startswith("AXE_VERSION"):
                (lib / f"axe-{v.split(chr(34))[1]}.min.js").write_text("x" * 130_000)
        out = {"url": "http://p", "v": [{"id": f"rule{i}", "impact": m, "help": "h", "at": ["a", "b"]}
                                        for i, m in enumerate(impacts)]}
        self.tool("rodney", f"""echo "$2" | wc -c >> "{self.tmp}/calls"
case "$2" in *axe.run*) echo '{json.dumps(out)}';; *) echo 1;; esac""")

    def test_serious_fails_the_gate(self) -> None:
        self.violations("serious", "minor")
        out = self.ux("axe", want=1)
        self.assertIn("[serious] rule0: h — a, b", out)
        self.assertIn("2 violation(s), 1 serious or critical", out)
        sizes = [int(n) for n in (self.tmp / "calls").read_text().split()]
        self.assertEqual(len(sizes), 5)              # reset, three pieces, run
        self.assertLess(max(sizes), 128 * 1024)      # Linux limit for one argument

    def test_moderate_passes(self) -> None:
        self.violations("moderate")
        self.ux("axe")

    def test_browser_error_is_no_pass(self) -> None:
        self.violations()
        self.tool("rodney", "echo 'no active session' >&2; exit 1")
        self.assertIn("no active session", self.ux("axe", want=1))


if __name__ == "__main__":
    unittest.main()
