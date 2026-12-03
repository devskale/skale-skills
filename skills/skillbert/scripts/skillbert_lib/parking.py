"""skillbert parking: park/unpark — skills physically away from pi's sight."""
from __future__ import annotations

from pathlib import Path

from .core import (
    PARKING_DIR,
    USER_SETTINGS,
    die,
    filter_entries,
    load_settings,
    save_settings,
)

# ── parking (physically away from pi's sight) ──────────────────────────────

def cmd_park(rest: list[str]) -> None:
    """park <name> [--group] | unpark <name> | parking
    Parked skills move to ~/.skillbert/parking/ — completely invisible to pi
    (not scanned, not filtered, zero noise). unpark brings them back."""
    sub = rest[0] if rest else "parking"
    if sub == "parking":
        if not PARKING_DIR.is_dir() or not any(PARKING_DIR.iterdir()):
            print("parking is empty")
            return
        print("parked skills (~/.skillbert/parking/):")
        for child in sorted(PARKING_DIR.iterdir()):
            print(f"  {child.name}")
        return
    if sub == "park" and len(rest) >= 2:
        import shutil
        name = rest[1]
        # find the skill (or group) dir in any source
        src = _find_skill_dir(name)
        if src is None:
            die(f"unknown skill or group: {name}")
        PARKING_DIR.mkdir(parents=True, exist_ok=True)
        dest = PARKING_DIR / name
        if dest.exists():
            die(f"already parked: {name}")
        # remove any filter patterns touching it, then move
        remove_patterns(name)
        # resolve symlinks: park the REAL dir, not the link (a moved symlink
        # points back and the skill stays visible)
        real = src.resolve()
        shutil.move(str(real), str(dest))
        # if the source was a symlink, remove the now-dangling link too
        if real != src:
            src.unlink(missing_ok=True)
        print(f"parked {name}: {real} → {dest}")
        print("restart pi (or /reload) to apply")
        return
    if sub == "unpark" and len(rest) >= 2:
        import shutil
        name = rest[1]
        src = PARKING_DIR / name
        if not src.is_dir():
            die(f"not parked: {name}")
        from .core import HOME
        dest = HOME / ".agents" / "skills" / name
        if dest.exists():
            die(f"target already exists: {dest}")
        shutil.move(str(src), str(dest))
        print(f"unparked {name} → {dest} (off — enable when needed)")
        return
    die("usage: park <name> | unpark <name> | parking")


def _find_skill_dir(name: str) -> Path | None:
    """Find the dir of a skill (group/name or name) in any source."""
    from .discovery import scan_skill_sources
    for _l, base, _sp in scan_skill_sources():
        cand = base / "skills" / name
        if cand.is_dir():
            return cand
    return None


def remove_patterns(name: str) -> None:
    """Remove ALL patterns touching a skill/group (park path)."""
    data = load_settings(USER_SETTINGS)
    entries = filter_entries(data)
    def strip(e: str) -> str:
        return e[1:] if e[:1] in "+-!" else e
    forms = {f"skills/{name}", f"skills/{name}/**"}
    data["skills"] = [e for e in entries if strip(e) not in forms]
    save_settings(USER_SETTINGS, data)


