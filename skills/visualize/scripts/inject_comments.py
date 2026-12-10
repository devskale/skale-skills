#!/usr/bin/env python3
"""Make a page commentable — add the throway comment client, exactly once.

usage: inject_comments.py <in.html> <out.html>        (in and out may be the same file)

The client is a module of the store (throway >= 1.69.0, ``/help/comments``): one
``<script>`` tag before the last ``</body>`` is the whole feature. The tag is
store-relative (``../../assets/comments.js`` from ``/d/<key>/<file>``), so it
resolves on every deployment and prefix; opened locally it simply loads nothing.
Idempotent: a page that already carries the marker is written through unchanged,
so ``share --update --comments`` never stacks a second tag.

A page without any ``[data-cmt]`` block still works — the client derives stable
ids from the page itself — but that is reported on stderr, because hand-set
``data-cmt`` ids are what keeps comments pinned when you rebuild the page.

Exit codes:
    0   injected, or already present
    1   page unreadable or unwritable
    2   usage
"""
from __future__ import annotations

import sys
from pathlib import Path

MARKER = "<!-- visualize:comments v1 -->"
TAG = '<script src="../../assets/comments.js" defer></script>'


def build_block() -> str:
    """Return the marker + the one script tag, ready to drop before ``</body>``."""
    return f"{MARKER}\n{TAG}\n"


def insert_point(html: str) -> int:
    """Return the byte offset (in characters) at which the block belongs.

    Before the last ``</body>``; without one before the last ``</html>``;
    otherwise at the very end (a fragment has no closing tag to anchor on).

    Args:
        html: The page source.
    """
    low = html.lower()
    pos = low.rfind("</body>")
    if pos < 0:
        pos = low.rfind("</html>")
    if pos < 0:
        pos = len(html)
    return pos


def inject(html: str, block: str) -> tuple[str, bool]:
    """Return ``(page, injected)`` — the page with the block, or unchanged.

    Args:
        html: The page source.
        block: The marker + tag from :func:`build_block`.
    """
    if MARKER in html:
        return html, False
    pos = insert_point(html)
    prefix = "" if pos == 0 or html[pos - 1] in "\n\r" else "\n"
    return html[:pos] + prefix + block + html[pos:], True


def main(argv: list[str]) -> int:
    """CLI entry: read, inject, write; report on stderr.

    Args:
        argv: ``[<in.html>, <out.html>]``.
    """
    if len(argv) != 2:
        print(__doc__, file=sys.stderr)
        return 2
    src, dst = Path(argv[0]), Path(argv[1])
    try:
        html = src.read_text(encoding="utf-8", errors="surrogateescape")
    except OSError as err:
        print(f"inject_comments: cannot read the page: {err}", file=sys.stderr)
        return 1

    block = build_block()
    out, injected = inject(html, block)

    try:
        dst.write_text(out, encoding="utf-8", errors="surrogateescape")
    except OSError as err:
        print(f"inject_comments: cannot write the page: {err}", file=sys.stderr)
        return 1

    name = src.name
    if not injected:
        print(f"inject_comments: {name} already carries the comment layer — unchanged", file=sys.stderr)
    elif "data-cmt" not in html:
        print(
            f"inject_comments: {name} has no [data-cmt] block — the client derives ids "
            "from the page; set stable data-cmt ids for pins that survive a rebuild",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
