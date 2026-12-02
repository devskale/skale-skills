"""skillbert doctor + audit: sanity checks and one-page management summary."""
from __future__ import annotations

from .core import USER_SETTINGS, filter_entries, load_settings, load_state
from .discovery import skill_tokens
from .groups import named_groups
from .status import collect_rows, pattern_matches


def cmd_doctor() -> None:
    problems: list[str] = []
    rows = collect_rows()
    by_skill = {r["skill"]: r for r in rows}
    # 1. stale patterns: cover no known skill (groups' tree-globs are fine)
    entries = filter_entries(load_settings(USER_SETTINGS))
    for e in entries:
        if e.startswith(("+", "-", "!")) and not any(pattern_matches(k, e) for k in by_skill):
            problems.append(f"stale pattern: {e} (covers no known skill)")
    # 2. broken frontmatter (missing/empty description)
    from .discovery import parse_frontmatter
    for r in rows:
        fm = parse_frontmatter(r["path"])
        desc = fm.get("description", "")
        if not desc.strip():
            problems.append(f"broken frontmatter: {r['skill']} (missing/empty description)")
    # 3. duplicates active in multiple sources
    seen: dict[str, str] = {}
    for r in rows:
        base = r["skill"].split("/")[-1]
        if r["enabled"] and base in seen:
            problems.append(f"duplicate active: {base} ({seen[base]} and {r['source']})")
        if r["enabled"]:
            seen[base] = r["source"]
    # 4. context budget
    total = sum(skill_tokens(r["path"]) for r in rows if r["enabled"] and not r["hidden"])
    if total > 20000:
        problems.append(f"context budget: {total} visible tokens (recommend < 20000)")
    if problems:
        for p in problems:
            print(f"problem: {p}")
        raise SystemExit(1)
    print("ok: no problems found")


def cmd_audit() -> None:
    rows = collect_rows()
    on = [r for r in rows if r["enabled"] and not r["hidden"]]
    manual = [r for r in rows if r["enabled"] and r["hidden"]]
    off = [r for r in rows if r["enabled"] is False]
    tok = sum(skill_tokens(r["path"]) for r in on)
    print(f"skills: {len(on)} visible (≈{tok} tok) · {len(manual)} manual · {len(off)} off · {len(rows)} total")
    ng = named_groups()
    if ng:
        print(f"named groups: {', '.join(sorted(ng))}")
    usage = load_state().get("usage", {})
    if usage:
        top = sorted(usage.items(), key=lambda x: -x[1])[:5]
        print("top usage: " + ", ".join(f"{k} ({v})" for k, v in top))
