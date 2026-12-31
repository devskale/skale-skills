"""Compare `skillbert list` with what a real pi loads, in throwaway homes.

Usage: pi_parity.py <skillbert.py>. One line per case, `ok …` or `DIFF …`; exit 1 on any DIFF.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SB = str(Path(sys.argv[1]).resolve())
PKG = "git:github.com/u/r"

# name, global settings, skillbert commands to run first
CASES: list[tuple[str, dict, list[str]]] = [
    ("default", {}, []),
    ("wildcards", {"skills": ["!skills/al*/**", "!t?o", "!skills/{beta,x}"]}, []),
    ("bare name, dot folder, + tree-glob",
     {"skills": ["!beta", "+skills/.hidden/dot", "!skills/grp/**", "+skills/grp/**"]}, []),
    ("exact forms", {"skills": ["!skills/**", "+skills/alpha/SKILL.md", "+skills/linked", "+skills/grp/one",
                                "-skills/grp/one"]}, []),
    ("package without filter", {"packages": [PKG]}, []),
    ("package filters", {"packages": [{"source": PKG, "skills": ["pkg-*", "!pkg-b"]}]}, []),
    ("switched by skillbert",
     {"skills": ["-skills/alpha/SKILL.md", "+skills/beta/SKILL.md", "!skills/g*/**"], "packages": [PKG]},
     ["enable alpha", "disable beta", "group enable grp", "disable grp/two", "disable linked", "disable pkg-a"]),
    ("trial and project", {"skills": ["!skills/**"], "packages": [{"source": PKG, "skills": ["pkg-a"]}]},
     ["trial install ../src/tryme", "enable pkg-b --package", "enable alpha --project", "disable proj --project"]),
]


def skill(folder: Path) -> None:
    folder.mkdir(parents=True)
    (folder / "SKILL.md").write_text(f'---\nname: {folder.name}\ndescription: "d"\n---\nx\n', encoding="utf-8")


def pi_loads(home: Path, env: dict[str, str]) -> set[str] | None:
    p = subprocess.Popen(["pi", "--mode", "rpc", "--no-session", "--approve"], cwd=home / "work", env=env, text=True,
                         stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    timer = threading.Timer(40, p.kill)
    timer.start()
    try:
        p.stdin.write('{"type":"get_commands","id":"1"}\n')
        p.stdin.flush()
        for line in p.stdout:
            try:
                d = json.loads(line)
            except ValueError:
                continue  # loud-ok: not a protocol line
            if d.get("command") == "get_commands":
                return {c["name"].removeprefix("skill:") for c in d["data"]["commands"] if c.get("source") == "skill"}
        return None
    finally:
        timer.cancel()
        p.kill()
        p.wait()


def check(case: tuple[str, dict, list[str]]) -> str:
    name, settings, commands = case
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        home = Path(tmp).resolve()
        for s in ("alpha", "beta", "two-x", "tao", "grp/one", "grp/two", ".hidden/dot"):
            skill(home / ".agents/skills" / s)
        skill(home / "dev/linked")
        (home / ".agents/skills/linked").symlink_to(home / "dev/linked")
        for s in ("pkg-a", "pkg-b"):
            skill(home / ".pi/agent/git/github.com/u/r/skills" / s)
        skill(home / "work/.pi/skills/proj")
        skill(home / "src/tryme")
        (home / "work/.git").mkdir()
        (home / "work/.pi/settings.json").write_text("{}", encoding="utf-8")
        (home / ".pi/agent/settings.json").write_text(json.dumps(settings), encoding="utf-8")
        env = {**os.environ, "HOME": str(home), "PI_OFFLINE": "1", "PYTHONDONTWRITEBYTECODE": "1"}
        for v in ("PI_CODING_AGENT_DIR",):
            env.pop(v, None)

        def sb(*args: str) -> str:
            r = subprocess.run([sys.executable, SB, *args], cwd=home / "work", env=env, capture_output=True,
                               text=True, check=False)
            if r.returncode:
                raise RuntimeError(f"skillbert {' '.join(args)}: {r.stderr.strip()}")
            return r.stdout

        try:
            for c in commands:
                sb(*c.split())
            ours = {r["skill"].split("/")[-1] for r in json.loads(sb("list", "--json")) if r["enabled"]}
        except RuntimeError as e:
            return f"DIFF {name}: {e}"
        theirs = pi_loads(home, env)
        if theirs is None:
            return f"DIFF {name}: pi gave no answer"
        if ours != theirs:
            return f"DIFF {name}: only pi {sorted(theirs - ours)}, only skillbert {sorted(ours - theirs)}"
        return f"ok {name}: {', '.join(sorted(ours)) or 'nothing'}"


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        lines = list(pool.map(check, CASES))
    print("\n".join(lines))
    sys.exit(any(line.startswith("DIFF") for line in lines))
