"""skillbert sync + agents: keep every agent's skills dir in line with what pi loads.

pi owns the skills. An agent's personal skills dir holds a symlink share for each user-scope
skill pi has loaded (ON or MANUAL) from a source the agent does not scan itself; a share whose
skill pi no longer loads goes. Anything else in that dir — a real folder, a link to somewhere
else — is left alone and said. Project skills are not synced: every harness reads its own
project folders. One run is idempotent; `--dry-run` only says what it would do.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from .core import AGENT_SKILLS, HOME, die
from .status import collect_rows

SKILL_FILE = "SKILL.md"


@dataclass
class Plan:
    """What sync does for one agent and what it leaves alone (names, in pi's order).

    `add`/`moved`: (name, folder) to link; `moved` replaces a share of a skill that changed
    folder (or broke). `drop`: shares of skills pi no longer loads. `native`: read from a source
    the agent scans itself. `foreign`: the name is taken by something that is no share of ours.
    """

    agent: str
    add: list[tuple[str, Path]] = field(default_factory=list)
    moved: list[tuple[str, Path]] = field(default_factory=list)
    shared: list[str] = field(default_factory=list)
    drop: list[str] = field(default_factory=list)
    native: list[str] = field(default_factory=list)
    foreign: list[str] = field(default_factory=list)

    @property
    def todo(self) -> bool:
        """Whether sync would change anything."""
        return bool(self.add or self.moved or self.drop)


def pi_user_skills(rows: list[dict]) -> list[tuple[str, str, Path]]:
    """(name, source, folder) for every user-scope skill pi loads, in pi's order.

    Only a folder skill (its own `SKILL.md`) can be shared. pi settles a name on the first
    source in load order; a later one of the same name is left out here as it is there.
    """
    out: list[tuple[str, str, Path]] = []
    taken: set[str] = set()
    for r in rows:
        if r["scope"] == "project" or not r["enabled"]:
            continue
        md = Path(r["path"])
        if md.name != SKILL_FILE:
            continue
        name = r["skill"].split("/")[-1]
        if name in taken:
            continue
        taken.add(name)
        out.append((name, r["source"], md.parent.resolve()))
    return out


def plan(agent: str, skills: list[tuple[str, str, Path]], rows: list[dict]) -> Plan:
    """Compare one agent's dir with what pi loads (`skills`, `rows`: fresh from collect_rows)."""
    a = AGENT_SKILLS.get(agent)
    if a is None:
        die(f"unknown agent: {agent} (known: {', '.join(sorted(AGENT_SKILLS))})")
    # A link to any of these is a skillbert share, whatever pi loads today.
    pi_folders = {
        Path(r["path"]).parent.resolve()
        for r in rows
        if r["scope"] != "project" and Path(r["path"]).name == SKILL_FILE
    }
    p = Plan(agent)
    wanted: dict[str, Path] = {}
    for name, source, folder in skills:
        if source in a.reads:
            p.native.append(name)
        else:
            wanted[name] = folder
    for name, folder in wanted.items():
        link = a.dir / name
        if link.is_symlink():
            target = link.resolve()
            if target == folder:
                p.shared.append(name)
            elif target in pi_folders or not link.exists():
                p.moved.append((name, folder))
            else:
                p.foreign.append(name)
        elif link.exists():
            p.foreign.append(name)
        else:
            p.add.append((name, folder))
    if a.dir.is_dir():
        for child in sorted(a.dir.iterdir()):
            if child.name not in wanted and child.is_symlink() and child.resolve() in pi_folders:
                p.drop.append(child.name)
    return p


def _tilde(path: Path) -> str:
    """The path with the home folder written as `~`."""
    text = str(path)
    home = str(HOME)
    return "~" + text[len(home):] if text == home or text.startswith(home + "/") else text


def report(p: Plan, dry_run: bool) -> None:
    """Say what sync does (or, dry, would do) for one agent."""
    print(f"[{p.agent}] {_tilde(AGENT_SKILLS[p.agent].dir)}{'  (dry run)' if dry_run else ''}")
    for name, folder in p.add:
        print(f"  + {name} → {_tilde(folder)}")
    for name, folder in p.moved:
        print(f"  → {name} → {_tilde(folder)}  (the skill changed folder, or the link broke)")
    for name in p.drop:
        print(f"  - {name}  (pi no longer loads it)")
    for name in p.shared:
        print(f"  = {name}")
    for name in p.foreign:
        print(f"  ! {name}  (there already, not a skillbert share — left alone)")
    if not p.todo:
        print(f"  up to date: {len(p.shared)} shared, {len(p.native)} read natively")


def sync(agent: str | None, dry_run: bool) -> None:
    """Bring every registered agent (or one) in line with what pi loads."""
    rows = collect_rows()
    skills = pi_user_skills(rows)
    for a in [agent] if agent else sorted(AGENT_SKILLS):
        p = plan(a, skills, rows)
        report(p, dry_run)
        if dry_run:
            continue
        d = AGENT_SKILLS[a].dir
        if p.add or p.moved:
            d.mkdir(parents=True, exist_ok=True)
        for name, _folder in p.moved:
            (d / name).unlink()
        for name, folder in [*p.add, *p.moved]:
            (d / name).symlink_to(folder)
        for name in p.drop:
            (d / name).unlink()


def agents() -> None:
    """One line per registered agent: its dir, how much of pi's user-scope skills it reaches, what sync would do."""
    rows = collect_rows()
    skills = pi_user_skills(rows)
    print(f"pi loads {len(skills)} user-scope skill(s)")
    print(f"{'agent':<13} {'personal skills dir':<36} {'reaches':>7}  sync")
    for a in sorted(AGENT_SKILLS):
        p = plan(a, skills, rows)
        total = len(p.native) + len(p.shared) + len(p.add) + len(p.moved) + len(p.foreign)
        reached = total - len(p.add) - len(p.moved)
        changes = [s for s in (f"+{len(p.add) + len(p.moved)}" if p.add or p.moved else "",
                               f"-{len(p.drop)}" if p.drop else "") if s]
        todo = " ".join(changes) if changes else "up to date"
        extra = f"   ! {len(p.foreign)} left alone" if p.foreign else ""
        print(f"{a:<13} {_tilde(AGENT_SKILLS[a].dir):<36} {reached:>3}/{total:<3}  {todo}{extra}")
    print("reaches = of pi's user-scope skills: read natively + shared + already there under that name")
