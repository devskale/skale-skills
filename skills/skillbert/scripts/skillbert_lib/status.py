"""skillbert status: pattern matching + pi's isEnabledByOverrides semantics."""
from __future__ import annotations

from .core import (
    USER_SETTINGS,
    filter_entries,
    load_settings,
    scan_packages,
)
from .discovery import (
    is_hidden,
    scan_skill_sources,
    skills_from_plain_paths,
)


def pattern_matches(name: str, pattern: str) -> bool:
    """Does a settings skills[] pattern cover a skill (key may be group/name)?"""
    p = pattern[1:] if pattern[:1] in "+-!" else pattern
    p = p.removeprefix("skills/")
    # exact name / group-name match
    if p == name:
        return True
    # explicit SKILL.md form: skills/<name>/SKILL.md covers <name>
    if p.endswith("/SKILL.md") and p[: -len("/SKILL.md")] == name:
        return True
    # tree glob over prefix: skills/g/** covers g, g/x, g/x/y
    if p.endswith("/**"):
        prefix = p[:-3]
        return name == prefix or name.startswith(prefix + "/")
    if p.endswith("/"):
        return name.startswith(p)
    return False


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


def pkg_skills_filter(settings: dict, source: str) -> list[str] | None:
    """The skills[] filter of one package, or None if not configured."""
    for x in settings.get("packages", []):
        if isinstance(x, dict) and x.get("source") == source:
            v = x.get("skills")
            return v if isinstance(v, list) else None
    return None


def pkg_status(name: str, patterns: list[str] | None) -> tuple[bool | None, str]:
    """Package filter semantics (pi applyPatterns): plain = include set."""
    if patterns is None:
        return True, "default (no package filter — all enabled)"
    includes = [p for p in patterns if not p.startswith(("!", "+", "-"))]
    excl = [p[1:] for p in patterns if p.startswith("!")]
    finc = [p[1:] for p in patterns if p.startswith("+")]
    fexc = [p[1:] for p in patterns if p.startswith("-")]
    enabled = True
    reason = "default (no filter)"
    if includes:
        enabled = any(pattern_matches(name, p) for p in includes)
        reason = f"include-set: {next((p for p in includes if pattern_matches(name, p)), 'not listed')}"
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


def collect_rows() -> list[dict]:
    """All skills across all sources with live status (mirrors pi's load order)."""
    from .discovery import discover_skills
    rows: list[dict] = []
    for label, base, settings_path in scan_skill_sources():
        settings = load_settings(settings_path)
        entries = filter_entries(settings)
        for name, md in discover_skills(base).items():
            enabled, reason = status_of(name, entries)
            rows.append({
                "skill": name, "source": label,
                "scope": "global" if settings_path == USER_SETTINGS else "project",
                "enabled": enabled, "hidden": is_hidden(md), "why": reason, "path": md,
            })
        for name, md in skills_from_plain_paths(settings_path, settings).items():
            if not any(r["skill"] == name and r["source"] == label for r in rows):
                rows.append({
                    "skill": name, "source": f"{label}:path", "scope": "global" if settings_path == USER_SETTINGS else "project",
                    "enabled": True, "hidden": is_hidden(md), "why": "loaded via plain path entry", "path": md,
                })
    # package skills — generic: every package with a skills[] filter
    settings = load_settings(USER_SETTINGS)
    for pkg in scan_packages(settings):
        patterns = pkg_skills_filter(settings, pkg["source"])
        label = f"package:{pkg['source'].rsplit('/', 1)[-1]}"
        for child in sorted(pkg["skills_dir"].iterdir()):
            if child.is_dir() and (child / "SKILL.md").is_file():
                enabled, reason = pkg_status(child.name, patterns)
                rows.append({
                    "skill": child.name, "source": label, "scope": "package",
                    "enabled": enabled, "hidden": is_hidden(child / "SKILL.md"), "why": reason, "path": child / "SKILL.md",
                })
    return rows
