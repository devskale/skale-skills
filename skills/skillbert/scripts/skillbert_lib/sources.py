"""skillbert sources & update router: per-skill update paths."""
from __future__ import annotations

from .core import USER_SETTINGS, die, load_settings, load_state, save_state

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


