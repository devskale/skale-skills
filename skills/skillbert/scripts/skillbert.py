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
from skillbert_lib.core import DEFAULT_SHARE_AGENT, die, info
from skillbert_lib.doctor import cmd_audit, cmd_doctor
from skillbert_lib.groups import named_groups, tick_counters
from skillbert_lib.parking import cmd_park
from skillbert_lib.recommend import cmd_recommend
from skillbert_lib.share import cmd_share, cmd_shares, cmd_unshare
from skillbert_lib.sources import cmd_source_register, cmd_sources, cmd_update

USAGE = """usage: skillbert <command> [args]

  list [--json]                     all skills with state + token estimate
  enable <name> [--project]         skill on (name may be group/name)
  disable <name> [--project]        skill off
  why <name>                        why is this skill on/off/manual
  groups                            physical + named groups overview
  group add <name> <member...>      named group (members: skills or @group)
  group remove <name>               delete named group
  group enable|disable <name>      whole group on/off (one tree-glob)
    [--uses N]                      timed: auto-off after N days
  trial install <path> [--days N]   sandbox a skill, auto-removed at 0
  trial keep <name>                 promote trial → permanent
  rank                              usage ranking
  share <name>                     expose a skill/group to Claude Code (symlink)
  unshare <name>                   remove the share (symlink only)
  shares                           list Claude Code shares
  doctor                            sanity: stale, duplicates, budget
  audit                             one-page management summary
"""


def main(argv: list[str]) -> None:
    args = [a for a in argv if a not in ("--json",)]
    json_out = "--json" in argv
    if not args:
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
    elif cmd == "enable" and rest:
        cmd_enable(rest[0], "--project" in rest)
    elif cmd == "disable" and rest:
        cmd_disable(rest[0], "--project" in rest)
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
                    uses = int(rest[i + 1])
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
                    days = int(rest[i + 1])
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
    elif cmd == "doctor":
        cmd_doctor()
    elif cmd == "audit":
        cmd_audit()
    else:
        print(USAGE, end="")
        sys.exit(2)


if __name__ == "__main__":
    main(sys.argv[1:])
