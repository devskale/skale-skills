"""skillbert switch: the one place that turns skills on and off in settings files.

Every write is checked against the rules pi applies: a pattern that would leave the skill as it
was is reported as a failure, not as done.
"""
from __future__ import annotations

from pathlib import Path

from .core import USER_SETTINGS, die, filter_entries, load_settings, save_settings
from .discovery import project_pi_dir
from .patterns import body, covers, is_override, own_forms, without_own
from .status import collect_rows, pkg_status, status_of


def _rel(row: dict) -> str:
    """The skill folder as pi's patterns address it: relative to baseDir, else absolute."""
    folder = row["path"].parent
    return folder.relative_to(row["base"]).as_posix() if folder.is_relative_to(row["base"]) else str(folder)


def _drop_exact(entries: list[str], row: dict) -> list[str]:
    """Without the entries that address exactly this one skill."""
    rel = _rel(row)
    forms = own_forms(row["skill"]) | {rel, f"{rel}/**", f"{rel}/SKILL.md"}
    return [e for e in entries if not (is_override(e) and (
        body(e) in forms or (e[0] in "+-" and covers(e, row["path"], row["base"]))))]


def _edit_loose(row: dict, enable: bool) -> None:
    data = load_settings(row["settings"])
    entries = _drop_exact(filter_entries(data), row)
    data["skills"] = [*entries, f"+{_rel(row)}" if enable else f"!{_rel(row)}/**"]
    save_settings(row["settings"], data)


def _edit_package(row: dict, enable: bool) -> None:
    data = load_settings(USER_SETTINGS)
    packages = data.get("packages", [])
    i = next(n for n, x in enumerate(packages)
             if (x if isinstance(x, str) else x.get("source")) == row["package"])
    entry = {"source": packages[i]} if isinstance(packages[i], str) else dict(packages[i])
    autoload = entry.get("autoload") is not False
    old = entry.get("skills") if isinstance(entry.get("skills"), list) else None
    md, base, rel = row["path"], row["base"], _rel(row)

    def on(entries: list[str] | None) -> bool:
        return pkg_status(md, base, entries, autoload)[0]

    if on(old) == enable:
        return
    kept = _drop_exact(old or [], row)
    if enable:
        tries = [kept if kept else None, [*kept, row["skill"]], [*kept, f"+{rel}"]]
        if not autoload or old == []:
            tries = tries[1:]
    else:
        plain = {row["skill"], *own_forms(row["skill"])}
        fewer = [e for e in kept if e not in plain]
        # Taking the last include out of a mixed filter would switch the other skills on.
        still_a_set = any(not is_override(e) for e in fewer) or (not fewer and old)
        tries = ([fewer] if still_a_set else []) + [[*kept, f"!{rel}/**"], [*kept, f"-{rel}"]]
    entry["skills"] = next((t for t in tries if t is not None and on(t) == enable), tries[-1])
    packages[i] = entry
    save_settings(USER_SETTINGS, data)


def pick(rows: list[dict], name: str, scope: str | None) -> list[dict]:
    """The rows a switch of `name` works on. `scope`: "project", "package" or None (global,
    or the package when the skill comes from nowhere else)."""
    hits = [r for r in rows if r["skill"] == name]
    if not hits:
        die(f"unknown skill: {name} (skillbert only writes patterns for skills that exist)")
    if scope:
        return [r for r in hits if r["scope"] == scope]
    out = [r for r in hits if r["scope"] == "global"] or [r for r in hits if r["scope"] == "package"]
    if not out:
        die(f"{name} is a project skill — add --project")
    return out


def _load_into_project(rows: list[dict], name: str) -> Path:
    """Load a user skill in this project only: pi applies project filters to project skills
    alone, but it loads any path named in the project's skills[]."""
    pi_dir = project_pi_dir()
    if pi_dir is None:
        die("no project .pi/ directory found (not inside a repo with .pi/)")
    row = next(r for r in rows if r["skill"] == name)
    path = pi_dir / "settings.json"
    data = load_settings(path)
    folder = str(row["path"].parent)
    home = str(Path.home())
    entry = "~" + folder[len(home):] if folder.startswith(home + "/") else folder
    entries = [e for e in without_own(filter_entries(data), name) if e != entry]
    data["skills"] = [*entries, entry]
    save_settings(path, data)
    return path


def switch(names: list[str], enable: bool, scope: str | None = None) -> str:
    """Turn skills on or off and verify it. Returns where it was written, for the report."""
    rows = collect_rows()
    where: list[str] = []
    todo: list[tuple[str, dict]] = []
    for name in names:
        hits = pick(rows, name, scope)
        if not hits and scope == "package":
            die(f"{name} is not a package skill")
        if not hits:
            if not enable:
                die(f"{name} is not a project skill — a project cannot switch a global skill off "
                    f"(pi applies project filters to project skills only). Off everywhere: "
                    f"skillbert disable {name}")
            where.append(f"project: {_load_into_project(rows, name)}")
            continue
        todo += [(name, r) for r in hits]
    for _name, r in todo:
        if r["scope"] == "package":
            _edit_package(r, enable)
            where.append(f"package {r['package']}: {USER_SETTINGS}")
        else:
            _edit_loose(r, enable)
            where.append(f"{r['scope']}: {r['settings']}")
    now = {(r["path"], r["source"]): r for r in collect_rows()}
    for name, r in todo:
        after = now.get((r["path"], r["source"]))
        if after is not None and after["enabled"] != enable:
            die(f"{name} is still {'on' if after['enabled'] else 'off'} — {after['why']} "
                f"in {after['settings']} wins")
    return ", ".join(dict.fromkeys(where))


def switch_group(group: str, enable: bool, project: bool) -> str:
    """Turn a physical group on or off as a whole. Returns the patterns now in force for it.

    Off is one tree-glob. On removes what blocks the group; pi reads `+` as an exact path, so a
    member that a wider filter still blocks gets its own `+` entry.
    """
    scope = "project" if project else "global"
    rows = [r for r in collect_rows() if r["scope"] == scope and r["skill"].startswith(group + "/")]
    if not rows:
        die(f"{group} has no {scope} skills" + ("" if project else " — for a project group add --project"))
    written: list[str] = []
    for path in dict.fromkeys(r["settings"] for r in rows):
        mine = [r for r in rows if r["settings"] == path]
        data = load_settings(path)
        entries = without_own(filter_entries(data), group)
        for r in mine:
            entries = _drop_exact(entries, r)
        new = [f"!skills/{group}/**"] if not enable else list(dict.fromkeys(
            f"+{_rel(r)}" for r in mine if not status_of(r["path"], r["base"], entries)[0]))
        data["skills"] = [*entries, *new]
        save_settings(path, data)
        written += new
        wrong = [r["skill"] for r in mine if status_of(r["path"], r["base"], data["skills"])[0] != enable]
        if wrong:
            die(f"group {group}: still {'off' if enable else 'on'}: {', '.join(wrong)} (see skillbert why)")
    return ", ".join(written) or "no filter needed"


def forget(key: str) -> None:
    """Drop every global entry written for a skill or group that is going away."""
    data = load_settings(USER_SETTINGS)
    entries = filter_entries(data)
    kept = without_own(entries, key)
    if kept != entries:
        data["skills"] = kept
        save_settings(USER_SETTINGS, data)
