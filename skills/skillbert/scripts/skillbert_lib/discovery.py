"""skillbert discovery: scan skill dirs, find skills/groups, frontmatter."""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from .core import USER_AGENTS_SKILLS, USER_PI, USER_SETTINGS
from .patterns import SKILL_FILE, covers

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


def walk_skills(root: Path) -> list[Path]:
    """Every SKILL.md pi finds under a skills dir (collectSkillEntries): links are followed, dot
    folders and node_modules skipped, and a folder with a SKILL.md is not searched any deeper."""
    out: list[Path] = []

    def walk(d: Path, above: frozenset[str]) -> None:
        real = os.path.realpath(d)
        if real in above:
            return  # a link back to a parent
        if (d / SKILL_FILE).is_file():
            out.append(d / SKILL_FILE)
            return
        try:
            children = sorted(d.iterdir())
        except OSError:
            return  # loud-ok: unreadable folder, pi skips it too
        for c in children:
            if not c.name.startswith(".") and c.name != "node_modules" and c.is_dir():
                walk(c, above | {real})

    walk(root, frozenset())
    return out


def loose_files(base_dir: Path) -> list[Path]:
    """Single-file skills (`<name>.md`). Not listed, but filters may address them."""
    root = base_dir / "skills"
    return [p for p in root.rglob("*.md") if p.name != SKILL_FILE] if root.is_dir() else []


def discover_skills(base_dir: Path) -> dict[str, Path]:
    """name -> SKILL.md path. Nested skills get group/name keys."""
    skills_dir = base_dir / "skills"
    return {md.parent.relative_to(skills_dir).as_posix(): md
            for md in walk_skills(skills_dir) if md.parent != skills_dir}


def discover_groups(base_dir: Path) -> dict[str, list[str]]:
    """group name -> full member keys (`group/name`). A group is a subdir without own SKILL.md."""
    out: dict[str, list[str]] = {}
    for key in discover_skills(base_dir):
        if "/" in key:
            out.setdefault(key.split("/")[0], []).append(key)
    return out


# ── packages ────────────────────────────────────────────────────────────────

def package_root(source: str) -> Path | None:
    """Where pi installed a package: git clone, npm module or local folder. None when absent."""
    if source.startswith("npm:"):
        spec = source.removeprefix("npm:")
        at = spec.find("@", 1)
        root = USER_PI / "npm" / "node_modules" / (spec[:at] if at > 0 else spec)
    elif source.startswith((".", "/", "~")):
        root = USER_PI / os.path.expanduser(source)
    else:
        spec = re.sub(r"^(git:)?((https?|ssh|git)://)?([^@/]+@)?", "", source)
        spec = re.sub(r"[@#][^/]*$", "", spec).replace(":", "/", 1).removesuffix(".git")
        if "/" not in spec:
            return None
        root = USER_PI / "git" / spec
    return root if root.is_dir() else None


def _package_skills(root: Path, filtered: bool) -> dict[str, Path]:
    """name -> SKILL.md of one package: its `pi.skills` manifest entries, else `skills/`.
    An unfiltered package whose manifest names other resources only brings no skills."""
    try:
        manifest = json.loads((root / "package.json").read_text(encoding="utf-8")).get("pi")
    except (OSError, ValueError, AttributeError):
        manifest = None  # loud-ok: no (readable) manifest = the convention dir
    entries = manifest.get("skills") if isinstance(manifest, dict) else None
    entries = [e for e in entries if isinstance(e, str)] if isinstance(entries, list) else []
    if not entries:
        declares = isinstance(manifest, dict) and any(
            k in manifest for k in ("extensions", "skills", "prompts", "themes"))
        return {} if declares and not filtered else discover_skills(root)
    out: dict[str, Path] = {}
    for entry in entries:
        if entry[:1] in ("!", "+", "-"):
            continue
        dirs = sorted(root.glob(entry)) if any(c in entry for c in "*?") else [root / entry]
        for d in dirs:
            d = Path(os.path.normpath(d.parent if d.name == SKILL_FILE else d))
            for md in walk_skills(d):
                key = md.parent.name if md.parent == d else md.parent.relative_to(d).as_posix()
                out.setdefault(key, md)

    def kept(md: Path) -> bool:
        state = True
        for prefix, on in (("!", False), ("+", True), ("-", False)):
            if any(e.startswith(prefix) and covers(e, md, root) for e in entries):
                state = on
        return state

    return {k: md for k, md in out.items() if kept(md)}


def scan_packages(settings: dict) -> list[dict]:
    """Installed packages that bring skills, with or without a skills[] filter.
    [{source, root, patterns (None = no filter), autoload, skills}]"""
    out: list[dict] = []
    for x in settings.get("packages", []):
        entry = {"source": x} if isinstance(x, str) else x
        if not isinstance(entry, dict):
            continue
        root = package_root(entry.get("source", ""))
        skills = _package_skills(root, x is entry) if root else {}
        if skills:
            patterns = entry.get("skills")
            out.append({"source": entry["source"], "root": root, "skills": skills,
                        "patterns": patterns if isinstance(patterns, list) else None,
                        "autoload": entry.get("autoload") is not False})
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
    """Skills loaded through plain-path entries of a settings file (relative to its folder)."""
    out: dict[str, Path] = {}
    for e in settings.get("skills", []):
        if not isinstance(e, str) or e[:1] in ("!", "+", "-") or "*" in e or "?" in e:
            continue
        d = Path(os.path.normpath(settings_path.parent / os.path.expanduser(e)))
        d = d.parent if d.name == SKILL_FILE else d
        for md in walk_skills(d):
            out.setdefault(md.parent.name if md.parent == d else md.parent.relative_to(d).as_posix(), md)
    return out
