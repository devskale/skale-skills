"""skillbert patterns: pi's skills[] entries, matched the way pi matches them.

Mirrors pi's package-manager.js (matchesAnyPattern, matchesAnyExactPattern; read on 1.12.0):
`!` and plain entries are globs over the file, its folder and the folder's bare name; `+` and
`-` are exact paths. tests/skillbert compares the outcome with a real pi.
"""
from __future__ import annotations

import os
import re
from functools import lru_cache
from pathlib import Path

SKILL_FILE = "SKILL.md"


def body(entry: str) -> str:
    """The entry without its `!`/`+`/`-` prefix."""
    return entry[1:] if entry[:1] in ("+", "-", "!") else entry


def is_override(entry: str) -> bool:
    return entry[:1] in ("+", "-", "!")


def is_wildcard(entry: str) -> bool:
    """A glob beyond the plain tree form `<path>/**`."""
    return any(c in body(entry).removesuffix("/**") for c in "*?[{")


def _expand_braces(pattern: str) -> list[str]:
    m = re.search(r"\{([^{}]*,[^{}]*)\}", pattern)
    if not m:
        return [pattern]
    return [p for alt in m.group(1).split(",")
            for p in _expand_braces(pattern[:m.start()] + alt + pattern[m.end():])]


def _segment(seg: str) -> str:
    """One path segment as a regex. A wildcard never matches a leading dot."""
    out, i = "", 0
    while i < len(seg):
        c = seg[i]
        end = seg.find("]", i + 2) if c == "[" else -1
        if c == "*":
            out += "[^/]*"
        elif c == "?":
            out += "[^/]"
        elif end > 0:
            inner = seg[i + 1:end].replace("\\", "\\\\").replace("[", "\\[")
            out += "[" + ("^" + inner[1:] if inner[0] in "!^" else inner) + "]"
            i = end
        else:
            out += re.escape(c)
        i += 1
    return ("(?=[^/])(?!\\.)" if seg[:1] in ("*", "?", "[") else "") + out


@lru_cache(maxsize=512)
def _regex(pattern: str) -> re.Pattern[str]:
    alts = []
    for p in _expand_braces(pattern):
        segs = p.split("/")
        out = ""
        for i, seg in enumerate(segs):
            last = i == len(segs) - 1
            if seg == "**":
                out += r"(?!\.)[^/]+(?:/(?!\.)[^/]+)*" if last else r"(?:(?!\.)[^/]+/)*"
            else:
                out += _segment(seg) + ("" if last else "/")
        alts.append(out)
    return re.compile("(?:" + "|".join(alts) + r")\Z")


def _normal(pattern: str) -> str:
    return os.path.expanduser(pattern.removeprefix("./"))


def covers(entry: str, md: Path, base: Path) -> bool:
    """Whether a skills[] entry addresses the skill file `md` found under baseDir `base`."""
    pattern = _normal(body(entry))
    rel = os.path.relpath(md, base).replace(os.sep, "/")
    names = [rel, str(md)]
    if md.name == SKILL_FILE:
        names += [os.path.dirname(rel), str(md.parent)]
    if entry[:1] in ("+", "-"):
        return pattern in names
    names.append(md.name)
    if md.name == SKILL_FILE:
        names.append(md.parent.name)
    try:
        rx = _regex(pattern)
    except re.error:
        return pattern in names
    return any(rx.match(n) for n in names)


def own_forms(key: str) -> set[str]:
    """Every way to write exactly this skill or group (`name` or `group/name`)."""
    return {f"skills/{key}", f"skills/{key}/", f"skills/{key}/**", f"skills/{key}/{SKILL_FILE}"}


def without_own(entries: list[str], key: str) -> list[str]:
    """The override entries that do not address exactly `key`; plain entries stay."""
    forms = own_forms(key)
    return [e for e in entries if not (is_override(e) and _normal(body(e)) in forms)]
