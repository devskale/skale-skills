"""skillbert commands: list, enable/disable, why, groups, group, trial, rank."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .core import (
    MUST_HAVES,
    TRIAL_DIR,
    USER_SETTINGS,
    die,
    filter_entries,
    load_settings,
    load_state,
    save_settings,
    save_state,
)
from .discovery import discover_skills, scan_skill_dirs
from .groups import (
    apply_group_pattern,
    apply_member_patterns,
    is_group,
    named_groups,
    resolve_members,
)
from .status import collect_rows


def target_settings(project: bool) -> tuple[Path, str]:
    from .discovery import project_pi_dir
    if project:
        pp = project_pi_dir()
        if pp is None:
            die("no project .pi/ directory found (not inside a repo with .pi/)")
        return pp / "settings.json", "project"
    return USER_SETTINGS, "global"


def skill_exists_somewhere(name: str) -> bool:
    for _label, base in scan_skill_dirs():
        if name in discover_skills(base):
            return True
    return False


# ── list ────────────────────────────────────────────────────────────────────

def cmd_list(as_json: bool = False) -> None:
    rows = collect_rows()
    if as_json:
        print(json.dumps(rows, indent=2))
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

def cmd_enable(name: str, project: bool = False) -> None:
    if not skill_exists_somewhere(name):
        die(f"unknown skill: {name} (skillbert only writes patterns for skills that exist)")
    path, scope = target_settings(project)
    data = load_settings(path)
    entries = filter_entries(data)
    def strip(e: str) -> str:
        return e[1:] if e[:1] in "+-!" else e
    entries = [e for e in entries if strip(e) != f"skills/{name}" and strip(e) != f"skills/{name}/**"]
    entries.append(f"+skills/{name}")
    data["skills"] = entries
    save_settings(path, data)
    print(f"enabled {name} ({scope}: {path})")
    print("restart pi (or /reload) to apply")


def cmd_disable(name: str, project: bool = False) -> None:
    if name in MUST_HAVES and not project:
        die(f"{name} is a must-have — protected from disabling")
    if not skill_exists_somewhere(name):
        die(f"unknown skill: {name}")
    path, scope = target_settings(project)
    data = load_settings(path)
    entries = filter_entries(data)
    def strip(e: str) -> str:
        return e[1:] if e[:1] in "+-!" else e
    entries = [e for e in entries if strip(e) != f"skills/{name}" and strip(e) != f"skills/{name}/**"]
    entries.append(f"!skills/{name}/**")
    data["skills"] = entries
    save_settings(path, data)
    print(f"disabled {name} ({scope}: {path})")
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
        for g, members in ng.items():
            enabled = sum(1 for m in members if by_skill.get(m, {}).get("enabled"))
            print(f"  {g:<28} {len(members)} members, {enabled} enabled")


def cmd_group(name: str, enable: bool, project: bool = False, uses: int | None = None) -> None:
    grp = is_group(name)
    if grp is None:
        die(f"unknown group: {name} (a group is a subdir of skills/ without its own SKILL.md)")
    if uses is not None:
        if not enable:
            die("--uses only makes sense with enable")
        if project:
            die("--uses only supports global scope")
        apply_group_pattern(grp, True)
        state = load_state()
        state.setdefault("counters", {})[grp] = {"remaining": uses, "last": date.today().isoformat()}
        save_state(state)
        print(f"enabled group {grp} (global, timed): +skills/{grp}/** — auto-off after {uses} more day(s)")
        print("restart pi (or /reload) to apply")
        return
    apply_group_pattern(grp, enable)
    verb = "enabled" if enable else "disabled"
    print(f"{verb} group {grp}: {'+' if enable else '!'}skills/{grp}/**")
    print("restart pi (or /reload) to apply")


def cmd_named_group(name: str, members: list[str]) -> None:
    for m in members:
        if m.startswith("@"):
            if not resolve_members(m[1:]):
                die(f"unknown group reference: {m}")
        elif not skill_exists_somewhere(m):
            die(f"unknown skill: {m}")
    state = load_state()
    state.setdefault("named_groups", {})[name] = members
    save_state(state)
    print(f"named group {name}: {len(members)} member(s) saved")


def cmd_named_remove(name: str) -> None:
    state = load_state()
    ng = state.get("named_groups", {})
    if name not in ng:
        die(f"unknown named group: {name}")
    del ng[name]
    save_state(state)
    print(f"named group {name} removed")


def cmd_named_enable(name: str, enable: bool, uses: int | None = None) -> None:
    members = resolve_members(name)
    if not members:
        die(f"unknown group: {name}")
    apply_member_patterns(members, enable)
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
    data = load_settings(USER_SETTINGS)
    entries = filter_entries(data)
    entries.append(f"+skills/.trial/{src.name}")
    data["skills"] = entries
    save_settings(USER_SETTINGS, data)
    state = load_state()
    state.setdefault("counters", {})[f".trial/{src.name}"] = {
        "remaining": days, "last": date.today().isoformat(), "trial": True,
        "paths": [str(dest)],
    }
    save_state(state)
    print(f"trial installed: {src.name} → {dest} (auto-removed after {days} day(s))")
    print("restart pi (or /reload) to apply")


def cmd_trial_keep(name: str) -> None:
    import shutil
    src = TRIAL_DIR / name
    if not (src / "SKILL.md").is_file():
        die(f"no such trial skill: {name}")
    dest = Path.home() / ".agents" / "skills" / name
    if dest.exists():
        die(f"target already exists: {dest}")
    shutil.move(str(src), str(dest))
    data = load_settings(USER_SETTINGS)
    entries = filter_entries(data)
    def strip(e: str) -> str:
        return e[1:] if e[:1] in "+-!" else e
    entries = [e for e in entries if strip(e) != f"skills/.trial/{name}"]
    entries.append(f"+skills/{name}")
    data["skills"] = entries
    save_settings(USER_SETTINGS, data)
    state = load_state()
    state.get("counters", {}).pop(f".trial/{name}", None)
    save_state(state)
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
