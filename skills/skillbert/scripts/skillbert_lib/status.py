"""skillbert status: what pi loads, by pi's own filter rules."""
from __future__ import annotations

from pathlib import Path

from .core import USER_SETTINGS, filter_entries, load_settings
from .discovery import (
    discover_skills,
    is_hidden,
    loose_files,
    scan_packages,
    scan_skill_sources,
    skills_from_plain_paths,
)
from .patterns import covers, is_override, is_wildcard


def status_of(md: Path, base: Path, entries: list[str]) -> tuple[bool, str]:
    """pi's isEnabledByOverrides for one skill: `!` off, then `+` on, then `-` off."""
    enabled, reason = True, "default (no filter)"
    for prefix, state in (("!", False), ("+", True), ("-", False)):
        for e in entries:
            if e.startswith(prefix) and covers(e, md, base):
                enabled, reason = state, f"{prefix} {e[1:]}"
    return enabled, reason


def pkg_status(md: Path, base: Path, patterns: list[str] | None, autoload: bool = True) -> tuple[bool, str]:
    """pi's package filter: plain entries form an include-set, `[]` switches everything off."""
    if not autoload:
        enabled, reason = False, "autoload: false"
        for p in patterns or []:
            if covers(p, md, base):
                enabled, reason = p[:1] not in ("-", "!"), p
        return enabled, reason
    if patterns is None:
        return True, "default (no package filter — all enabled)"
    if not patterns:
        return False, "empty package filter ([] = nothing loads)"
    includes = [p for p in patterns if not is_override(p)]
    hit = next((p for p in includes if covers(p, md, base)), None)
    enabled, reason = status_of(md, base, patterns)
    if includes and reason == "default (no filter)":
        return hit is not None, f"include-set: {hit or 'not listed'}"
    return enabled, reason


def collect_rows() -> list[dict]:
    """All skills across all sources with live status (mirrors pi's load order)."""
    rows: list[dict] = []
    seen_settings: set[Path] = set()

    def add(name: str, md: Path, source: str, scope: str, base: Path, settings_path: Path,
            status: tuple[bool, str]) -> None:
        rows.append({"skill": name, "source": source, "scope": scope, "enabled": status[0],
                     "hidden": is_hidden(md), "why": status[1], "path": md, "base": base,
                     "settings": settings_path})

    for label, base, settings_path in scan_skill_sources():
        settings = load_settings(settings_path)
        entries = filter_entries(settings)
        scope = "global" if settings_path == USER_SETTINGS else "project"
        listed = {r["path"] for r in rows}
        for name, md in discover_skills(base).items():
            add(name, md, label, scope, base, settings_path, status_of(md, base, entries))
        if settings_path in seen_settings:
            continue
        seen_settings.add(settings_path)
        listed |= {r["path"] for r in rows}
        for name, md in skills_from_plain_paths(settings_path, settings).items():
            if md not in listed:
                on, why = status_of(md, settings_path.parent, entries)
                add(name, md, f"{label}:path", scope, settings_path.parent, settings_path,
                    (on, "loaded via plain path entry" if on else why))
    for pkg in scan_packages(load_settings(USER_SETTINGS)):
        label = f"package:{pkg['source'].rsplit('/', 1)[-1]}"
        for name, md in pkg["skills"].items():
            add(name, md, label, "package", pkg["root"], USER_SETTINGS,
                pkg_status(md, pkg["root"], pkg["patterns"], pkg["autoload"]))
            rows[-1]["package"] = pkg["source"]
    return rows


def unused_entries(rows: list[dict]) -> tuple[list[str], list[str]]:
    """Global override entries that address nothing: (stale, wildcards).
    A wildcard is a rule for skills to come as well, so it never counts as stale."""
    files = [(r["path"], r["base"]) for r in rows if r["scope"] == "global"]
    files += [(p, base) for _l, base, sp in scan_skill_sources() if sp == USER_SETTINGS
              for p in loose_files(base)]
    unused = [e for e in filter_entries(load_settings(USER_SETTINGS))
              if is_override(e) and not any(covers(e, md, base) for md, base in files)]
    return [e for e in unused if not is_wildcard(e)], [e for e in unused if is_wildcard(e)]
