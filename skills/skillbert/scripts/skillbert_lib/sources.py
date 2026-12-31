"""skillbert sources & update router: per-skill update paths, upstream install."""
from __future__ import annotations

import re
import sys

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
    from .discovery import scan_packages, scan_skill_sources
    # package skill?
    for pkg in scan_packages(load_settings(USER_SETTINGS)):
        if name in pkg["skills"]:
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
    from .discovery import discover_groups, scan_packages, scan_skill_sources
    seen: list[str] = []
    for _l, base, _sp in scan_skill_sources():
        for g in discover_groups(base):
            if g not in seen:
                seen.append(g)
        sd = base / "skills"
        if sd.is_dir():
            for child in sorted(sd.iterdir()):
                if child.is_dir() and not child.name.startswith(".") and child.name not in seen:
                    seen.append(child.name)
    for pkg in scan_packages(load_settings(USER_SETTINGS)):
        seen += [name for name in pkg["skills"] if name not in seen]
    print(f"{'NAME':<28} {'SOURCE':<9} UPDATE")
    for name in seen:
        i = skill_source_info(name)
        print(f"{name:<28} {i['source']:<9} {i['update']}")


def cmd_update(name: str) -> None:
    """Update one skill/group via its update path (see skill_source_info). Exits 1 on failure."""
    import subprocess

    def run(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(cmd, capture_output=True, text=True, check=False)
        except FileNotFoundError:
            die(f"{cmd[0]} not found on PATH")
            raise  # unreachable: die() exits
    info = skill_source_info(name)
    src = info["source"]
    if src == "package":
        print("updating package (all package skills): pi update --extensions")
        r = run(["pi", "update", "--extensions"])
        print(((r.stdout or "") + (r.stderr or "")).strip() or "(no output)")
        if r.returncode != 0:
            die(f"pi update --extensions failed (exit {r.returncode})")
        return
    if src == "upstream":
        url = info["detail"]
        print(f"updating {name} from {url} via npx skills")
        r = run(["npx", "-y", "skills@latest", "update", name])
        out = (r.stdout or "") + (r.stderr or "")
        print(out.strip() or "(no output)")
        # npx skills exits 0 even when it finds nothing — detect the no-op case
        if r.returncode != 0 or "No installed skills found" in out or not out.strip():
            print("hint: npx skills update found nothing — the group was moved from its install layout;")
            print(f"      fresh install instead:  npx skills add {url}")
            print(f"      then re-group:           skillbert group enable {name}")
            die(f"{name} was not updated")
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


_ANSI = re.compile(r"\x1b\[[0-9;?]*[A-Za-z]")
# clack puts "<symbol>  " (bar, or a figure for step/warn/info) before every log
# line when its guide is on, nothing when it is off.
_GUIDE = re.compile(r"^[│◇●◆▲✖]  ")
_LABEL = re.compile(r"^ {2}(\S+)")


def _listed_skill_names(listing: str) -> set[str]:
    """Skill names in the output of ``skills add <repo> -l``.

    Upstream prints one label per skill as a log line whose message starts with
    two spaces, and the description with four (vercel-labs/skills,
    ``src/commands/add/output.ts`` ``showSkillList``; the label is the bare skill
    name, ``getSkillDisplayName``). Both facts read from source on 2026-12-15 —
    this is a derived format, not a guess.

    Args:
        listing: stdout + stderr of the ``-l`` call.

    Returns:
        The names. Empty when no label line exists at all (format changed, or the
        repo lists nothing) — callers must treat that as "unknown", not "no skills".
    """
    names: set[str] = set()
    for raw in listing.splitlines():
        match = _LABEL.match(_GUIDE.sub("", _ANSI.sub("", raw)))
        if match:
            names.add(match.group(1))
    return names


def _skill_digests(names: set[str]) -> dict[str, str]:
    """sha256 of each named skill's SKILL.md under ~/.agents/skills ("" when absent)."""
    import hashlib
    out: dict[str, str] = {}
    for name in sorted(names):
        p = USER_AGENTS_SKILLS / name / "SKILL.md"
        try:
            out[name] = hashlib.sha256(p.read_bytes()).hexdigest()
        except OSError:
            out[name] = ""
    return out


def _install_selection(source: str, names: set[str], skill: str | None,
                       existing: set[str], ups: dict) -> tuple[set[str], set[str], list[str] | None]:
    """Decide what an install may touch, before npx writes anything.

    ``npx skills add`` wipes and recreates an existing ``~/.agents/skills/<name>``
    with no backup and no prompt (upstream ``cleanAndCreateDirectory``), so every
    name it would write must be known first.

    Args:
        source: Normalized ``owner/repo``.
        names: Skills the repo lists (already filtered by the user's ``--skill``).
        skill: The user's ``--skill`` filter, if any.
        existing: Skill dirs present under ~/.agents/skills.
        ups: Registered upstreams (name → source) from state.json.

    Returns:
        (same, todo, select): ``same`` = colliding names that this exact upstream
        installed (nothing to do for them), ``todo`` = names to install, and
        ``select`` = the ``-s`` list npx must get, or None to leave selection to npx.
    """
    same = {n for n in names if n in existing and normalize_source(ups.get(n, "")) == source}
    todo = names - same
    if not same:
        return same, todo, ([skill] if skill else None)
    return same, todo, sorted(todo) if todo else None


def cmd_install(source: str, skill: str | None = None, agents: str | None = None,
                list_only: bool = False) -> None:
    """Install a third-party skill from upstream and register the upstream.

    The adoption step of the playgrounding regime: trying happens in the ephemeral
    testbed, this is the explicit user decision after a verdict — run it only when
    the user asked for it by name. New skills land in ~/.agents/skills/<name> as
    ordinary user:.agents skills that every skillbert command manages; the
    upstream goes into state.json so ``skillbert update <name>`` works.

    Two things this function owes the user, both verified against the upstream
    source on 2026-12-15 (vercel-labs/skills):

    - ``npx skills add`` WIPES an existing ``~/.agents/skills/<name>`` — no
      backup, no prompt. So the repo is listed first (``-l``) and a name that is
      already present from anywhere else is a refusal, not a "already installed".
      An unreadable listing is a refusal too: never install blind.
    - Its security audit is advisory. It runs for public GitHub repos and prints
      "Security Risk Assessments", but ``-y`` skips the only gate
      (``confirmProceed`` returns at once) — a flagged skill installs with a
      warning. That is said out loud after every install instead of "audit on".

    Args:
        source: Repository to install from — `owner/repo`, an https URL or a `git@` URL.
        skill: Optional `-s` restriction (skill name or glob) for `npx skills add`.
        agents: Optional `-a` agents to link the skill for (default: npx's detection).
        list_only: Only list the repository's skills (`-l`); install nothing.

    Returns:
        None. Exits 1 through `die` when npx is missing or fails, the listing is
        unreadable, an existing skill would be overwritten, or nothing new was
        installed.
    """
    import subprocess
    from fnmatch import fnmatchcase
    source = normalize_source(source)
    base = ["npx", "-y", "skills@latest", "add", source]

    def run_npx(args: list[str]) -> subprocess.CompletedProcess[str]:
        try:
            return subprocess.run(args, capture_output=True, text=True, check=False)
        except FileNotFoundError:
            die("npx not found — install Node, or `skillbert trial install <path>` with a local clone")
            raise  # unreachable: die() exits

    def output_of(r: subprocess.CompletedProcess[str]) -> str:
        return ((r.stdout or "") + (r.stderr or "")).strip()

    if list_only:
        r = run_npx(base + ["-l"])
        print(output_of(r) or "(no output)")
        if r.returncode != 0:
            die(f"npx skills add {source} -l failed (exit {r.returncode})")
        return

    # ── pre-flight: what would npx write? ──
    r = run_npx(base + ["-l"])
    if r.returncode != 0:
        print(output_of(r) or "(no output)")
        die(f"npx skills add {source} -l failed (exit {r.returncode})")
    listed = _listed_skill_names(output_of(r))
    if not listed:
        print(output_of(r) or "(no output)")
        die(f"cannot read the skill list of {source} (no label line in `skills add -l`) — "
            "refusing to install blind: `npx skills add` overwrites existing skills without backup")
    names = {n for n in listed if not skill or fnmatchcase(n, skill)}

    existing = _agents_skill_names()
    state = load_state()
    ups = state.setdefault("upstreams", {})
    same, todo, select = _install_selection(source, names, skill, existing, ups)
    foreign = sorted(n for n in names if n in existing and n not in same)
    if foreign:
        die(f"refusing: would overwrite existing skill(s) {', '.join(foreign)} in {USER_AGENTS_SKILLS} — "
            f"`npx skills add` wipes that directory with no backup, and they are not from {source}. "
            f"Pick others with --skill, or move the existing one away first")
    if names and not todo:
        print(f"already installed: {', '.join(sorted(same))} (upstream {source}) — nothing to do")
        return

    cmd = base + ["-g", "-y"]
    if select:
        cmd += ["-s", *select]
    if agents:
        cmd += ["-a", agents]
    before = _agents_skill_names()
    before_digests = _skill_digests(before)
    r = run_npx(cmd)
    out = output_of(r)
    print(out or "(no output)")
    if r.returncode != 0:
        die(f"npx skills add {source} failed (exit {r.returncode})")

    # ── ground truth after the write: nothing that was there may have changed ──
    after = _agents_skill_names()
    after_digests = _skill_digests(after)
    wiped = sorted(n for n in before if after_digests.get(n) != before_digests[n])
    if wiped:
        die(f"overwrote existing skill(s) {', '.join(wiped)} — the collision check missed them "
            "(listing and install of `npx skills add` disagree?)")
    new = sorted(after - before)
    for name in new:
        ups[name] = source
    save_state(state)
    if not new:
        die(f"npx skills add {source} installed nothing — see `skillbert install {source} --list`")
    print(f"installed: {', '.join(new)} → {USER_AGENTS_SKILLS}  (upstream registered: {source})")
    print("skillbert: note — `skills` runs its security audit for public repos but it is advisory "
          "there: a flagged skill installs with a warning. Read the 'Security Risk Assessments' "
          "lines above before `skillbert enable`.", file=sys.stderr)
    print("next: skillbert disable <name> for a slim default · skillbert share <name> [agent]"
          " · watchlist status → adopted")
    print("restart pi (or /reload) to apply")


