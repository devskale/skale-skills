"""skillbert recommend: curated list of interesting skills/groups."""
from __future__ import annotations

from .commands import cmd_group, cmd_trial
from .core import die, load_state, positive_int, save_state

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
                days = positive_int(rest[i + 1], "--days")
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


