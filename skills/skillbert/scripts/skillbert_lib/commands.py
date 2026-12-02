"""skillbert commands: list, enable/disable, why, groups, group, trial, rank."""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from .core import (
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
    from .core import scan_packages
    return any((pkg["skills_dir"] / name / "SKILL.md").is_file()
               for pkg in scan_packages(load_settings(USER_SETTINGS)))


# ── list ────────────────────────────────────────────────────────────────────

def cmd_list(as_json: bool = False) -> None:
    rows = collect_rows()
    if as_json:
        print(json.dumps([{**r, "path": str(r["path"])} for r in rows], indent=2))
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


# ── cleanup ─────────────────────────────────────────────────────────────────

def cmd_cleanup(apply: bool = False) -> None:
    """Best-of-class cleanup sweep. Finds and (with --apply) fixes:
    1. dangling symlinks in skill dirs (broken by moves/migrations) → remove
    2. stale patterns in settings.json skills[] (cover nothing) → remove
    3. stale counters in state file (group/skill gone) → remove
    4. empty skill dirs (no SKILL.md, no members, not a group) → remove
    5. duplicate skills across sources (same name, both reachable) → report
    6. broken frontmatter (missing description) → report
    Safety: never touches ON/MANUAL skills; removals only with --apply."""
    from .core import USER_AGENTS_SKILLS, USER_PI_SKILLS
    from .discovery import parse_frontmatter
    from .status import collect_rows
    findings: list[tuple[str, str, bool]] = []  # (kind, detail, fixable)
    # 1. dangling symlinks
    for d in (USER_PI_SKILLS, USER_AGENTS_SKILLS):
        if not d.is_dir():
            continue
        for child in sorted(d.iterdir()):
            if child.is_symlink() and not child.exists():
                findings.append(("dangling-symlink", str(child), True))
    # 2. stale patterns
    data = load_settings(USER_SETTINGS)
    entries = filter_entries(data)
    rows = collect_rows()
    known = {r["skill"] for r in rows}
    from .status import pattern_matches
    stale = [e for e in entries if e.startswith(("+", "-", "!")) and not any(pattern_matches(k, e) for k in known)]
    for e in stale:
        findings.append(("stale-pattern", e, True))
    # 3. stale counters
    state = load_state()
    for g in list(state.get("counters", {})):
        if g not in known and not g.startswith(".trial/"):
            findings.append(("stale-counter", g, True))
    # 4. empty skill dirs (not groups, no SKILL.md, no members)
    for d in (USER_PI_SKILLS, USER_AGENTS_SKILLS):
        if not d.is_dir():
            continue
        for child in sorted(d.iterdir()):
            if child.is_dir() and not child.is_symlink() and not child.name.startswith(".") and not (child / "SKILL.md").exists() and not list(child.rglob("SKILL.md")):
                findings.append(("empty-dir", str(child), True))
    # 5. duplicates (report only)
    by_base: dict[str, list[str]] = {}
    for r in rows:
        if r["enabled"]:
            by_base.setdefault(r["skill"].split("/")[-1], []).append(r["source"])
    for base, srcs in by_base.items():
        if len(srcs) > 1:
            findings.append(("duplicate-active", f"{base} ({', '.join(srcs)})", False))
    # 6. broken frontmatter (report only)
    for r in rows:
        fm = parse_frontmatter(r["path"])
        if not fm.get("description", "").strip():
            findings.append(("broken-frontmatter", r["skill"], False))
    if not findings:
        print("ok: nothing to clean")
        return
    for kind, detail, fixable in findings:
        mark = "fix" if fixable else "info"
        print(f"{mark:4} {kind:<20} {detail}")
    fixable = [f for f in findings if f[2]]
    if not apply:
        print(f"\n{len(fixable)} fixable — rerun with --apply to fix")
        return
    # apply fixes
    n = 0
    for kind, detail, fixable in findings:
        if not fixable:
            continue
        if kind == "dangling-symlink":
            Path(detail).unlink()
            n += 1
        elif kind == "stale-pattern":
            data["skills"] = [e for e in data["skills"] if e != detail]
            n += 1
        elif kind == "stale-counter":
            state.get("counters", {}).pop(kind if False else detail, None)
            n += 1
        elif kind == "empty-dir":
            import shutil
            shutil.rmtree(detail)
            n += 1
    save_settings(USER_SETTINGS, data)
    save_state(state)
    print(f"\nfixed {n} finding(s)")


# ── parking (physically away from pi's sight) ──────────────────────────────

def cmd_park(rest: list[str]) -> None:
    """park <name> [--group] | unpark <name> | parking
    Parked skills move to ~/.skillbert/parking/ — completely invisible to pi
    (not scanned, not filtered, zero noise). unpark brings them back."""
    from .core import PARKING_DIR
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
        _strip_patterns(name)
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


def _find_skill_dir(name: str) -> "Path | None":
    """Find the dir of a skill (group/name or name) in any source."""
    from .discovery import scan_skill_sources
    for _l, base, _sp in scan_skill_sources():
        cand = base / "skills" / name
        if cand.is_dir():
            return cand
    return None


def _strip_patterns(name: str) -> None:
    """Remove filter patterns touching a skill/group before parking it."""
    data = load_settings(USER_SETTINGS)
    entries = filter_entries(data)
    def strip(e: str) -> str:
        return e[1:] if e[:1] in "+-!" else e
    forms = {f"skills/{name}", f"skills/{name}/**"}
    data["skills"] = [e for e in entries if strip(e) not in forms]
    save_settings(USER_SETTINGS, data)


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
    from .discovery import scan_skill_sources, discover_groups
    from .core import scan_packages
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
        r = subprocess.run(["pi", "update", "--extensions"], capture_output=True, text=True)
        print(r.stdout or r.stderr)
        return
    if src == "upstream":
        url = info["detail"]
        print(f"updating {name} from {url} via npx skills")
        r = subprocess.run(["npx", "-y", "skills@latest", "update", name],
                            capture_output=True, text=True)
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


# ── recommend (curated list) ─────────────────────────────────────────────────

REC_SEED = [
    {"name": "matt-pocock", "type": "group", "category": "developer",
     "why": "34 TS/teaching/writing skills from Matt Pocock (tdd, teach, writing-*)."},
    {"name": "ui-jakubkrehel", "type": "group", "category": "ui",
     "why": "14 UI polish skills: accessibility, colors, typography, layout, variants."},
    {"name": "kicad-pcb", "type": "skill", "category": "pcb",
     "why": "KiCad PCB design via MCP server — schematics, routing, DRC, Gerber."},
]


def cmd_recommend(rest: list[str]) -> None:
    """recommend list | add <name> --type <skill|group> --cat <cat> --why "..." |
    remove <name> | trial <name> [--days N]"""
    state = load_state()
    recs: list[dict] = state.setdefault("recommended", [])
    if not recs:
        recs.extend(REC_SEED)
        save_state(state)
    sub = rest[0] if rest else "list"
    if sub == "list":
        print(f"{'NAME':<22} {'TYPE':<7} {'CAT':<10} WHY")
        for r in sorted(recs, key=lambda x: x.get("category", "")):
            print(f"{r['name']:<22} {r.get('type', 'skill'):<7} {r.get('category', ''):<10} {r.get('why', '')[:70]}")
        print("\ntry: skillbert recommend trial <name>  — sandbox it for a few days")
    elif sub == "add" and len(rest) >= 2:
        name = rest[1]
        typ, cat, why = "skill", "general", ""
        i = 2
        while i < len(rest):
            if rest[i] == "--type" and i + 1 < len(rest):
                typ = rest[i + 1]; i += 2
            elif rest[i] == "--cat" and i + 1 < len(rest):
                cat = rest[i + 1]; i += 2
            elif rest[i] == "--why" and i + 1 < len(rest):
                why = rest[i + 1]; i += 2
            else:
                i += 1
        if any(r["name"] == name for r in recs):
            die(f"already recommended: {name}")
        recs.append({"name": name, "type": typ, "category": cat, "why": why})
        save_state(state)
        print(f"recommended added: {name} ({typ}, {cat})")
    elif sub == "remove" and len(rest) >= 2:
        before = len(recs)
        state["recommended"] = [r for r in recs if r["name"] != rest[1]]
        save_state(state)
        print(f"removed {before - len(state['recommended'])} entr(y/ies)")
    elif sub == "trial" and len(rest) >= 2:
        name = rest[1]
        days = 3
        for i, a in enumerate(rest):
            if a == "--days" and i + 1 < len(rest):
                days = int(rest[i + 1])
        rec = next((r for r in recs if r["name"] == name), None)
        if rec is None:
            die(f"not recommended: {name} (add it first: recommend add)")
        if rec.get("type") == "group":
            cmd_group(name, True, False, days)
        else:
            from .discovery import scan_skill_sources
            src = next((base / "skills" / name for _l, base, _sp in scan_skill_sources() if (base / "skills" / name / "SKILL.md").is_file()), None)
            if src is None:
                die(f"recommended skill not found on disk: {name}")
            cmd_trial(str(src), days)
    else:
        die('usage: recommend list | add <name> [--type s] [--cat c] [--why "..."] | remove <name> | trial <name> [--days N]')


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
