"""skillbert groups: physical groups, named groups, timed counters, trial sandbox."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from .core import LEGACY_TRIAL_DIR, TRIAL_DIR, load_state, save_state
from .discovery import discover_groups, scan_skill_dirs
from .status import collect_rows
from .switch import forget, switch, switch_group


def is_group(name: str) -> str | None:
    """Return canonical group name if name is a physical group in any source."""
    for _label, base in scan_skill_dirs():
        if name in discover_groups(base):
            return name
    return None


def named_groups() -> dict[str, list[str]]:
    return load_state().get("named_groups", {})


def resolve_members(name: str, _above: frozenset[str] = frozenset()) -> list[str]:
    """Resolve a group name (named or physical) to FULL skill keys (group/name). @group nests."""
    ng = named_groups()
    if name in _above:
        return []  # groups that contain each other (state written before 0.6.0)
    if name in ng:
        out: list[str] = []
        for m in ng[name]:
            out.extend(resolve_members(m[1:], _above | {name}) if m.startswith("@") else [m])
        return list(dict.fromkeys(out))
    for _label, base in scan_skill_dirs():
        groups = discover_groups(base)
        if name in groups:
            return groups[name]
    return []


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
                forget(g)
                for p in c.get("paths", []):
                    if Path(p).parent not in (TRIAL_DIR, LEGACY_TRIAL_DIR):
                        notices.append(f"trial {g}: {p} is not in the sandbox — left alone")
                        continue
                    try:
                        shutil.rmtree(p)
                        notices.append(f"trial {Path(p).name} expired — removed from sandbox")
                    except FileNotFoundError:
                        pass  # loud-ok: the expired sandbox is already gone — nothing to remove
                    except OSError as e:
                        notices.append(f"trial {Path(p).name} expired — could not remove {p}: {e}")
            elif c.get("members"):
                known = {r["skill"] for r in collect_rows() if r["scope"] != "project"}
                switch([m for m in c["members"] if m in known], False)
                notices.append(f"timed group {g} expired — auto-disabled (was --uses)")
            else:
                if any(r["scope"] == "global" and r["skill"].startswith(g + "/") for r in collect_rows()):
                    switch_group(g, False, project=False)
                notices.append(f"timed group {g} expired — auto-disabled (was --uses)")
            del counters[g]
            changed = True
    if changed:
        save_state(state)
    return notices
