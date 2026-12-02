#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""
skillbert — manage pi skill enablement across global and project scopes.

Sources scanned (same order pi loads them):
  project .pi/skills/        (baseDir <projekt>/.pi, trusted projects only)
  project .agents/skills/    (baseDir <projekt>/.agents, cwd + ancestors to repo root)
  user   ~/.pi/agent/skills/ (baseDir ~/.pi/agent)
  user   ~/.agents/skills/   (baseDir ~/.agents)
  package skills (skale-skills) — read-only view + delegation hint to skill-filter.sh

Filter semantics (pi package-manager, verified):
  default: everything enabled
  !pattern   glob-exclude (minimatch: matches rel path, filename, parent dir)
  +path      force-include exact (overrides !)
  -path      force-exclude exact (overrides + — strongest)

Commands:
  list [--json]              all skills, status, source, scope
  enable <name> [--project]   force-include (+) in global or project skills[]
  disable <name> [--project]  glob-exclude (!) in global or project skills[]
  enable <name> --package     enable in the skale-skills package skills[] filter
  disable <name> --package    disable in the skale-skills package skills[] filter
  why <name>                 which filter entry causes the current status
  doctor                     full sanity: stale, duplicates, broken frontmatter, budget
  audit                      one-page management summary (state, budget, risks)
"""
from __future__ import annotations

import json
import re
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
STATE_FILE = USER_PI / ".skillbert.json"   # timed-group counters ("ab und wann dazuschalten")


def die(msg: str) -> "None":
    print(f"skillbert: error: {msg}", file=sys.stderr)
    sys.exit(1)


def info(msg: str) -> "None":
    print(f"skillbert: {msg}", file=sys.stderr)


def find_repo_root(start: Path) -> Path:
    """Walk up from start to the first git root (like pi does)."""
    for d in [start, *start.parents]:
        if (d / ".git").exists():
            return d
    return start


def project_pi_dir() -> Path | None:
    """Nearest .pi directory from cwd to repo root (pi project scope)."""
    cwd = Path.cwd().resolve()
    root = find_repo_root(cwd)
    for d in [cwd, *cwd.parents]:
        if d == root or root in d.parents:
            if (d / ".pi").is_dir():
                return d / ".pi"
        if d == root:
            break
    return None


def scan_skill_dirs() -> list[tuple[str, Path]]:
    """Return (label, baseDir) for every existing skill source, pi order."""
    out: list[tuple[str, Path]] = []
    cwd = Path.cwd().resolve()
    root = find_repo_root(cwd)
    # project .pi (skills/ subdir OR plain-path entries in its settings.json)
    ppi = project_pi_dir()
    if ppi and ((ppi / "skills").is_dir() or (ppi / "settings.json").is_file()):
        out.append(("project:.pi", ppi))
    # project .agents/skills (cwd + ancestors, stop at repo root, skip user dir)
    for d in [cwd, *cwd.parents]:
        if (d / ".agents" / "skills").is_dir() and (d / ".agents" / "skills") != USER_AGENTS_SKILLS:
            out.append((f"project:.agents:{d.name}", d / ".agents"))
        if d == root:
            break
    if USER_PI_SKILLS.is_dir():
        out.append(("user:.pi", USER_PI))
    if USER_AGENTS_SKILLS.is_dir():
        out.append(("user:.agents", USER_AGENTS))
    return out


def discover_skills(base_dir: Path) -> dict[str, Path]:
    """name -> SKILL.md path, recursive (pi discovers dirs containing SKILL.md recursively).
    Nested skills (groups) get a dotted name: group-dir/skill-name."""
    skills_dir = base_dir / "skills"
    if not skills_dir.is_dir():
        return {}
    out: dict[str, Path] = {}
    for md in sorted(skills_dir.rglob("SKILL.md")):
        rel = md.parent.relative_to(skills_dir)
        out[str(rel)] = md  # "name" or "group/name"
    return out


def discover_groups(base_dir: Path) -> dict[str, list[str]]:
    """group name -> member skill names. A group is a subdir of skills/ without its own SKILL.md."""
    skills_dir = base_dir / "skills"
    if not skills_dir.is_dir():
        return {}
    out: dict[str, list[str]] = {}
    for child in sorted(skills_dir.iterdir()):
        if child.is_dir() and not (child / "SKILL.md").exists():
            members = [f"{child.name}/{m.name}" for m in sorted(child.iterdir())
                       if m.is_dir() and (m / "SKILL.md").is_file()]
            if members:
                out[child.name] = members
    return out


def is_hidden(skill_md: Path) -> bool:
    """True if SKILL.md frontmatter has disable-model-invocation: true."""
    return parse_frontmatter(skill_md).get("disable-model-invocation", "").strip().lower() == "true"


def parse_frontmatter(skill_md: Path) -> dict[str, str]:
    """Parse simple YAML frontmatter (key: value lines) from a SKILL.md."""
    try:
        text = skill_md.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    if not text.startswith("---"):
        return {}
    end = text.find("\n---", 3)
    if end == -1:
        return {}
    out: dict[str, str] = {}
    for line in text[3:end].splitlines():
        if line.strip().startswith("#") or line.startswith((" ", "\t")):
            continue  # comments and nested keys (lists like metadata:)
        if ":" not in line:
            continue
        key, _, val = line.partition(":")
        out[key.strip()] = val.strip().strip('"').strip("'")
    return out


def validate_skill(skill_md: Path) -> list[str]:
    """Frontmatter problems pi would warn about (spec: name, description)."""
    problems: list[str] = []
    fm = parse_frontmatter(skill_md)
    name = fm.get("name", "")
    desc = fm.get("description", "")
    if not name:
        problems.append("missing name")
    elif name != skill_md.parent.name:
        problems.append(f"name '{name}' != dir '{skill_md.parent.name}'")
    if not desc:
        problems.append("missing description (pi will not load it)")
    elif len(desc) > 1024:
        problems.append(f"description {len(desc)} chars > 1024 limit")
    if name and (len(name) > 64 or not all(c.isalnum() or c == "-" for c in name)
                or "--" in name or name.startswith("-") or name.endswith("-")):
        problems.append(f"invalid name syntax: '{name}'")
    return problems


def skill_tokens(skill_md: Path) -> int:
    """Rough Level-1 catalog cost: name + description, ~4 chars/token."""
    fm = parse_frontmatter(skill_md)
    return (len(fm.get("name", "")) + len(fm.get("description", ""))) // 4 + 30


def plain_paths(settings: dict) -> list[str]:
    """Plain (non-override) skill paths from skills[] — pi loads these directly."""
    return [e for e in filter_entries(settings) if not e.startswith(("!", "+", "-"))]


def skills_from_plain_paths(settings_path: Path, settings: dict) -> dict[str, Path]:
    """name -> SKILL.md for plain-path entries, resolved like pi does (relative to settings dir)."""
    out: dict[str, Path] = {}
    for raw in plain_paths(settings):
        p = Path(raw)
        if not p.is_absolute():
            p = settings_path.parent / p
        p = p.resolve()
        if p.is_dir():
            # a skills directory: take its direct children with SKILL.md
            for child in sorted(p.iterdir()):
                if child.is_dir() and (child / "SKILL.md").is_file():
                    out[child.name] = child / "SKILL.md"
        elif p.is_file() and p.name == "SKILL.md":
            out[p.parent.name] = p
    return out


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


# --- minimatch-lite: we only need the patterns skillbert itself writes ---
# pi matches: rel path, filename, parent-dir name, and full posix path.
# skillbert writes patterns as `skills/<name>/**` (glob) and `skills/<name>` (exact).

def pattern_matches(name: str, pattern: str) -> bool:
    """True if a !pattern pi-style glob would exclude skill <name> (name may be 'group/skill')."""
    p = pattern.strip("/")
    cands = [
        p == f"skills/{name}",           # parent dir rel path
        p == f"skills/{name}/**",        # tree glob
        p == name,                       # bare path (pi matches parent-dir path)
        p == name.rsplit("/", 1)[-1],    # bare dir name
        p == f"skills/{name}/SKILL.md",  # file rel path
    ]
    # tree glob over a prefix of the path (group glob): skills/<group>/** covers <group>/<skill>
    if p.endswith("/**"):
        prefix = p[:-3]
        if name.startswith(prefix.rstrip("/") + "/") or f"skills/{name}".startswith(prefix.rstrip("/") + "/"):
            return True
    return any(cands)


def status_of(name: str, entries: list[str]) -> tuple[bool, str]:
    """Replicate pi's isEnabledByOverrides for one skill. Returns (enabled, reason)."""
    excl = [e[1:] for e in entries if e.startswith("!")]
    finc = [e[1:] for e in entries if e.startswith("+")]
    fexc = [e[1:] for e in entries if e.startswith("-")]
    enabled = True
    reason = "default (no filter)"
    for p in excl:
        if pattern_matches(name, p):
            enabled = False
            reason = f"! {p}"
    for p in finc:
        if pattern_matches(name, p):
            enabled = True
            reason = f"+ {p}"
    for p in fexc:
        if pattern_matches(name, p):
            enabled = False
            reason = f"- {p}"
    return enabled, reason


def pkg_skills_filter(settings: dict) -> list[str] | None:
    """The skale-skills package skills[] filter, or None if not configured."""
    for x in settings.get("packages", []):
        if isinstance(x, dict) and x.get("source") == PKG_SOURCE:
            v = x.get("skills")
            return v if isinstance(v, list) else None
    return None


def pkg_status(name: str, patterns: list[str] | None) -> tuple[bool | None, str]:
    """Package filter semantics (pi applyPatterns): plain = include set."""
    if patterns is None:
        return True, "default (no package filter — all enabled)"
    includes = [p for p in patterns if not p.startswith(("!", "+", "-"))]
    excl = [p[1:] for p in patterns if p.startswith("!")]
    finc = [p[1:] for p in patterns if p.startswith("+")]
    fexc = [p[1:] for p in patterns if p.startswith("-")]
    enabled = True
    reason = "default (no filter)"
    if includes:
        enabled = any(pattern_matches(name, p) for p in includes)
        reason = f"include-set: {next((p for p in includes if pattern_matches(name, p)), 'not listed')}"
    for p in excl:
        if pattern_matches(name, p):
            enabled = False
            reason = f"! {p}"
    for p in finc:
        if pattern_matches(name, p):
            enabled = True
            reason = f"+ {p}"
    for p in fexc:
        if pattern_matches(name, p):
            enabled = False
            reason = f"- {p}"
    return enabled, reason


def cmd_list(as_json: bool) -> None:
    rows: list[dict] = []
    for label, base in scan_skill_dirs():
        settings_path = USER_SETTINGS if base in (USER_PI, USER_AGENTS) else base / "settings.json"
        settings = load_settings(settings_path)
        entries = filter_entries(settings)
        for name, md in discover_skills(base).items():
            enabled, reason = status_of(name, entries)
            rows.append({
                "skill": name,
                "source": label,
                "scope": "global" if settings_path == USER_SETTINGS else "project",
                "enabled": enabled,
                "hidden": is_hidden(md),
                "why": reason,
            })
        # plain-path entries: pi loads these directly (like --skill)
        for name, md in skills_from_plain_paths(settings_path, settings).items():
            if not any(r["skill"] == name and r["source"] == label for r in rows):
                rows.append({
                    "skill": name,
                    "source": f"{label}:path",
                    "scope": "global" if settings_path == USER_SETTINGS else "project",
                    "enabled": True,
                    "hidden": is_hidden(md),
                    "why": "loaded via plain path entry",
                })
    # package skills (skale-skills) — live status via package skills[] filter
    pkg_settings = load_settings(USER_SETTINGS)
    pkg_patterns = pkg_skills_filter(pkg_settings)
    if PKG_SKILLS_DIR.is_dir():
        for child in sorted(PKG_SKILLS_DIR.iterdir()):
            if child.is_dir() and (child / "SKILL.md").is_file():
                enabled, reason = pkg_status(child.name, pkg_patterns)
                rows.append({
                    "skill": child.name,
                    "source": "package:skale-skills",
                    "scope": "package",
                    "enabled": enabled,
                    "hidden": is_hidden(child / "SKILL.md"),
                    "why": reason,
                })
    if as_json:
        print(json.dumps(rows, indent=2))
        return
    # nice table: enabled first, then package, then disabled (collapsed count)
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


def target_settings(project: bool) -> tuple[Path, str]:
    if project:
        ppi = project_pi_dir()
        if ppi is None:
            die("no .pi directory found from cwd to repo root — create <projekt>/.pi/ first")
        return ppi / "settings.json", "project"
    return USER_SETTINGS, "global"


def cmd_pkg_toggle(name: str, enable: bool) -> None:
    """Enable/disable a skill in the skale-skills package skills[] filter."""
    if not enable and name in MUST_HAVES:
        die(f"{name} is a must-have and cannot be disabled")
    if not PKG_SKILLS_DIR.is_dir() or not (PKG_SKILLS_DIR / name / "SKILL.md").is_file():
        die(f"unknown package skill: {name} (not in {PKG_SKILLS_DIR})")
    data = load_settings(USER_SETTINGS)
    pkg = next((x for x in data.get("packages", [])
                if isinstance(x, dict) and x.get("source") == PKG_SOURCE), None)
    if pkg is None:
        die(f"skale-skills package not found in {USER_SETTINGS}")
    entries = pkg.get("skills", [])
    # canonical forms (same as skill-filter.sh): +skills/<name>/SKILL.md / !skills/<name>/**
    inc_form, exc_form = f"skills/{name}/SKILL.md", f"skills/{name}/**"
    def strip(e: str) -> str:
        return e[1:] if e[:1] in "+-!" else e
    kept = [e for e in entries if strip(e) not in (inc_form, exc_form, name)]
    if enable:
        kept.append(f"+{inc_form}")
    else:
        kept.append(f"!{exc_form}")
    pkg["skills"] = kept
    save_settings(USER_SETTINGS, data)
    verb = "enabled" if enable else "disabled"
    print(f"{verb} {name} (package, {USER_SETTINGS}): {'+' if enable else '!'}{inc_form if enable else exc_form}")
    print("restart pi (or /reload) to apply")


def skill_exists_somewhere(name: str) -> bool:
    """True if the skill exists in any scanned source (incl. package). Accepts group/skill."""
    for _label, base in scan_skill_dirs():
        settings_path = USER_SETTINGS if base in (USER_PI, USER_AGENTS) else base / "settings.json"
        settings = load_settings(settings_path)
        if name in discover_skills(base) or name in skills_from_plain_paths(settings_path, settings):
            return True
    return PKG_SKILLS_DIR.is_dir() and (PKG_SKILLS_DIR / name / "SKILL.md").is_file()


def load_state() -> dict:
    if not STATE_FILE.exists():
        return {"counters": {}}
    try:
        return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return {"counters": {}}


def save_state(state: dict) -> None:
    STATE_FILE.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def apply_group_pattern(grp: str, enable: bool) -> None:
    """Write the group tree-glob pattern into global settings (shared by group cmd + auto-expiry)."""
    data = load_settings(USER_SETTINGS)
    entries = filter_entries(data)
    tree = f"skills/{grp}/**"
    def strip(e: str) -> str:
        return e[1:] if e[:1] in "+-!" else e
    kept = [e for e in entries if strip(e) not in (tree, f"skills/{grp}")]
    kept.append(f"+{tree}" if enable else f"!{tree}")
    data["skills"] = kept
    save_settings(USER_SETTINGS, data)


def tick_counters() -> list[str]:
    """Per-day countdown for timed groups; auto-disable at 0. One calendar day = one use.
    Called at the start of every skillbert run — self-healing, no hook needed."""
    from datetime import date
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
            apply_group_pattern(g, False)
            del counters[g]
            changed = True
            notices.append(f"timed group {g} expired — auto-disabled (was --uses)")
        elif c.get("last") == today and changed:
            pass
    if changed:
        save_state(state)
    return notices


def is_group(name: str) -> str | None:
    """Return the group name if <name> is a group (a skills/ subdir without own SKILL.md)."""
    for _label, base in scan_skill_dirs():
        groups = discover_groups(base)
        if name in groups:
            return name
    return None


def cmd_group(name: str, enable: bool, project: bool, uses: int | None = None) -> None:
    """Enable/disable a whole skill group with one tree-glob pattern.
    --uses N (enable only, global only): auto-disable after N calendar days (counted per day)."""
    grp = is_group(name)
    if grp is None:
        die(f"unknown group: {name} (a group is a subdir of skills/ without its own SKILL.md)")
    if uses is not None:
        if not enable:
            die("--uses only makes sense with enable")
        if project:
            die("--uses only supports global scope")
    path, scope = target_settings(project)
    if uses is not None:
        from datetime import date
        apply_group_pattern(grp, True)
        state = load_state()
        state.setdefault("counters", {})[grp] = {
            "remaining": uses,
            "last": date.today().isoformat(),
        }
        save_state(state)
        print(f"enabled group {grp} (global, timed): +skills/{grp}/** — auto-off after {uses} more day(s)")
        print("restart pi (or /reload) to apply")
        return
    data = load_settings(path)
    entries = filter_entries(data)
    tree = f"skills/{grp}/**"
    def strip(e: str) -> str:
        return e[1:] if e[:1] in "+-!" else e
    kept = [e for e in entries if strip(e) not in (tree, f"skills/{grp}")]
    kept.append(f"!{tree}" if not enable else f"+{tree}")
    data["skills"] = kept
    save_settings(path, data)
    verb = "enabled" if enable else "disabled"
    print(f"{verb} group {grp} ({scope}, {path}): {'+' if enable else '!'}{tree}")
    print("restart pi (or /reload) to apply")


def cmd_groups() -> None:
    """List all skill groups with member counts and status."""
    found = False
    for label, base in scan_skill_dirs():
        settings_path = USER_SETTINGS if base in (USER_PI, USER_AGENTS) else base / "settings.json"
        settings = load_settings(settings_path)
        entries = filter_entries(settings)
        for gname, members in discover_groups(base).items():
            found = True
            on = sum(1 for m in members if status_of(m, entries)[0])
            print(f"{gname}: {len(members)} skills, {on} enabled  [{label}]")
            if on and on < len(members):
                for m in members:
                    e, why = status_of(m, entries)
                    if e:
                        print(f"  + {m}  ({why})")
    if not found:
        print("no groups found (a group is a skills/ subdir without its own SKILL.md, containing skills)")


def cmd_enable(name: str, project: bool) -> None:
    if name in MUST_HAVES and not project:
        info(f"{name} is a must-have — already enabled by default, nothing to do")
        return
    if not skill_exists_somewhere(name):
        die(f"unknown skill: {name} (not found in any scanned source — enable creates stale patterns)")
    path, scope = target_settings(project)
    data = load_settings(path)
    entries = filter_entries(data)
    entries = [e for e in entries if not (e.startswith(("!", "-", "+")) ) or not pattern_matches(name, e[1:])]
    entry = f"+skills/{name}"
    if entry not in entries:
        entries.append(entry)
    data["skills"] = entries
    save_settings(path, data)
    print(f"enabled {name} ({scope}, {path}): +skills/{name}")
    print("restart pi (or /reload) to apply")


def cmd_disable(name: str, project: bool) -> None:
    if name in MUST_HAVES:
        die(f"{name} is a must-have and cannot be disabled")
    if not skill_exists_somewhere(name):
        die(f"unknown skill: {name} (not found in any scanned source — disable creates stale patterns)")
    path, scope = target_settings(project)
    data = load_settings(path)
    entries = filter_entries(data)
    entries = [e for e in entries if not (e.startswith(("!", "-", "+")) ) or not pattern_matches(name, e[1:])]
    entry = f"!skills/{name}/**"
    if entry not in entries:
        entries.append(entry)
    data["skills"] = entries
    save_settings(path, data)
    print(f"disabled {name} ({scope}, {path}): !skills/{name}/**")
    print("restart pi (or /reload) to apply")


def cmd_why(name: str) -> None:
    found = False
    for label, base in scan_skill_dirs():
        settings_path = USER_SETTINGS if base in (USER_PI, USER_AGENTS) else base / "settings.json"
        settings = load_settings(settings_path)
        entries = filter_entries(settings)
        discovered = discover_skills(base)
        if name in discovered:
            found = True
            enabled, reason = status_of(name, entries)
            hidden = is_hidden(discovered[name])
            state = "off" if not enabled else ("HIDDEN (manual-only)" if hidden else "ENABLED")
            print(f"{name} [{label}] -> {state} because: {reason}")
            print(f"  filter source: {settings_path}")
        for pname, md in skills_from_plain_paths(settings_path, settings).items():
            if pname == name and pname not in discovered:
                found = True
                hidden = is_hidden(md)
                state = "HIDDEN (manual-only)" if hidden else "ENABLED"
                print(f"{name} [{label}:path] -> {state} because: loaded via plain path entry")
                print(f"  filter source: {settings_path}")
    # package skills — always shown when the skill exists there
    pkg_settings = load_settings(USER_SETTINGS)
    pkg_patterns = pkg_skills_filter(pkg_settings)
    if PKG_SKILLS_DIR.is_dir() and (PKG_SKILLS_DIR / name / "SKILL.md").is_file():
        found = True
        enabled, reason = pkg_status(name, pkg_patterns)
        hidden = is_hidden(PKG_SKILLS_DIR / name / "SKILL.md")
        state = "off" if not enabled else ("HIDDEN (manual-only)" if hidden else "ENABLED")
        print(f"{name} [package:skale-skills] -> {state} because: {reason}")
        print(f"  filter source: {USER_SETTINGS} (packages[].skills)")
    if not found:
        print(f"{name}: not found in any scanned skill source")


def collect_rows() -> list[dict]:
    """All skill rows (same logic as cmd_list) — shared by doctor/audit."""
    rows: list[dict] = []
    for label, base in scan_skill_dirs():
        settings_path = USER_SETTINGS if base in (USER_PI, USER_AGENTS) else base / "settings.json"
        settings = load_settings(settings_path)
        entries = filter_entries(settings)
        for name, md in discover_skills(base).items():
            enabled, reason = status_of(name, entries)
            rows.append({
                "skill": name, "source": label, "md": md,
                "scope": "global" if settings_path == USER_SETTINGS else "project",
                "enabled": enabled, "hidden": is_hidden(md), "why": reason,
            })
        for name, md in skills_from_plain_paths(settings_path, settings).items():
            if not any(r["skill"] == name and r["source"] == label for r in rows):
                rows.append({
                    "skill": name, "source": f"{label}:path", "md": md,
                    "scope": "global" if settings_path == USER_SETTINGS else "project",
                    "enabled": True, "hidden": is_hidden(md),
                    "why": "loaded via plain path entry",
                })
    pkg_settings = load_settings(USER_SETTINGS)
    pkg_patterns = pkg_skills_filter(pkg_settings)
    if PKG_SKILLS_DIR.is_dir():
        for child in sorted(PKG_SKILLS_DIR.iterdir()):
            if child.is_dir() and (child / "SKILL.md").is_file():
                enabled, reason = pkg_status(child.name, pkg_patterns)
                rows.append({
                    "skill": child.name, "source": "package:skale-skills", "md": child / "SKILL.md",
                    "scope": "package", "enabled": enabled, "hidden": is_hidden(child / "SKILL.md"),
                    "why": reason,
                })
    return rows


def cmd_doctor() -> None:
    problems = 0
    rows = collect_rows()
    # 1. stale patterns (groups count as known: their tree glob is valid)
    known_groups: set[str] = set()
    for _label, base in scan_skill_dirs():
        known_groups.update(discover_groups(base))
    by_settings: dict[Path, set[str]] = {}
    for r in rows:
        sp = USER_SETTINGS if r["scope"] in ("global", "package") else Path(r["md"]).parent.parent / "settings.json"
        by_settings.setdefault(sp, set()).add(r["skill"])
    for sp, known in by_settings.items():
        for e in filter_entries(load_settings(sp)):
            if e.startswith(("!", "+", "-")):
                m = re.sub(r"^[/!+-]", "", e).removeprefix("skills/").removesuffix("/**").removesuffix("/SKILL.md")
                if m and m not in known and m not in known_groups:
                    print(f"stale pattern in {sp}: {e} (no such skill: {m})")
                    problems += 1
    # 2. broken frontmatter (enabled skills only — pi skips broken ones silently)
    for r in rows:
        if not r["enabled"]:
            continue
        for p in validate_skill(r["md"]):
            print(f"broken frontmatter: {r['skill']} [{r['source']}]: {p}")
            problems += 1
    # 3. duplicate skills across sources (name collisions: first source wins)
    by_name: dict[str, list[dict]] = {}
    for r in rows:
        by_name.setdefault(r["skill"], []).append(r)
    dup_active: list[str] = []
    dup_inactive = 0
    for name, rs in sorted(by_name.items()):
        on_sources = [r["source"] for r in rs if r["enabled"]]
        if len(on_sources) > 1:
            dup_active.append(f"{name} ({', '.join(on_sources)}) — first wins, rest dead weight")
        elif len(rs) > 1:
            dup_inactive += 1
    for d in dup_active:
        print(f"duplicate (ACTIVE): {d}")
        problems += 1
    if dup_inactive:
        print(f"duplicate (inactive): {dup_inactive} skill name(s) exist in multiple sources — consolidate to one (cosmetic, all copies off)")
        problems += 1
    # 4. context budget of the active catalog
    active = [r for r in rows if r["enabled"] and not r["hidden"]]
    tokens = sum(skill_tokens(r["md"]) for r in active)
    budget_note = f"context budget: {len(active)} visible skills ≈ {tokens} tokens in system prompt"
    if len(active) > 15:
        print(f"{budget_note} — over the recommended 4-8 per task domain (context rot risk)")
        problems += 1
    else:
        print(budget_note)
    if problems == 0:
        print("ok: no problems found")
    else:
        print(f"{problems} problem(s)")


def cmd_audit() -> None:
    """One-page management summary."""
    rows = collect_rows()
    active = [r for r in rows if r["enabled"] and not r["hidden"]]
    manual = [r for r in rows if r["enabled"] and r["hidden"]]
    off = [r for r in rows if not r["enabled"]]
    tokens = sum(skill_tokens(r["md"]) for r in active)
    print("═" * 62)
    print("SKILLBERT AUDIT")
    print("═" * 62)
    print(f"visible (in prompt):  {len(active):>3}  ≈ {tokens} tokens")
    print(f"manual-only (hidden): {len(manual):>3}")
    print(f"off (not loaded):    {len(off):>3}")
    print(f"package total:       {len([r for r in rows if r['scope'] == 'package']):>3}")
    print("─" * 62)
    print("ACTIVE LOAD:")
    for r in sorted(active, key=lambda x: (x["scope"], x["skill"])):
        print(f"  {r['skill']:<28} {r['source']}")
    if manual:
        print("MANUAL-ONLY (/skill:name):")
        for r in sorted(manual, key=lambda x: x["skill"]):
            print(f"  {r['skill']:<28} {r['source']}")
    print("─" * 62)
    # risks
    risks: list[str] = []
    by_name: dict[str, list[dict]] = {}
    for r in rows:
        by_name.setdefault(r["skill"], []).append(r)
    dups = {n: rs for n, rs in by_name.items() if len(rs) > 1}
    if dups:
        risks.append(f"{len(dups)} duplicate skill name(s) across sources — run doctor for detail")
    broken = [r for r in rows if r["enabled"] and validate_skill(r["md"])]
    if broken:
        risks.append(f"{len(broken)} enabled skill(s) with broken frontmatter — run doctor for detail")
    if len(active) > 15:
        risks.append(f"{len(active)} visible skills — context rot risk (recommend 4-8 per domain)")
    if risks:
        print("RISKS:")
        for r in risks:
            print(f"  ⚠ {r}")
    else:
        print("RISKS: none")
    print("═" * 62)


def main() -> None:
    args = sys.argv[1:]
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return
    cmd, rest = args[0], args[1:]
    notices = tick_counters()
    for n in notices:
        info(n)
    if cmd == "list":
        cmd_list("--json" in rest)
    elif cmd == "enable" and len(rest) >= 1:
        if "--package" in rest:
            cmd_pkg_toggle(rest[0], True)
        else:
            cmd_enable(rest[0], "--project" in rest)
    elif cmd == "disable" and len(rest) >= 1:
        if "--package" in rest:
            cmd_pkg_toggle(rest[0], False)
        else:
            cmd_disable(rest[0], "--project" in rest)
    elif cmd == "why" and len(rest) >= 1:
        cmd_why(rest[0])
    elif cmd == "group" and len(rest) >= 2:
        # group enable|disable <name> [--project] [--uses N]
        if rest[0] not in ("enable", "disable"):
            die("usage: group enable|disable <name> [--project] [--uses N]")
        uses = None
        for i, a in enumerate(rest):
            if a == "--uses" and i + 1 < len(rest):
                uses = int(rest[i + 1])
        cmd_group(rest[1], rest[0] == "enable", "--project" in rest, uses)
    elif cmd == "groups":
        cmd_groups()
    elif cmd == "doctor":
        cmd_doctor()
    elif cmd == "audit":
        cmd_audit()
    else:
        die(f"unknown command or missing arg: {' '.join(args)} — see --help")


if __name__ == "__main__":
    main()
