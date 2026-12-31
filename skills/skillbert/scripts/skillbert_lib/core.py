"""skillbert core: paths, constants, output helpers, settings/state I/O."""
from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from pathlib import Path

HOME = Path.home()
USER_PI = HOME / ".pi" / "agent"
USER_SETTINGS = USER_PI / "settings.json"
USER_PI_SKILLS = USER_PI / "skills"
USER_AGENTS = HOME / ".agents"                # baseDir for ~/.agents/skills
USER_AGENTS_SKILLS = USER_AGENTS / "skills"   # the skills dir itself


def scan_packages(settings: dict) -> list[dict]:
    """All packages with a skills[] filter, from settings.json packages[].
    Generic: works for any package source, not just skale-skills.
    Returns [{source, skills_dir, patterns}] — the skills_dir is derived
    from the source (pi installs git: packages under ~/.pi/agent/git/…)."""
    out: list[dict] = []
    for x in settings.get("packages", []):
        if not isinstance(x, dict) or "skills" not in x:
            continue
        src = x.get("source", "")
        skills_dir = package_skills_dir(src)
        if skills_dir is not None:
            out.append({"source": src, "skills_dir": skills_dir, "patterns": x["skills"]})
    return out


def package_skills_dir(source: str) -> Path | None:
    """Derive the local skills dir for a package source (mirrors pi install layout).
    git:github.com/user/repo → ~/.pi/agent/git/github.com/user/repo/skills"""
    if not source:
        return None
    spec = source.removeprefix("git:")
    if spec.startswith(("http", "ssh:")):
        spec = spec.split("://", 1)[-1].split(":", 1)[-1].lstrip("/")
    spec = spec.removesuffix(".git")
    if "/" not in spec:
        return None  # npm:… and bare names carry no skills dir we know of
    cand = USER_PI / "git" / Path(spec)
    return cand / "skills" if (cand / "skills").is_dir() else None
STATE_DIR = HOME / ".skillbert"                     # skillbert's own home (not pi's)
STATE_FILE = STATE_DIR / "state.json"             # named groups, timed counters, usage, trials, recommendations
PARKING_DIR = STATE_DIR / "parking"                # parked skills: physically away from pi's sight
TRIAL_DIR = HOME / ".agents" / "skills" / ".trial"  # sandbox: expired trials are DELETED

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


def set_pattern(path: Path, name: str, pattern: str) -> None:
    """Replace all patterns touching <name> with exactly <pattern>.
    The ONE place where pattern exchange happens (was 5x duplicated)."""
    data = load_settings(path)
    entries = filter_entries(data)
    def strip(e: str) -> str:
        return e[1:] if e[:1] in "+-!" else e
    forms = {f"skills/{name}", f"skills/{name}/**"}
    entries = [e for e in entries if strip(e) not in forms]
    entries.append(pattern)
    data["skills"] = entries
    save_settings(path, data)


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
