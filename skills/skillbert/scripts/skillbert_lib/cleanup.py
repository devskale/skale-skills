"""skillbert cleanup: best-of-class cleanup sweep."""
from __future__ import annotations

from pathlib import Path

from .core import (
    AGENT_SKILLS,
    USER_AGENTS_SKILLS,
    USER_PI_SKILLS,
    USER_SETTINGS,
    filter_entries,
    load_settings,
    load_state,
    save_settings,
    save_state,
)
from .discovery import parse_frontmatter
from .status import collect_rows, pattern_matches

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
    findings: list[tuple[str, str, bool]] = []  # (kind, detail, fixable)
    # 1. dangling symlinks (pi skill dirs + shares in every agent dir)
    share_dirs = {a.dir: "dangling-share" for a in AGENT_SKILLS.values()}
    for d in (USER_PI_SKILLS, USER_AGENTS_SKILLS, *share_dirs):
        if not d.is_dir():
            continue
        for child in sorted(d.iterdir()):
            if child.is_symlink() and not child.exists():
                kind = share_dirs.get(d, "dangling-symlink")
                findings.append((kind, str(child), True))
    # 2. stale patterns
    data = load_settings(USER_SETTINGS)
    entries = filter_entries(data)
    rows = collect_rows()
    known = {r["skill"] for r in rows}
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
        if kind in ("dangling-symlink", "dangling-share"):
            Path(detail).unlink()
            n += 1
        elif kind == "stale-pattern":
            data["skills"] = [e for e in data["skills"] if e != detail]
            n += 1
        elif kind == "stale-counter":
            state.get("counters", {}).pop(detail, None)
            n += 1
        elif kind == "empty-dir":
            import shutil
            shutil.rmtree(detail)
            n += 1
    save_settings(USER_SETTINGS, data)
    save_state(state)
    print(f"\nfixed {n} finding(s)")


