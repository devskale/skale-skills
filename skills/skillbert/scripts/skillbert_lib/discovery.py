"""skillbert discovery: scan skill dirs, find skills/groups, frontmatter."""
from __future__ import annotations

import re
from pathlib import Path

from .core import USER_AGENTS_SKILLS, USER_PI, USER_SETTINGS

FM_RE = re.compile(r"^---\s*\n(.*?)\n---\s*\n", re.DOTALL)


def find_repo_root(cwd: Path) -> Path:
    for d in [cwd, *cwd.parents]:
        if (d / ".git").exists():
            return d
    return cwd


def project_pi_dir() -> Path | None:
    cwd = Path.cwd().resolve()
    root = find_repo_root(cwd)
    for d in [cwd, *cwd.parents]:
        if (d / ".pi" / "settings.json").is_file() or (d / ".pi" / "skills").is_dir():
            return d / ".pi"
        if d == root:
            break
    return None


def scan_skill_dirs() -> list[tuple[str, Path]]:
    """Return (label, baseDir) for every existing skill source, pi order.
    baseDir is the dir CONTAINING skills/ (pi's override baseDir)."""
    return [(lbl, base) for lbl, base, _sp in scan_skill_sources()]


def scan_skill_sources() -> list[tuple[str, Path, Path]]:
    """Return (label, baseDir, settingsPath) for every existing skill source, pi order.
    The settingsPath is decided HERE, at the source of truth — no heuristics downstream."""
    out: list[tuple[str, Path, Path]] = []
    cwd = Path.cwd().resolve()
    root = find_repo_root(cwd)
    # project .pi (skills/ subdir OR plain-path entries in its settings.json)
    ppi = project_pi_dir()
    if ppi and ((ppi / "skills").is_dir() or (ppi / "settings.json").is_file()):
        out.append(("project:.pi", ppi, ppi / "settings.json"))
    # project .agents/skills (cwd + ancestors, stop at repo root, skip user dir)
    for d in [cwd, *cwd.parents]:
        if (d / ".agents" / "skills").is_dir() and (d / ".agents" / "skills") != USER_AGENTS_SKILLS:
            out.append((f"project:.agents:{d.name}", d / ".agents", d / ".agents" / "settings.json"))
        if d == root:
            break
    # user sources: BOTH share ~/.pi/agent/settings.json (pi applies the same
    # override list to each source's baseDir)
    if (USER_PI / "skills").is_dir():
        out.append(("user:.pi", USER_PI, USER_SETTINGS))
    if USER_AGENTS_SKILLS.is_dir():
        out.append(("user:.agents", USER_AGENTS_SKILLS.parent, USER_SETTINGS))
    return out


def discover_skills(base_dir: Path) -> dict[str, Path]:
    """name -> SKILL.md path, recursive. Nested skills get group/name keys."""
    skills_dir = base_dir / "skills"
    if not skills_dir.is_dir():
        return {}
    out: dict[str, Path] = {}
    for md in sorted(skills_dir.rglob("SKILL.md")):
        rel = md.parent.relative_to(skills_dir)
        out[str(rel)] = md  # "name" or "group/name"
    return out


def discover_groups(base_dir: Path) -> dict[str, list[str]]:
    """group name -> member skill keys (subdirs of skills/ without own SKILL.md)."""
    skills_dir = base_dir / "skills"
    if not skills_dir.is_dir():
        return {}
    out: dict[str, list[str]] = {}
    for d in sorted(skills_dir.iterdir()):
        if not d.is_dir() or d.name.startswith("."):
            continue
        if (d / "SKILL.md").exists():
            continue
        # members are the skills INSIDE this group subdir; keys relative to it
        members = [str(md.parent.relative_to(d)) for md in sorted(d.rglob("SKILL.md"))]
        if members:
            out[d.name] = members
    return out


def parse_frontmatter(skill_md: Path) -> dict[str, str]:
    """Minimal YAML frontmatter parser (flat key: value). Skills use flat YAML."""
    text = skill_md.read_text(encoding="utf-8", errors="replace")
    m = FM_RE.match(text)
    if not m:
        return {}
    out: dict[str, str] = {}
    for line in m.group(1).splitlines():
        line = line.strip()
        if not line or line.startswith("#") or ":" not in line:
            continue
        k, _, v = line.partition(":")
        v = v.strip()
        if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
            v = v[1:-1]
        out[k.strip()] = v
    return out


def is_hidden(skill_md: Path) -> bool:
    """True if SKILL.md frontmatter has disable-model-invocation: true."""
    return parse_frontmatter(skill_md).get("disable-model-invocation", "").strip().lower() == "true"


def skill_tokens(skill_md: Path) -> int:
    return max(1, len(skill_md.read_text(encoding="utf-8", errors="replace")) // 4)


def skills_from_plain_paths(settings_path: Path, settings: dict) -> dict[str, Path]:
    """Plain-path entries in skills[] (no /, no prefix): pi loads them like --skill."""
    out: dict[str, Path] = {}
    for e in settings.get("skills", []):
        if "/" in e or e.startswith(("!", "+", "-")):
            continue
        base = (settings_path.parent / e).resolve() if not e.startswith("/") else Path(e)
        if (base / "SKILL.md").is_file():
            out[base.name] = base / "SKILL.md"
    return out
