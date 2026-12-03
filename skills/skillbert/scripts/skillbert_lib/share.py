"""skillbert share: expose skills to Claude Code (~/.claude/skills symlinks).

Claude Code loads personal skills from ~/.claude/skills/<name>/SKILL.md and
officially supports symlinked folders. The symlink IS the share state —
filesystem as source of truth, no config drift. unshare only ever removes
symlinks, never real skill dirs.

Groups: Claude personal skills are FLAT (no nested group/ loading), so
sharing a group links every member individually. unshare removes exactly the
links that are still ours (same target), leaving foreign links untouched."""
from __future__ import annotations

import os
from pathlib import Path

from .core import CLAUDE_SKILLS, die
from .discovery import discover_groups, scan_skill_sources
from .status import collect_rows


def _share_targets(name: str) -> list[tuple[str, Path]]:
    """[(leaf-name, real dir)] for a skill (any list key) or physical group.
    A skill yields one entry; a group yields one per member. Dies if unknown."""
    for r in collect_rows():
        if r["skill"] == name:
            return [(name.split("/")[-1], Path(r["path"]).parent.resolve())]
    for _label, base, _sp in scan_skill_sources():
        if name in discover_groups(base):
            group_dir = (base / "skills" / name).resolve()
            # discover_skills expects a baseDir with a skills/ subdir; the group
            # dir IS that subdir — rglob its SKILL.md files directly.
            members = sorted(group_dir.rglob("SKILL.md"))
            return [
                (md.parent.relative_to(group_dir).parts[-1], md.parent.resolve())
                for md in members
            ]
    die(f"unknown skill or group: {name}")


def _link_one(leaf: str, target: Path) -> str:
    """Create one share link. Returns a status message; dies on conflicts."""
    link = CLAUDE_SKILLS / leaf
    if link.is_symlink():
        if link.resolve() == target:
            return f"already shared: {leaf}"
        die(f"{link} is a symlink to {link.resolve()} — unshare it first")
    if link.exists():
        die(f"{link} already exists (not a symlink) — refusing to touch it")
    CLAUDE_SKILLS.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target)
    return f"shared: {leaf} → {target}"


def _unlink_one(leaf: str, target: Path) -> bool:
    """Remove one share link if it still points at our target."""
    link = CLAUDE_SKILLS / leaf
    if link.is_symlink() and link.resolve() == target:
        link.unlink()
        return True
    return False


def cmd_share(name: str) -> None:
    for leaf, target in _share_targets(name):
        print(_link_one(leaf, target))


def cmd_unshare(name: str) -> None:
    removed = 0
    for leaf, target in _share_targets(name):
        if _unlink_one(leaf, target):
            print(f"unshared: {leaf}")
            removed += 1
    if not removed:
        print(f"nothing to unshare (no matching share links for {name})")


def cmd_shares() -> None:
    if not CLAUDE_SKILLS.is_dir():
        print("no shares (~/.claude/skills does not exist)")
        return
    n = 0
    for child in sorted(CLAUDE_SKILLS.iterdir()):
        if not child.is_symlink():
            continue
        mark = "" if child.exists() else " (DANGLING)"
        print(f"{child.name} → {os.readlink(child)}{mark}")
        n += 1
    if not n:
        print("no shared skills")
