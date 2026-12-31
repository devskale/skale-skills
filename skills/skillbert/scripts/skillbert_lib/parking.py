"""skillbert parking: park/unpark — skills physically away from pi's sight."""
from __future__ import annotations

from pathlib import Path

from .core import PARKING_DIR, USER_AGENTS_SKILLS, die
from .discovery import discover_groups, discover_skills, scan_skill_sources
from .status import collect_rows
from .switch import forget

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
        forget(name)
        dest.parent.mkdir(parents=True, exist_ok=True)
        real = src.resolve()
        # A link into another skills dir: park the REAL dir, else pi still sees it there. A link
        # to anywhere else (a checkout under development) is parked as a link — the folder stays.
        inside = any(real.is_relative_to((base / "skills").resolve()) for _l, base, _sp in scan_skill_sources())
        if src.is_symlink() and not inside:
            dest.symlink_to(real)
            src.unlink()
            print(f"parked {name}: the link — {real} stays where it is")
        else:
            shutil.move(str(real), str(dest))
            if src.is_symlink():
                src.unlink()
            print(f"parked {name}: {real} → {dest}")
        print("restart pi (or /reload) to apply")
        return
    if sub == "unpark" and len(rest) >= 2:
        import shutil
        name = rest[1]
        src = PARKING_DIR / name
        if ".." in Path(name).parts or not name.strip("/.") or not src.is_dir():
            die(f"not parked: {name}")
        dest = USER_AGENTS_SKILLS / name
        if dest.exists() or dest.is_symlink():
            die(f"target already exists: {dest}")
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
        on = any(r["enabled"] for r in collect_rows() if r["skill"] == name or r["skill"].startswith(name + "/"))
        print(f"unparked {name} → {dest} ({'on — skillbert disable to switch it off' if on else 'off — enable when needed'})")
        return
    die("usage: park <name> | unpark <name> | parking")


def _find_skill_dir(name: str) -> Path | None:
    """The folder of a skill (group/name or name) or physical group, in pi's order."""
    for _l, base, _sp in scan_skill_sources():
        if name in discover_skills(base) or name in discover_groups(base):
            return base / "skills" / name
    return None
