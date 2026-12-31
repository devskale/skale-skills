"""skillbert cleanup: best-of-class cleanup sweep."""
from __future__ import annotations

import os
from pathlib import Path

from .core import (
    AGENT_SKILLS,
    USER_AGENTS_SKILLS,
    USER_PI_SKILLS,
    USER_SETTINGS,
    load_settings,
    load_state,
    save_settings,
    save_state,
)
from .discovery import parse_frontmatter
from .status import collect_rows, unused_entries


def _files_in(folder: Path) -> list[str]:
    """Everything in a folder that is not itself a folder (links count), .DS_Store aside."""
    return [f for _root, dirs, files in os.walk(folder)
            for f in [*files, *(d for d in dirs if (Path(_root) / d).is_symlink())]
            if f != ".DS_Store"]


def _remove_empty(folder: Path) -> None:
    """Remove a folder tree that holds no files. rmdir refuses anything that appeared since."""
    for root, _dirs, files in os.walk(folder, topdown=False):
        for f in files:
            if f == ".DS_Store":
                (Path(root) / f).unlink()
        Path(root).rmdir()

# ── cleanup ─────────────────────────────────────────────────────────────────

def cmd_cleanup(apply: bool = False) -> None:
    """Best-of-class cleanup sweep. Finds and (with --apply) fixes:
    1. dangling symlinks in skill dirs (broken by moves/migrations) → remove
    2. stale patterns in settings.json skills[] (cover nothing) → remove; wildcards → report
    3. stale counters in state file (group/skill gone) → remove
    4. empty skill dirs → remove; dirs with files but without a skill → report
    5. duplicate skills across sources (same name, both reachable) → report
    6. broken frontmatter (missing description) → report
    Safety: never touches ON/MANUAL skills; removals only with --apply."""
    findings: list[tuple[str, str, bool]] = []  # (kind, detail, fixable)
    # 1. dangling symlinks (pi skill dirs + shares in every agent dir)
    share_dirs = {a.dir: "dangling-share" for a in AGENT_SKILLS.values()}
    for d in (USER_PI_SKILLS, USER_AGENTS_SKILLS, *share_dirs):
        if not d.is_dir():
            continue
        for child in sorted(d.iterdir()):
            if child.is_symlink() and not child.exists():
                kind = share_dirs.get(d, "dangling-symlink")
                findings.append((kind, str(child), True))
    # 2. stale patterns
    rows = collect_rows()
    known = {r["skill"] for r in rows}
    stale, wildcards = unused_entries(rows)
    findings += [("stale-pattern", e, True) for e in stale]
    findings += [("unused-wildcard", e, False) for e in wildcards]
    # 3. stale counters
    state = load_state()
    for g, c in state.get("counters", {}).items():
        if c.get("trial"):
            alive = any(Path(p).exists() for p in c.get("paths", []))
        elif c.get("members"):
            alive = any(m in known for m in c["members"])
        else:
            alive = any(k.startswith(g + "/") for k in known)
        if not alive:
            findings.append(("stale-counter", g, True))
    # 4. empty skill dirs (not groups, no SKILL.md, no members)
    for d in (USER_PI_SKILLS, USER_AGENTS_SKILLS):
        if not d.is_dir():
            continue
        for child in sorted(d.iterdir()):
            if not child.is_dir() or child.is_symlink() or child.name.startswith("."):
                continue
            if any(Path(r["path"]).is_relative_to(child) for r in rows):
                continue
            has_files = bool(_files_in(child))
            findings.append(("no-skill-inside" if has_files else "empty-dir", str(child), not has_files))
    # 5. duplicates (report only)
    by_base: dict[str, list[str]] = {}
    for r in rows:
        if r["enabled"]:
            by_base.setdefault(r["skill"].split("/")[-1], []).append(r["source"])
    for base, srcs in by_base.items():
        if len(srcs) > 1:
            findings.append(("duplicate-active", f"{base} ({', '.join(srcs)})", False))
    # 6. broken frontmatter (report only)
    for r in rows:
        fm = parse_frontmatter(r["path"])
        if not fm.get("description", "").strip():
            findings.append(("broken-frontmatter", r["skill"], False))
    if not findings:
        print("ok: nothing to clean")
        return
    for kind, detail, fixable in findings:
        mark = "fix" if fixable else "info"
        print(f"{mark:4} {kind:<20} {detail}")
    fixable = [f for f in findings if f[2]]
    if not apply:
        print(f"\n{len(fixable)} fixable — rerun with --apply to fix")
        return
    # apply fixes
    n = 0
    for kind, detail, fixable in findings:
        if not fixable:
            continue
        if kind in ("dangling-symlink", "dangling-share"):
            Path(detail).unlink()
            n += 1
        elif kind == "stale-pattern":
            data = load_settings(USER_SETTINGS)
            data["skills"] = [e for e in data["skills"] if e != detail]
            save_settings(USER_SETTINGS, data)
            n += 1
        elif kind == "stale-counter":
            state.get("counters", {}).pop(detail, None)
            save_state(state)
            n += 1
        elif kind == "empty-dir":
            _remove_empty(Path(detail))
            n += 1
    print(f"\nfixed {n} finding(s)")


