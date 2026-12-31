"""skillbert core: paths, constants, output helpers, settings/state I/O."""
from __future__ import annotations

import json
import os
import shutil
import sys
import time
from dataclasses import dataclass
from pathlib import Path

HOME = Path.home()
USER_PI = HOME / ".pi" / "agent"
USER_SETTINGS = USER_PI / "settings.json"
USER_PI_SKILLS = USER_PI / "skills"
USER_AGENTS = HOME / ".agents"                # baseDir for ~/.agents/skills
USER_AGENTS_SKILLS = USER_AGENTS / "skills"   # the skills dir itself


STATE_DIR = HOME / ".skillbert"                     # skillbert's own home (not pi's)
STATE_FILE = STATE_DIR / "state.json"             # named groups, timed counters, usage, trials, recommendations
PARKING_DIR = STATE_DIR / "parking"                # parked skills: physically away from pi's sight
# Sandbox: expired trials are DELETED. Up to 0.5.7 this was `.trial` — pi skips dot folders, so
# those trials never loaded. The old dir is still honored for keep and expiry.
TRIAL_DIR = USER_AGENTS_SKILLS / "trial"
LEGACY_TRIAL_DIR = USER_AGENTS_SKILLS / ".trial"

@dataclass(frozen=True)
class AgentSkills:
    """One agent's personal skills dir and the user-scope pi sources it scans by itself.

    `reads` holds source labels as discovery.py and status.py emit them (`user:.agents`): a skill
    pi loads from such a source is already visible to the agent and is never shared to it.
    """

    dir: Path
    reads: frozenset[str] = frozenset()


# Agent registry (vercel-labs/skills naming): canonical name → where the agent reads personal
# skills, and what else it scans. pi is NOT in here — pi is the DEFAULT agent (owner of
# settings/groups/trial); every other agent only ever receives symlink shares.
# Where each agent reads, verified against its own documentation or code (sources.md):
#   claude-code  ~/.claude/skills; project .claude/skills, --add-dir, plugins — not ~/.agents/skills
#   pi-roam      ~/.config/pi/skills; also ~/.agents/skills (never ~/.pi/agent/skills or packages)
#   agy          (Antigravity CLI) ~/.gemini/config/skills; <workspace>/.agents/skills
#   z-code       (ZCode app) ~/.zcode/skills; then ~/.agents/skills — a name in the first wins
#   codex, cursor, copilot: dirs per the vercel-labs naming, not verified
#   gemini-cli left in 0.5.6 (not in use; agy is the Gemini-family harness) — a test keeps it out
AGENT_SKILLS: dict[str, AgentSkills] = {
    "claude-code": AgentSkills(HOME / ".claude" / "skills"),
    "codex": AgentSkills(HOME / ".codex" / "skills"),
    "cursor": AgentSkills(HOME / ".cursor" / "skills"),
    "copilot": AgentSkills(HOME / ".copilot" / "skills"),
    "pi-roam": AgentSkills(HOME / ".config" / "pi" / "skills", reads=frozenset({"user:.agents"})),
    "agy": AgentSkills(HOME / ".gemini" / "config" / "skills"),
    "z-code": AgentSkills(HOME / ".zcode" / "skills", reads=frozenset({"user:.agents"})),
}
DEFAULT_SHARE_AGENT = "claude-code"  # the only actively used second agent here


def die(msg: str) -> None:
    print(f"skillbert: error: {msg}", file=sys.stderr)
    sys.exit(1)


def info(msg: str) -> None:
    print(f"skillbert: {msg}", file=sys.stderr)


def positive_int(value: str, flag: str) -> int:
    """`value` as a whole number of at least 1, or a clear error naming the flag."""
    if not value.isdecimal() or int(value) < 1:
        die(f"{flag} needs a whole number of at least 1, got: {value}")
    return int(value)


def write_json(path: Path, data: dict) -> None:
    """Replace a JSON file in one step: a crash leaves the old file, never half of the new one.
    A symlinked file (dotfiles repo) keeps its link."""
    target = Path(os.path.realpath(path))
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(f"{target.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    if target.exists():
        shutil.copymode(target, tmp)
    os.replace(tmp, target)


def load_settings(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as e:
        die(f"invalid JSON in {path}: {e}")
    if not isinstance(data, dict):
        die(f"{path} is not a JSON object")
    return data


def save_settings(path: Path, data: dict) -> None:
    write_json(path, data)


def filter_entries(settings: dict) -> list[str]:
    v = settings.get("skills", [])
    return [e for e in v if isinstance(e, str)] if isinstance(v, list) else []


def load_state() -> dict:
    """skillbert's own state. A damaged file is set aside, never overwritten."""
    if not STATE_FILE.exists():
        return {"counters": {}}
    try:
        state = json.loads(STATE_FILE.read_text(encoding="utf-8"))
        if isinstance(state, dict):
            return state
        problem = "not a JSON object"
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        problem = str(e)
    aside = STATE_FILE.with_name(f"state.json.damaged-{time.strftime('%Y%m%d-%H%M%S')}")
    os.replace(STATE_FILE, aside)
    info(f"warning: {STATE_FILE} is damaged ({problem}) — kept as {aside.name}, starting empty. "
         "Named groups, timers and upstreams are in there")
    return {"counters": {}}


def save_state(state: dict) -> None:
    write_json(STATE_FILE, state)
