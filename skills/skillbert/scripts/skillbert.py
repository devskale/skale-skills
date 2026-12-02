#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""
skillbert — manage pi skill enablement across global and project scopes.

Sources scanned (same order pi loads them):
  project .pi/skills/        (baseDir <projekt>/.pi, trusted projects only)
  project .agents/skills/    (baseDir <projekt>/.agents, cwd + ancestors to repo root)
  user   ~/.pi/agent/skills/ (baseDir ~/.pi/agent)
  user   ~/.agents/skills/   (baseDir ~/.agents)
  package skills (skale-skills) — read-only view + delegation hint to skill-filter.sh

Filter semantics (pi package-manager, verified):
  default: everything enabled
  !pattern   glob-exclude (minimatch: matches rel path, filename, parent dir)
  +path      force-include exact (overrides !)
  -path      force-exclude exact (overrides + — strongest)

Commands:
  list [--json]              all skills, status, source, scope
  enable <name> [--project]   force-include (+) in global or project skills[]
  disable <name> [--project]  glob-exclude (!) in global or project skills[]
  why <name>                 which filter entry causes the current status
  doctor                     config sanity: stale patterns, empty scopes
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HOME = Path.home()
USER_PI = HOME / ".pi" / "agent"
USER_SETTINGS = USER_PI / "settings.json"
USER_PI_SKILLS = USER_PI / "skills"
USER_AGENTS = HOME / ".agents"                # baseDir for ~/.agents/skills
USER_AGENTS_SKILLS = USER_AGENTS / "skills"   # the skills dir itself

# skills that must never be disabled (skillbert manages itself)
MUST_HAVES = {"skillbert", "web-search", "fetch-url"}


def die(msg: str) -> "None":
    print(f"skillbert: error: {msg}", file=sys.stderr)
    sys.exit(1)


def info(msg: str) -> "None":
    print(f"skillbert: {msg}", file=sys.stderr)


def find_repo_root(start: Path) -> Path:
    """Walk up from start to the first git root (like pi does)."""
    for d in [start, *start.parents]:
        if (d / ".git").exists():
            return d
    return start


def project_pi_dir() -> Path | None:
    """Nearest .pi directory from cwd to repo root (pi project scope)."""
    cwd = Path.cwd().resolve()
    root = find_repo_root(cwd)
    for d in [cwd, *cwd.parents]:
        if d == root or root in d.parents:
            if (d / ".pi").is_dir():
                return d / ".pi"
        if d == root:
            break
    return None


def scan_skill_dirs() -> list[tuple[str, Path]]:
    """Return (label, baseDir) for every existing skill source, pi order."""
    out: list[tuple[str, Path]] = []
    cwd = Path.cwd().resolve()
    root = find_repo_root(cwd)
    # project .pi/skills
    ppi = project_pi_dir()
    if ppi and (ppi / "skills").is_dir():
        out.append(("project:.pi", ppi))
    # project .agents/skills (cwd + ancestors, stop at repo root, skip user dir)
    for d in [cwd, *cwd.parents]:
        if (d / ".agents" / "skills").is_dir() and (d / ".agents" / "skills") != USER_AGENTS_SKILLS:
            out.append((f"project:.agents:{d.name}", d / ".agents"))
        if d == root:
            break
    if USER_PI_SKILLS.is_dir():
        out.append(("user:.pi", USER_PI))
    if USER_AGENTS_SKILLS.is_dir():
        out.append(("user:.agents", USER_AGENTS))
    return out


def discover_skills(base_dir: Path) -> dict[str, Path]:
    """name -> SKILL.md path for skills directly under base_dir/skills/."""
    skills_dir = base_dir / "skills"
    if not skills_dir.is_dir():
        return {}
    out: dict[str, Path] = {}
    for child in sorted(skills_dir.iterdir()):
        if child.is_dir() and (child / "SKILL.md").is_file():
            out[child.name] = child / "SKILL.md"
    return out


def load_settings(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        die(f"invalid JSON in {path}: {e}")


def save_settings(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def filter_entries(settings: dict) -> list[str]:
    v = settings.get("skills", [])
    return v if isinstance(v, list) else []


# --- minimatch-lite: we only need the patterns skillbert itself writes ---
# pi matches: rel path, filename, parent-dir name, and full posix path.
# skillbert writes patterns as `skills/<name>/**` (glob) and `skills/<name>` (exact).

def pattern_matches(name: str, pattern: str) -> bool:
    """True if a !pattern pi-style glob would exclude skill <name>."""
    p = pattern.strip("/")
    cands = [
        p == f"skills/{name}",           # parent dir rel path
        p == f"skills/{name}/**",        # tree glob
        p == name,                       # bare name (pi matches parent-dir name)
        p == f"skills/{name}/SKILL.md",  # file rel path
    ]
    return any(cands)


def status_of(name: str, entries: list[str]) -> tuple[bool, str]:
    """Replicate pi's isEnabledByOverrides for one skill. Returns (enabled, reason)."""
    excl = [e[1:] for e in entries if e.startswith("!")]
    finc = [e[1:] for e in entries if e.startswith("+")]
    fexc = [e[1:] for e in entries if e.startswith("-")]
    enabled = True
    reason = "default (no filter)"
    for p in excl:
        if pattern_matches(name, p):
            enabled = False
            reason = f"! {p}"
    for p in finc:
        if pattern_matches(name, p):
            enabled = True
            reason = f"+ {p}"
    for p in fexc:
        if pattern_matches(name, p):
            enabled = False
            reason = f"- {p}"
    return enabled, reason


def cmd_list(as_json: bool) -> None:
    rows: list[dict] = []
    for label, base in scan_skill_dirs():
        settings_path = USER_SETTINGS if base in (USER_PI, USER_AGENTS) else base / "settings.json"
        entries = filter_entries(load_settings(settings_path))
        for name in discover_skills(base):
            enabled, reason = status_of(name, entries)
            rows.append({
                "skill": name,
                "source": label,
                "scope": "global" if settings_path == USER_SETTINGS else "project",
                "enabled": enabled,
                "why": reason,
            })
    # package skills (skale-skills) — read-only view
    pkg = HOME / ".pi" / "agent" / "git" / "github.com" / "devskale" / "skale-skills" / "skills"
    if pkg.is_dir():
        for child in sorted(pkg.iterdir()):
            if child.is_dir() and (child / "SKILL.md").is_file():
                rows.append({
                    "skill": child.name,
                    "source": "package:skale-skills",
                    "scope": "package",
                    "enabled": None,
                    "why": "managed by scripts/skill-filter.sh",
                })
    if as_json:
        print(json.dumps(rows, indent=2))
        return
    # nice table: enabled first, then package, then disabled (collapsed count)
    enabled = [r for r in rows if r["enabled"]]
    disabled = [r for r in rows if r["enabled"] is False]
    pkg_rows = [r for r in rows if r["enabled"] is None]
    w_skill = max(len(r["skill"]) for r in rows) if rows else 10
    w_src = max(len(r["source"]) for r in rows) if rows else 10
    print(f"| {"SKILL":<{w_skill}} | {"STATUS":<8} | {"SOURCE":<{w_src}} | WHY")
    print(f"|{"-" * (w_skill + 2)}|{"-" * 10}|{"-" * (w_src + 2)}|{"-" * 30}")
    for r in enabled:
        print(f"| {r['skill']:<{w_skill}} | {"ON":<8} | {r['source']:<{w_src}} | {r['why']}")
    for r in pkg_rows:
        print(f"| {r['skill']:<{w_skill}} | {"PKG":<8} | {r['source']:<{w_src}} | skill-filter.sh")
    for r in disabled:
        print(f"| {r['skill']:<{w_skill}} | {"off":<8} | {r['source']:<{w_src}} | {r['why']}")
    print(f"\n{len(enabled)} on · {len(disabled)} off · {len(pkg_rows)} package (skill-filter.sh)")


def target_settings(project: bool) -> tuple[Path, str]:
    if project:
        ppi = project_pi_dir()
        if ppi is None:
            die("no .pi directory found from cwd to repo root — create <projekt>/.pi/ first")
        return ppi / "settings.json", "project"
    return USER_SETTINGS, "global"


def cmd_enable(name: str, project: bool) -> None:
    if name in MUST_HAVES and not project:
        info(f"{name} is a must-have — already enabled by default, nothing to do")
        return
    path, scope = target_settings(project)
    data = load_settings(path)
    entries = filter_entries(data)
    entries = [e for e in entries if not (e.startswith(("!", "-", "+")) ) or not pattern_matches(name, e[1:])]
    entry = f"+skills/{name}"
    if entry not in entries:
        entries.append(entry)
    data["skills"] = entries
    save_settings(path, data)
    print(f"enabled {name} ({scope}, {path}): +skills/{name}")
    print("restart pi (or /reload) to apply")


def cmd_disable(name: str, project: bool) -> None:
    if name in MUST_HAVES:
        die(f"{name} is a must-have and cannot be disabled")
    path, scope = target_settings(project)
    data = load_settings(path)
    entries = filter_entries(data)
    entries = [e for e in entries if not (e.startswith(("!", "-", "+")) ) or not pattern_matches(name, e[1:])]
    entry = f"!skills/{name}/**"
    if entry not in entries:
        entries.append(entry)
    data["skills"] = entries
    save_settings(path, data)
    print(f"disabled {name} ({scope}, {path}): !skills/{name}/**")
    print("restart pi (or /reload) to apply")


def cmd_why(name: str) -> None:
    found = False
    for label, base in scan_skill_dirs():
        settings_path = USER_SETTINGS if base in (USER_PI, USER_AGENTS) else base / "settings.json"
        entries = filter_entries(load_settings(settings_path))
        if name in discover_skills(base):
            found = True
            enabled, reason = status_of(name, entries)
            print(f"{name} [{label}] -> {'ENABLED' if enabled else 'DISABLED'} because: {reason}")
            print(f"  filter source: {settings_path}")
    if not found:
        print(f"{name}: not found in any scanned skill source")


def cmd_doctor() -> None:
    problems = 0
    # aggregate: settings file -> union of known skills across ALL sources using it
    by_settings: dict[Path, set[str]] = {}
    for _label, base in scan_skill_dirs():
        settings_path = USER_SETTINGS if base in (USER_PI, USER_AGENTS) else base / "settings.json"
        by_settings.setdefault(settings_path, set()).update(discover_skills(base))
    for settings_path, known in by_settings.items():
        for e in filter_entries(load_settings(settings_path)):
            if e.startswith(("!", "+", "-")):
                m = re.sub(r"^[/!+-]", "", e).removeprefix("skills/").removesuffix("/**").removesuffix("/SKILL.md")
                if m and m not in known:
                    print(f"stale pattern in {settings_path}: {e} (no such skill: {m})")
                    problems += 1
    if problems == 0:
        print("ok: no stale filter patterns")
    else:
        print(f"{problems} stale pattern(s) — remove them to keep the filter clean")


def main() -> None:
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd, rest = args[0], args[1:]
    if cmd == "list":
        cmd_list("--json" in rest)
    elif cmd == "enable" and len(rest) >= 1:
        cmd_enable(rest[0], "--project" in rest)
    elif cmd == "disable" and len(rest) >= 1:
        cmd_disable(rest[0], "--project" in rest)
    elif cmd == "why" and len(rest) >= 1:
        cmd_why(rest[0])
    elif cmd == "doctor":
        cmd_doctor()
    else:
        die(f"unknown command or missing arg: {' '.join(args)} — see --help")


if __name__ == "__main__":
    main()
