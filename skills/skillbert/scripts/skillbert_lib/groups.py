"""skillbert groups: physical groups, named groups, timed counters, trial sandbox."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from .core import (
    USER_SETTINGS,
    filter_entries,
    load_settings,
    load_state,
    save_settings,
    save_state,
)
from .discovery import discover_groups, scan_skill_dirs


def is_group(name: str) -> str | None:
    """Return canonical group name if name is a physical group in any source."""
    for _label, base in scan_skill_dirs():
        if name in discover_groups(base):
            return name
    return None


def named_groups() -> dict[str, list[str]]:
    return load_state().get("named_groups", {})


def resolve_members(name: str) -> list[str]:
    """Resolve a group name (named or physical) to FULL skill keys (group/name). @group nests."""
    ng = named_groups()
    if name in ng:
        out: list[str] = []
        for m in ng[name]:
            out.extend(resolve_members(m[1:]) if m.startswith("@") else [m])
        return out
    for _label, base in scan_skill_dirs():
        groups = discover_groups(base)
        if name in groups:
            # full keys: group/name (discover_groups returns bare member names)
            return [f"{name}/{m}" if "/" not in m else m for m in groups[name]]
    return []


def apply_group_pattern(grp: str, enable: bool) -> None:
    """Write the group tree-glob pattern into global settings."""
    data = load_settings(USER_SETTINGS)
    entries = filter_entries(data)
    tree = f"skills/{grp}/**"
    def strip(e: str) -> str:
        return e[1:] if e[:1] in "+-!" else e
    kept = [e for e in entries if strip(e) not in (tree, f"skills/{grp}")]
    kept.append(f"+{tree}" if enable else f"!{tree}")
    data["skills"] = kept
    save_settings(USER_SETTINGS, data)


def apply_member_patterns(members: list[str], enable: bool) -> None:
    """Write per-member patterns (named groups: members may span sources)."""
    data = load_settings(USER_SETTINGS)
    entries = filter_entries(data)
    def strip(e: str) -> str:
        return e[1:] if e[:1] in "+-!" else e
    for m in members:
        forms = (f"skills/{m}", f"skills/{m}/**")
        entries = [e for e in entries if strip(e) not in forms]
        entries.append(f"+skills/{m}" if enable else f"!skills/{m}/**")
    data["skills"] = entries
    save_settings(USER_SETTINGS, data)


def tick_counters() -> list[str]:
    """Per-day countdown for timed groups; auto-disable at 0. One calendar day = one use.
    Trial skills: expired trials are DELETED from the sandbox (no permanent clutter)."""
    state = load_state()
    counters: dict = state.setdefault("counters", {})
    today = date.today().isoformat()
    notices: list[str] = []
    changed = False
    for g in list(counters):
        c = counters[g]
        if c.get("last") != today:
            c["remaining"] = int(c.get("remaining", 0)) - 1
            c["last"] = today
            changed = True
        if c.get("remaining", 0) <= 0:
            if c.get("trial"):
                import shutil
                for p in c.get("paths", []):
                    try:
                        shutil.rmtree(p)
                        notices.append(f"trial {Path(p).name} expired — removed from sandbox")
                    except FileNotFoundError:
                        pass  # loud-ok: the expired sandbox is already gone — nothing to remove
                    except OSError as e:
                        notices.append(f"trial {Path(p).name} expired — could not remove {p}: {e}")
            elif c.get("members"):
                apply_member_patterns(c["members"], False)
                notices.append(f"timed group {g} expired — auto-disabled (was --uses)")
            else:
                apply_group_pattern(g, False)
                notices.append(f"timed group {g} expired — auto-disabled (was --uses)")
            del counters[g]
            changed = True
    if changed:
        save_state(state)
    return notices
