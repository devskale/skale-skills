"""skillbert commands: list, enable/disable, why, groups, group, trial, rank."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .core import (
    LEGACY_TRIAL_DIR,
    TRIAL_DIR,
    USER_AGENTS_SKILLS,
    die,
    load_state,
    save_state,
)
from .discovery import scan_skill_dirs
from .groups import is_group, named_groups, resolve_members
from .status import collect_rows
from .switch import forget, switch, switch_group


def skill_exists_somewhere(name: str) -> bool:
    return any(r["skill"] == name for r in collect_rows())


# ── list ────────────────────────────────────────────────────────────────────

def cmd_list(as_json: bool = False) -> None:
    rows = collect_rows()
    if as_json:
        print(json.dumps([{**{k: v for k, v in r.items() if k not in ("base", "settings")}, "path": str(r["path"])} for r in rows], indent=2))
        return
    enabled = [r for r in rows if r["enabled"] and r["scope"] != "package"]
    disabled = [r for r in rows if r["enabled"] is False and r["scope"] != "package"]
    pkg_rows = [r for r in rows if r["scope"] == "package"]
    w_skill = max(len(r["skill"]) for r in rows) if rows else 10
    w_src = max(len(r["source"]) for r in rows) if rows else 10
    def state(r: dict) -> str:
        if not r["enabled"]:
            return "off"
        return "MANUAL" if r.get("hidden") else "ON"
    print(f"| {"SKILL":<{w_skill}} | {"STATUS":<8} | {"SOURCE":<{w_src}} | WHY")
    print(f"|{"-" * (w_skill + 2)}|{"-" * 10}|{"-" * (w_src + 2)}|{"-" * 30}")
    for r in enabled:
        print(f"| {r['skill']:<{w_skill}} | {state(r):<8} | {r['source']:<{w_src}} | {r['why']}")
    for r in pkg_rows:
        print(f"| {r['skill']:<{w_skill}} | {state(r):<8} | {r['source']:<{w_src}} | {r['why']}")
    for r in disabled:
        print(f"| {r['skill']:<{w_skill}} | {state(r):<8} | {r['source']:<{w_src}} | {r['why']}")
    n_on = sum(1 for r in rows if r["enabled"] and not r.get("hidden"))
    n_manual = sum(1 for r in rows if r["enabled"] and r.get("hidden"))
    print(f"\n{n_on} on · {n_manual} manual-only (hidden) · {len(disabled)} off · {len(pkg_rows)} package ({sum(1 for r in pkg_rows if r['enabled'])} of them on)")


# ── enable / disable / why ──────────────────────────────────────────────────

def cmd_enable(name: str, scope: str | None = None) -> None:
    print(f"enabled {name} ({switch([name], True, scope)})")
    print("restart pi (or /reload) to apply")


def cmd_disable(name: str, scope: str | None = None) -> None:
    print(f"disabled {name} ({switch([name], False, scope)})")
    print("restart pi (or /reload) to apply")


def cmd_why(name: str) -> None:
    rows = collect_rows()
    hits = [r for r in rows if r["skill"] == name or r["skill"].endswith(f"/{name}")]
    if not hits:
        die(f"unknown skill: {name}")
    for r in hits:
        st = "off" if not r["enabled"] else ("MANUAL (hidden)" if r["hidden"] else "ON")
        print(f"{r['skill']} — {r['source']} [{st}]")
        print(f"  why: {r['why']}")


# ── groups ──────────────────────────────────────────────────────────────────

def cmd_groups() -> None:
    rows = collect_rows()
    by_skill = {r["skill"]: r for r in rows}
    ng = named_groups()
    print("physical groups (dir = membership):")
    for label, base in scan_skill_dirs():
        from .discovery import discover_groups
        for g, members in discover_groups(base).items():
            enabled = sum(1 for m in members if by_skill.get(m, {}).get("enabled"))
            print(f"  {g:<28} {len(members)} skills, {enabled} enabled  [{label}]")
    if ng:
        print("named groups (config = membership):")
        for g in ng:
            members = resolve_members(g)
            enabled = sum(1 for m in members if by_skill.get(m, {}).get("enabled"))
            print(f"  {g:<28} {len(members)} members, {enabled} enabled")


def cmd_group(name: str, enable: bool, project: bool = False, uses: int | None = None) -> None:
    grp = is_group(name)
    if grp is None:
        die(f"unknown group: {name} (a group is a subdir of skills/ without its own SKILL.md)")
    if uses is not None and not enable:
        die("--uses only makes sense with enable")
    if uses is not None and project:
        die("--uses only supports global scope")
    patterns = switch_group(grp, enable, project)
    timed = ""
    state = load_state()
    if uses is not None:
        state.setdefault("counters", {})[grp] = {"remaining": uses, "last": date.today().isoformat()}
        save_state(state)
        timed = f" — auto-off after {uses} more day(s)"
    elif not project and state.get("counters", {}).pop(grp, None):
        save_state(state)  # an explicit switch replaces a running timer
    print(f"{'enabled' if enable else 'disabled'} group {grp}: {patterns}{timed}")
    print("restart pi (or /reload) to apply")


def _reaches(name: str, members: list[str], groups: dict[str, list[str]]) -> bool:
    """Whether the @references in `members` lead back to `name`."""
    todo, seen = [m[1:] for m in members if m.startswith("@")], set()
    while todo:
        g = todo.pop()
        if g == name:
            return True
        if g not in seen:
            seen.add(g)
            todo += [m[1:] for m in groups.get(g, []) if m.startswith("@")]
    return False


def cmd_named_group(name: str, members: list[str]) -> None:
    for m in members:
        if m.startswith("@"):
            if m[1:] == name or not resolve_members(m[1:]):
                die(f"unknown group reference: {m}")
        elif not skill_exists_somewhere(m):
            die(f"unknown skill: {m}")
    state = load_state()
    if _reaches(name, members, state.get("named_groups", {})):
        die(f"{name} would contain itself")
    state.setdefault("named_groups", {})[name] = members
    save_state(state)
    print(f"named group {name}: {len(members)} member(s) saved")


def cmd_named_remove(name: str) -> None:
    state = load_state()
    ng = state.get("named_groups", {})
    if name not in ng:
        die(f"unknown named group: {name}")
    del ng[name]
    state.get("counters", {}).pop(name, None)
    save_state(state)
    print(f"named group {name} removed")


def cmd_named_enable(name: str, enable: bool, uses: int | None = None) -> None:
    members = resolve_members(name)
    if not members:
        die(f"unknown group: {name}")
    if uses is not None and not enable:
        die("--uses only makes sense with enable")
    switch(members, enable)
    verb = "enabled" if enable else "disabled"
    suffix = f" — auto-off after {uses} more day(s)" if uses else ""
    print(f"{verb} named group {name} ({len(members)} members){suffix}")
    if uses:
        state = load_state()
        state.setdefault("counters", {})[name] = {
            "remaining": uses, "last": date.today().isoformat(), "members": members,
        }
        save_state(state)
    print("restart pi (or /reload) to apply")


# ── trial sandbox ───────────────────────────────────────────────────────────

def cmd_trial(source: str, days: int = 1) -> None:
    import shutil
    src = Path(source).expanduser().resolve()
    if not (src / "SKILL.md").is_file():
        die(f"not a skill directory (no SKILL.md): {src}")
    TRIAL_DIR.mkdir(parents=True, exist_ok=True)
    dest = TRIAL_DIR / src.name
    if dest.exists():
        die(f"trial skill already exists: {dest}")
    shutil.copytree(src, dest)
    key = f"{TRIAL_DIR.name}/{src.name}"
    state = load_state()
    state.setdefault("counters", {})[key] = {
        "remaining": days, "last": date.today().isoformat(), "trial": True,
        "paths": [str(dest)],
    }
    save_state(state)
    switch([key], True)
    print(f"trial installed: {src.name} → {dest} (auto-removed after {days} day(s))")
    print("restart pi (or /reload) to apply")


def cmd_trial_keep(name: str) -> None:
    import shutil
    src = next((d / name for d in (TRIAL_DIR, LEGACY_TRIAL_DIR) if (d / name / "SKILL.md").is_file()), None)
    if src is None:
        die(f"no such trial skill: {name}")
    key = f"{src.parent.name}/{name}"
    dest = USER_AGENTS_SKILLS / name
    if dest.exists():
        die(f"target already exists: {dest}")
    shutil.move(str(src), str(dest))
    state = load_state()
    state.get("counters", {}).pop(key, None)
    save_state(state)
    forget(key)
    switch([name], True)
    print(f"trial kept: {name} → {dest} (permanent, enabled)")
    print("restart pi (or /reload) to apply")


# ── rank (usage) ────────────────────────────────────────────────────────────

def cmd_rank() -> None:
    usage = load_state().get("usage", {})
    if not usage:
        print("no usage recorded yet — usage counts skillbert interactions (enable/why/audit)")
        return
    print(f"{'SKILL':<34} {'USES':>5}")
    for name, n in sorted(usage.items(), key=lambda x: -x[1]):
        print(f"{name:<34} {n:>5}")


def track_usage(name: str) -> None:
    state = load_state()
    u = state.setdefault("usage", {})
    u[name] = int(u.get(name, 0)) + 1
    save_state(state)
