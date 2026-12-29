"""skillbert share: expose skills to other agents via symlink shares.

pi is the DEFAULT agent and owner of all skills (settings, groups, trial).
Other agents (claude-code, codex, gemini-cli, cursor, copilot — vercel-labs
naming — plus pi-roam and agy) only ever receive symlink shares into their personal
skills dir. `sync` keeps a whole agent dir in line with what pi loads (sync.py).
The symlink IS the share state — filesystem as source of truth, no config
drift. unshare only ever removes symlinks that still point at our target,
never real skill dirs, never foreign links.

Groups: most agents load personal skills FLAT (no nested group/ loading),
so sharing a group links every member individually."""
from __future__ import annotations

import os
from pathlib import Path

from .core import AGENT_SKILLS, die
from .discovery import discover_groups, scan_skill_sources
from .status import collect_rows


def agent_dir(agent: str) -> Path:
    """Skills dir for an agent name; dies for unknown agents."""
    a = AGENT_SKILLS.get(agent)
    if a is None:
        known = ", ".join(sorted(AGENT_SKILLS))
        die(f"unknown agent: {agent} (known: {known})")
    return a.dir


def _share_targets(name: str) -> list[tuple[str, Path]]:
    """[(leaf-name, real dir)] for a skill (any list key) or physical group.
    A skill yields one entry; a group yields one per member. Dies if unknown."""
    for r in collect_rows():
        if r["skill"] == name:
            return [(name.split("/")[-1], Path(r["path"]).parent.resolve())]
    for _label, base, _sp in scan_skill_sources():
        if name in discover_groups(base):
            group_dir = (base / "skills" / name).resolve()
            # the group dir holds the members directly — rglob its SKILL.md files
            members = sorted(group_dir.rglob("SKILL.md"))
            return [
                (md.parent.relative_to(group_dir).parts[-1], md.parent.resolve())
                for md in members
            ]
    die(f"unknown skill or group: {name}")


def _link_one(skills_dir: Path, leaf: str, target: Path) -> str:
    """Create one share link. Returns a status message; dies on conflicts."""
    link = skills_dir / leaf
    if link.is_symlink():
        if link.resolve() == target:
            return f"already shared: {leaf}"
        die(f"{link} is a symlink to {link.resolve()} — unshare it first")
    if link.exists():
        die(f"{link} already exists (not a symlink) — refusing to touch it")
    skills_dir.mkdir(parents=True, exist_ok=True)
    link.symlink_to(target)
    return f"shared: {leaf} → {target}"


def _unlink_one(skills_dir: Path, leaf: str, target: Path) -> bool:
    """Remove one share link if it still points at our target."""
    link = skills_dir / leaf
    if link.is_symlink() and link.resolve() == target:
        link.unlink()
        return True
    return False


def cmd_share(name: str, agent: str) -> None:
    skills_dir = agent_dir(agent)
    for leaf, target in _share_targets(name):
        print(_link_one(skills_dir, leaf, target))


def cmd_unshare(name: str, agent: str) -> None:
    skills_dir = agent_dir(agent)
    removed = 0
    for leaf, target in _share_targets(name):
        if _unlink_one(skills_dir, leaf, target):
            print(f"unshared: {leaf}")
            removed += 1
    if not removed:
        print(f"nothing to unshare (no matching share links for {name})")


def cmd_shares(agent: str | None) -> None:
    agents = [agent] if agent else sorted(AGENT_SKILLS)
    found = False
    for a in agents:
        d = AGENT_SKILLS[a].dir
        if not d.is_dir():
            continue
        links = [c for c in sorted(d.iterdir()) if c.is_symlink()]
        if agent is None and not links:
            continue
        print(f"[{a}]")
        for child in links:
            mark = "" if child.exists() else " (DANGLING)"
            print(f"  {child.name} → {os.readlink(child)}{mark}")
        found = True
    if not found:
        print("no shared skills")
