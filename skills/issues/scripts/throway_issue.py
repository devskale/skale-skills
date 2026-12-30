#!/usr/bin/env python3
"""Share ONE issue as a read-only page on throway and fetch its comments.

Unlike a shared board this is a one-way copy: `publish` uploads the issue text
(without frontmatter) to `<slug>-issue-<random id>`, visitors can comment but
not edit, `comments` brings their comments back. The write token stays in the
machine-local state dir, so only this machine can update or revoke the page.

Stdlib only, Python 3.9+. Called by the `issues` launcher, not by hand.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import secrets
import sys
import urllib.parse
from pathlib import Path
from typing import Optional

from throway_sync import Remote, SyncError, note, write_atomic

KEY_RE = re.compile(r"^[a-z0-9-]{1,14}-issue-[0-9a-f]{10}$")
MARKER = "<!-- throway:{} -->"


def new_key(slug: str) -> str:
    """Folder name with an unguessable id; it is the only read protection."""
    head = re.sub(r"[^a-z0-9]+", "-", slug.lower())[:14].strip("-") or "x"
    return f"{head}-issue-{secrets.token_hex(5)}"


def key_of(url: str, base: str) -> Optional[str]:
    """Folder name of a link we made ourselves, else None (issue text is untrusted)."""
    prefix = base.rstrip("/") + "/d/"
    key = url[len(prefix):].split("/", 1)[0] if url.startswith(prefix) else ""
    return key if KEY_RE.match(key) else None


def page(slug: str, text: str) -> bytes:
    """Issue text for readers: title instead of frontmatter."""
    m = re.match(r"---\n.*?\n---\n", text, re.S)
    return f"# {slug}\n\n{text[m.end():].lstrip() if m else text}".encode("utf-8")


def token_file(state_dir: Path, key: str) -> Path:
    """Where the write token of one page is kept."""
    return state_dir / "throway-issue" / f"{key}.token"


def publish(args: argparse.Namespace) -> str:
    """Create the page, or refresh it when this machine made it; return its URL."""
    data = page(args.slug, args.file.read_text("utf-8"))
    name = f"{args.slug}.md"
    old = key_of(args.url, args.base)
    if old and not token_file(args.state_dir, old).exists():
        probe = Remote(args.base, old, "")
        if probe.request("GET", probe.url)[0] == 200:
            raise SyncError(f"already shared from another machine: {args.url} — update or remove it there")
    if old and token_file(args.state_dir, old).exists():
        remote = Remote(args.base, old, token_file(args.state_dir, old).read_text("ascii").strip())
        code, _, _ = remote.request("GET", remote.url)
        if code == 200:
            remote.put_raw(name, data)
            return f"{remote.url}/{urllib.parse.quote(name)}"
        if code not in (404, 410):
            remote.fail(code, "share")
    remote = Remote(args.base, new_key(args.slug), "")
    query = urllib.parse.urlencode({"dir": "1", "name": remote.key, "ttl": args.ttl, "write": "1", "comments": "1"})
    token = remote.post(f"{remote.base}/?{query}", {name: data}).get("write_token")
    if not token:
        raise SyncError(f"{remote.url} was created without write protection — not used")
    write_atomic(token_file(args.state_dir, remote.key), token.encode("ascii"))
    os.chmod(token_file(args.state_dir, remote.key), 0o600)
    return f"{remote.url}/{urllib.parse.quote(name)}"


def comments(args: argparse.Namespace) -> str:
    """Return comments not yet in the issue, formatted, NUL-separated."""
    key = key_of(args.url, args.base)
    if not key:
        raise SyncError(f"not one of our issue links: {args.url!r}")
    remote = Remote(args.base, key, "")
    code, body, _ = remote.request("GET", remote.url + "/comments")
    if code in (404, 410):
        return "EXPIRED"
    if code != 200:
        remote.fail(code, "pull")
    have = args.file.read_text("utf-8")
    out = []
    try:
        for c in json.loads(body)["comments"]:
            marker = MARKER.format(re.sub(r"[^A-Za-z0-9_-]", "", str(c["id"])))
            if marker in have:
                continue
            author = " ".join(re.sub(r"[*()<>\x00-\x1f]", " ", str(c.get("author") or "anonymous")).split())
            text = str(c["text"]).replace("\x00", "").replace("<!--", "&lt;!--").replace("\r", "").strip()
            date = str(c.get("created_at") or c.get("created") or "")[:10]
            out.append(f"- **{date} ({author}, via link):** " + text.replace("\n", "\n  ") + f" {marker}")
    except (ValueError, KeyError, TypeError) as e:
        raise SyncError(f"unreadable comments from {remote.url}: {e}") from e
    return "".join(e + "\0" for e in out)


def revoke(args: argparse.Namespace) -> str:
    """Delete the page."""
    key = key_of(args.url, args.base)
    if not key:
        raise SyncError(f"not one of our issue links: {args.url!r}")
    tf = token_file(args.state_dir, key)
    if not tf.exists():
        raise SyncError("this page was shared from another machine — revoke it there, or let it expire")
    remote = Remote(args.base, key, tf.read_text("ascii").strip())
    code, _, _ = remote.request("DELETE", remote.url)
    if code not in (200, 204, 404, 410):
        remote.fail(code, "revoke")
    tf.unlink()
    return "revoked"


def main() -> int:
    """CLI entry point; prints the result, notices go to stderr."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("publish", "comments", "revoke"))
    ap.add_argument("--base", required=True)
    ap.add_argument("--file", type=Path, required=True)
    ap.add_argument("--slug", required=True)
    ap.add_argument("--url", default="")
    ap.add_argument("--state-dir", type=Path, required=True)
    ap.add_argument("--ttl", default="7d")
    args = ap.parse_args()
    try:
        sys.stdout.write({"publish": publish, "comments": comments, "revoke": revoke}[args.mode](args))
        return 0
    except (SyncError, OSError) as e:
        note(f"{args.slug}: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
