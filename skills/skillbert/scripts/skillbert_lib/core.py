"""skillbert core: paths, constants, output helpers, settings/state I/O."""
from __future__ import annotations

import json
import sys
from pathlib import Path

HOME = Path.home()
USER_PI = HOME / ".pi" / "agent"
USER_SETTINGS = USER_PI / "settings.json"
USER_PI_SKILLS = USER_PI / "skills"
USER_AGENTS = HOME / ".agents"                # baseDir for ~/.agents/skills
USER_AGENTS_SKILLS = USER_AGENTS / "skills"   # the skills dir itself

# skills that must never be disabled (skillbert manages itself)
MUST_HAVES = {"skillbert", "web-search", "fetch-url"}

PKG_SOURCE = "git:github.com/devskale/skale-skills"
PKG_SKILLS_DIR = HOME / ".pi" / "agent" / "git" / "github.com" / "devskale" / "skale-skills" / "skills"
STATE_DIR = HOME / ".skillbert"                     # skillbert's own home (not pi's)
STATE_FILE = STATE_DIR / "state.json"             # named groups, timed counters, usage, trials, recommendations
PARKING_DIR = STATE_DIR / "parking"                # parked skills: physically away from pi's sight
TRIAL_DIR = HOME / ".agents" / "skills" / ".trial"  # sandbox: expired trials are DELETED


def die(msg: str) -> None:
    print(f"skillbert: error: {msg}", file=sys.stderr)
    sys.exit(1)


def info(msg: str) -> None:
    print(f"skillbert: {msg}", file=sys.stderr)


def load_settings(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        die(f"invalid JSON in {path}: {e}")


def save_settings(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def filter_entries(settings: dict) -> list[str]:
    v = settings.get("skills", [])
    return v if isinstance(v, list) else []


def load_state() -> dict:
    if not STATE_FILE.exists():
        return {"counters": {}}
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"counters": {}}


def save_state(state: dict) -> None:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
