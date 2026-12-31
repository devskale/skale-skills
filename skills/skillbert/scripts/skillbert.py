#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""skillbert — pi skill manager CLI. Thin dispatcher; logic lives in skillbert_lib/."""
from __future__ import annotations

import sys

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))

from skillbert_lib.cleanup import cmd_cleanup
from skillbert_lib.commands import (
    cmd_disable,
    cmd_enable,
    cmd_group,
    cmd_groups,
    cmd_list,
    cmd_named_enable,
    cmd_named_group,
    cmd_named_remove,
    cmd_rank,
    cmd_trial,
    cmd_trial_keep,
    cmd_why,
    track_usage,
)
from skillbert_lib.core import DEFAULT_SHARE_AGENT, die, info, positive_int
from skillbert_lib.doctor import cmd_audit, cmd_doctor
from skillbert_lib.groups import named_groups, tick_counters
from skillbert_lib.parking import cmd_park
from skillbert_lib.recommend import cmd_recommend
from skillbert_lib.share import cmd_share, cmd_shares, cmd_unshare
from skillbert_lib.sources import cmd_install, cmd_source_register, cmd_sources, cmd_update
from skillbert_lib.sync import agents as cmd_agents, sync as cmd_sync

USAGE = """usage: skillbert <command> [args]

  list [--json]                     all skills with state + token estimate
  enable <name> [--project|--package]   skill on (name may be group/name)
  disable <name> [--project|--package]  skill off
  why <name>                        why is this skill on/off/manual
  groups                            physical + named groups overview
  group add <name> <member...>      named group (members: skills or @group)
  group remove <name>               delete named group
  group enable|disable <name>      whole group on/off
    [--uses N]                      timed: auto-off after N days
  trial install <path> [--days N]   sandbox a skill, auto-removed at 0
  trial keep <name>                 promote trial → permanent
  install <owner/repo> [--skill s]   adopt a third-party skill: npx skills add -g → ~/.agents/skills
    [--agent a] [--list]            list only shows what the repository offers
  rank                              usage ranking
  share <name> [--agent a]         expose a skill/group to another agent (symlink; default
                                   claude-code; also codex, cursor, copilot, pi-roam, agy, z-code)
  unshare <name> [--agent a]       remove the share (symlink only)
  shares [--agent a]               list shares (every agent without a)
  sync [[--agent a] [--dry-run]]  every agent (or one) gets every skill pi loads that it can't
                                   already see; shares of skills pi no longer loads go
  agents                           who reaches what of pi's skills, and what sync would do
  doctor                            sanity: stale, duplicates, budget
  audit                             one-page management summary
  sources                           per-skill update path (package / upstream / local)
  update <name>                     update via the right path (pi update / npx skills)
  source-register <name> <url>      register an upstream for a skill/group
  cleanup [--apply]                 sweep: dangling symlinks, stale patterns, empty dirs
"""


def _flag_value(args: list[str], flag: str) -> str | None:
    """Value after `flag` in args, or None when the flag is absent or last."""
    if flag in args and args.index(flag) + 1 < len(args):
        return args[args.index(flag) + 1]
    return None


def main(argv: list[str]) -> None:
    args = [a for a in argv if a not in ("--json",)]
    json_out = "--json" in argv
    if not args:
        print(USAGE, end="")
        return
    if args[0] in ("--help", "-h", "help"):
        print(USAGE, end="")
        return
    cmd, rest = args[0], args[1:]
    agent = DEFAULT_SHARE_AGENT
    for i, a in enumerate(rest):
        if a == "--agent" and i + 1 < len(rest):
            agent = rest[i + 1]
    for n in tick_counters():
        info(n)
    if cmd == "list":
        cmd_list(json_out)
    elif cmd in ("enable", "disable") and rest:
        names = [a for a in rest if not a.startswith("--")]
        unknown = [a for a in rest if a.startswith("--") and a not in ("--project", "--package")]
        if len(names) != 1 or unknown or ("--project" in rest and "--package" in rest):
            die(f"usage: {cmd} <name> [--project | --package]")
        scope = "project" if "--project" in rest else "package" if "--package" in rest else None
        (cmd_enable if cmd == "enable" else cmd_disable)(names[0], scope)
    elif cmd == "why" and rest:
        track_usage(rest[0])
        cmd_why(rest[0])
    elif cmd == "groups":
        cmd_groups()
    elif cmd == "group" and rest:
        if rest[0] == "add" and len(rest) >= 3:
            cmd_named_group(rest[1], rest[2:])
        elif rest[0] == "remove" and len(rest) >= 2:
            cmd_named_remove(rest[1])
        elif rest[0] in ("enable", "disable") and len(rest) >= 2:
            uses = None
            for i, a in enumerate(rest):
                if a == "--uses" and i + 1 < len(rest):
                    uses = positive_int(rest[i + 1], "--uses")
            name = rest[1]
            if name in named_groups():
                cmd_named_enable(name, rest[0] == "enable", uses)
            else:
                cmd_group(name, rest[0] == "enable", "--project" in rest, uses)
        else:
            die("usage: group add <name> <member...> | group remove <name> | group enable|disable <name> [--uses N]")
    elif cmd == "trial" and rest:
        if rest[0] == "install" and len(rest) >= 2:
            days = 1
            for i, a in enumerate(rest):
                if a == "--days" and i + 1 < len(rest):
                    days = positive_int(rest[i + 1], "--days")
            cmd_trial(rest[1], days)
        elif rest[0] == "keep" and len(rest) >= 2:
            cmd_trial_keep(rest[1])
        else:
            die("usage: trial install <path> [--days N] | trial keep <name>")
    elif cmd == "cleanup":
        cmd_cleanup("--apply" in rest)
    elif cmd == "park" and rest:
        cmd_park(["park", *rest])
    elif cmd == "unpark" and rest:
        cmd_park(["unpark", *rest])
    elif cmd == "parking":
        cmd_park(["parking"])
    elif cmd == "sources":
        cmd_sources()
    elif cmd == "update" and rest:
        cmd_update(rest[0])
    elif cmd == "source-register" and len(rest) >= 2:
        cmd_source_register(rest[0], rest[1])
    elif cmd == "install" and rest:
        cmd_install(rest[0], _flag_value(rest, "--skill"), _flag_value(rest, "--agent"),
                    "--list" in rest)
    elif cmd == "recommend":
        cmd_recommend(rest)
    elif cmd == "rank":
        cmd_rank()
    elif cmd == "share" and rest:
        cmd_share(rest[0], agent)
    elif cmd == "unshare" and rest:
        cmd_unshare(rest[0], agent)
    elif cmd == "shares":
        cmd_shares(agent if any(a == "--agent" for a in rest) else None)
    elif cmd == "sync":
        cmd_sync(agent if any(a == "--agent" for a in rest) else None, "--dry-run" in rest)
    elif cmd == "agents":
        cmd_agents()
    elif cmd == "doctor":
        cmd_doctor()
    elif cmd == "audit":
        cmd_audit()
    else:
        print(USAGE, end="")
        sys.exit(2)


if __name__ == "__main__":
    main(sys.argv[1:])
