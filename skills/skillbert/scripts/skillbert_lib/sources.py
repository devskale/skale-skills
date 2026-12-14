"""skillbert sources & update router: per-skill update paths, upstream install."""
from __future__ import annotations

import re

from .core import USER_AGENTS_SKILLS, USER_SETTINGS, die, load_settings, load_state, save_state

# ── sources & update (update router per skill source) ─────────────────────

# Known upstreams for skills that live outside the skale-skills package.
# Structure > Model > Heuristic (CODING_RULES.md): the source is REGISTERED
# data, not guessed — skills installed via trial/npx leave a record.
KNOWN_UPSTREAMS = {
    "matt-pocock": "git:github.com/mattpocock/skills",
    "ui-jakubkrehel": "git:github.com/jakubkrehel/skills",
}


def skill_source_info(name: str) -> dict:
    """Classify how a skill/group can be updated.
    Tier 1 (structure): symlinks and the package dir are deterministic;
    registered upstreams come from state.json or KNOWN_UPSTREAMS."""
    from .core import scan_packages
    from .discovery import scan_skill_sources
    # package skill? (exists in any package clone with a skills[] filter)
    for pkg in scan_packages(load_settings(USER_SETTINGS)):
        if (pkg["skills_dir"] / name / "SKILL.md").is_file():
            return {"name": name, "source": "package", "update": "pi update --extensions",
                    "detail": pkg["source"]}
    # registered upstream (state.json 'upstreams' beats KNOWN_UPSTREAMS)
    state = load_state()
    ups = {**KNOWN_UPSTREAMS, **state.get("upstreams", {})}
    for key, url in ups.items():
        if name == key or name.startswith(key + "/"):
            return {"name": name, "source": "upstream", "update": f"npx skills update (or git clone {url})",
                    "detail": url}
    # local dir in a source → no upstream known
    for _l, base, _sp in scan_skill_sources():
        if (base / "skills" / name).is_dir():
            return {"name": name, "source": "local", "update": "none (hand-maintained)",
                    "detail": str(base / "skills" / name)}
    return {"name": name, "source": "unknown", "update": "none", "detail": ""}


def cmd_sources() -> None:
    """List every skill/group with its update path."""
    from .core import scan_packages
    from .discovery import discover_groups, scan_skill_sources
    seen: list[str] = []
    for _l, base, _sp in scan_skill_sources():
        for g in discover_groups(base):
            if g not in seen:
                seen.append(g)
        sd = base / "skills"
        if sd.is_dir():
            for child in sorted(sd.iterdir()):
                if child.is_dir() and child.name not in seen:
                    seen.append(child.name)
    for pkg in scan_packages(load_settings(USER_SETTINGS)):
        for child in sorted(pkg["skills_dir"].iterdir()):
            if child.is_dir() and child.name not in seen:
                seen.append(child.name)
    print(f"{'NAME':<28} {'SOURCE':<9} UPDATE")
    for name in seen:
        i = skill_source_info(name)
        print(f"{name:<28} {i['source']:<9} {i['update']}")


def cmd_update(name: str) -> None:
    """Update one skill/group via its update path (see skill_source_info)."""
    import subprocess
    info = skill_source_info(name)
    src = info["source"]
    if src == "package":
        print("updating package (all package skills): pi update --extensions")
        r = subprocess.run(["pi", "update", "--extensions"], capture_output=True, text=True, check=False)
        print(r.stdout or r.stderr)
        return
    if src == "upstream":
        url = info["detail"]
        print(f"updating {name} from {url} via npx skills")
        r = subprocess.run(["npx", "-y", "skills@latest", "update", name],
                            capture_output=True, text=True, check=False)
        out = (r.stdout or "") + (r.stderr or "")
        print(out.strip() or "(no output)")
        # npx skills exits 0 even when it finds nothing — detect the no-op case
        if r.returncode != 0 or "No installed skills found" in out or not out.strip():
            print("hint: npx skills update found nothing — the group was moved from its install layout;")
            print(f"      fresh install instead:  npx skills add {url}")
            print(f"      then re-group:           skillbert group enable {name}")
        return
    die(f"no update path for {name} ({src}: {info['update']})")


def cmd_source_register(name: str, url: str) -> None:
    """Register an upstream for a skill/group (persisted in state.json)."""
    state = load_state()
    state.setdefault("upstreams", {})[name] = url
    save_state(state)
    print(f"upstream registered: {name} → {url}")


# ── install (adoption step of the playgrounding regime) ────────────────────

def _agents_skill_names() -> set[str]:
    """Skill dirs under ~/.agents/skills — the install target of `npx skills add`."""
    if not USER_AGENTS_SKILLS.is_dir():
        return set()
    return {p.name for p in USER_AGENTS_SKILLS.iterdir()
            if p.is_dir() and (p / "SKILL.md").is_file()}


def normalize_source(source: str) -> str:
    """`owner/repo` form of a GitHub source (https and `git@` URLs accepted)."""
    s = source.strip().removesuffix(".git").rstrip("/")
    m = re.search(r"github\.com[:/](.+)$", s, re.IGNORECASE)
    return m.group(1).strip("/") if m else s


def cmd_install(source: str, skill: str | None = None, agents: str | None = None,
                list_only: bool = False) -> None:
    """Install a third-party skill from upstream and register the upstream.

    The adoption step of the playgrounding regime: trying happens in the ephemeral
    testbed, this is the explicit user decision after a verdict — run it only when
    the user asked for it by name. Runs the real `npx skills add` (its security
    audit stays on); new skills land in ~/.agents/skills/<name> as ordinary
    user:.agents skills that every skillbert command manages. The upstream goes
    into state.json so `skillbert update <name>` works.

    Args:
        source: Repository to install from — `owner/repo`, an https URL or a `git@` URL.
        skill: Optional `-s` restriction (skill name or glob) for `npx skills add`.
        agents: Optional `-a` agents to link the skill for (default: npx's detection).
        list_only: Only list the repository's skills (`-l`); install nothing.

    Returns:
        None. Exits 1 through `die` when npx is missing, fails, or installs
        nothing new (already-installed skills are reported, not an error).
    """
    import subprocess
    source = normalize_source(source)
    cmd = ["npx", "-y", "skills@latest", "add", source]
    if list_only:
        cmd.append("-l")
    else:
        cmd += ["-g", "-y"]
        if skill:
            cmd += ["-s", skill]
        if agents:
            cmd += ["-a", agents]
    before = _agents_skill_names()
    state = load_state()
    ups = state.setdefault("upstreams", {})
    known = {n for n, u in ups.items() if normalize_source(u) == source}
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, check=False)
    except FileNotFoundError:
        die("npx not found — install Node, or `skillbert trial install <path>` with a local clone")
    out = ((r.stdout or "") + (r.stderr or "")).strip()
    print(out or "(no output)")
    if r.returncode != 0:
        die(f"npx skills add {source} failed (exit {r.returncode})")
    if list_only:
        return
    new = sorted(_agents_skill_names() - before)
    for name in new:
        ups[name] = source
    save_state(state)
    if not new:
        present = sorted((known | ({skill} if skill else set())) & _agents_skill_names())
        if present:
            print(f"already installed: {', '.join(present)} (upstream {source}) — nothing to do")
            return
        die(f"npx skills add {source} installed nothing — see `skillbert install {source} --list`")
    print(f"installed: {', '.join(new)} → {USER_AGENTS_SKILLS}  (upstream registered: {source})")
    print("next: skillbert disable <name> for a slim default · skillbert share <name> [agent]"
          " · watchlist status → adopted")
    print("restart pi (or /reload) to apply")


