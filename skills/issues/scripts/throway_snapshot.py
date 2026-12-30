#!/usr/bin/env python3
"""Sync the whole works root (all projects) with one `work.zip` on throway.

For own machines without Syncthing. Works like throway_sync: the last agreed
snapshot is the base of a three-way merge, so two machines can both work and
nobody's changes are dropped. throway cannot replace a zip conditionally, so
the remote is re-read right before the upload; a write in that instant loses.

Stdlib only, Python 3.9+. Called by the `issues` launcher, not by hand.
"""

from __future__ import annotations

import argparse
import fcntl
import io
import os
import re
import secrets
import sys
import time
import zipfile
from pathlib import Path, PurePosixPath
from typing import Optional

from throway_sync import (COLS, RETRIES, Files, Remote, RemoteChanged, SyncError, board_lock, merge, note,
                          write_atomic)

ISSUE_RE = re.compile(r"^(.+/issues|issues)/(%s)/([^/]+\.md)$" % "|".join(COLS))
SKIP = {".git", ".stfolder", ".stversions", ".DS_Store"}
MAX_UNPACKED = 500 * 1024 * 1024


def skipped(parts: tuple[str, ...]) -> bool:
    """Whether a path is housekeeping that must not travel."""
    return any(p in SKIP or p.startswith(".issues-") for p in parts)


def read_tree(root: Path) -> Files:
    """All regular files below root; links are skipped, they may point outside."""
    files: Files = {}
    for cur, dirs, names in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP]
        for name in names:
            p = Path(cur, name)
            rel = p.relative_to(root)
            if p.is_file() and not p.is_symlink() and not skipped(rel.parts):
                files[rel.as_posix()] = p.read_bytes()
    return files


def unpack(data: bytes) -> tuple[str, Files]:
    """Return (generation, files) of a snapshot; unsafe paths are refused."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as zf:
            if sum(i.file_size for i in zf.infolist()) > MAX_UNPACKED:
                raise SyncError(f"snapshot unpacks to more than {MAX_UNPACKED >> 20} MB — refused")
            files: Files = {}
            for info in zf.infolist():
                path = PurePosixPath(info.filename)
                if info.is_dir() or skipped(path.parts):
                    continue
                if path.is_absolute() or ".." in path.parts:
                    raise SyncError(f"snapshot contains an unsafe path: {info.filename!r}")
                files[path.as_posix()] = zf.read(info)
            return zf.comment.decode("ascii", "replace"), files
    except zipfile.BadZipFile as e:
        raise SyncError(f"snapshot is not a readable zip: {e}") from e


def pack(files: Files, generation: str) -> bytes:
    """Build the snapshot zip."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in sorted(files):
            zf.writestr(name, files[name])
        zf.comment = generation.encode("ascii")
    return buf.getvalue()


def merge_tree(local: Files, remote: Files, base: Files) -> tuple[Files, Files]:
    """Merge two trees; return (result, remote versions that lost a conflict)."""
    out: Files = {}
    lost: Files = {}
    boards: dict[str, tuple[Files, Files, Files]] = {}
    for i, side in enumerate((local, remote, base)):
        for path, data in side.items():
            m = ISSUE_RE.match(path)
            if m:
                boards.setdefault(m.group(1), ({}, {}, {}))[i][f"{m.group(2)}--{m.group(3)}"] = data
    for board, sides in boards.items():
        for name, data in merge(*sides).items():
            col, fname = name.split("--", 1)
            out[f"{board}/{col}/{fname}"] = data
    for path in sorted(set(local) | set(remote) | set(base)):
        if ISSUE_RE.match(path):
            continue
        lv, rv, bv = local.get(path), remote.get(path), base.get(path)
        value = lv if lv == rv or rv == bv else rv if lv == bv or lv is None else lv
        if value is not None:
            out[path] = value
        if None not in (lv, rv) and len({lv, rv, bv}) == 3:
            lost[path] = rv
            note(f"{path} was changed on both sides — kept the local one, the other is in throway-backup/")
    return out, lost


class Snapshot:
    """Local works root, remote zip and the last agreed state."""

    def __init__(self, root: Path, state_dir: Path, remote: Remote) -> None:
        self.root = root
        self.state_dir = state_dir
        self.remote = remote
        self.base_file = state_dir / "throway-base" / f"{remote.key}.zip"

    def fetch(self) -> Optional[bytes]:
        """Remote zip, or None when there is none."""
        code, body, _ = self.remote.get_file(self.remote.url + "/work.zip?download=1")
        if code in (404, 410):
            return None
        if code != 200:
            self.remote.fail(code, "pull")
        return body

    def merge_in(self, data: bytes) -> tuple[Files, str]:
        """Merge the remote zip into the works root; return (tree, generation)."""
        generation, remote = unpack(data)
        base: Files = {}
        if self.base_file.exists():
            base_generation, base = unpack(self.base_file.read_bytes())
            if base_generation != generation:
                base = {}       # re-created after expiry: absence is no deletion
        with board_lock(self.state_dir):
            local = read_tree(self.root)
            result, lost = merge_tree(local, remote, base)
            backup = self.state_dir / "throway-backup" / self.remote.key / time.strftime("%Y%m%d-%H%M%S")
            gone = set(local) - set(result)
            for path in sorted(gone):
                write_atomic(backup / path, local[path])
                (self.root / path).unlink()
            for path, other in lost.items():
                write_atomic(backup / "remote" / path, other)
            for path in sorted(result):
                if local.get(path) != result[path]:
                    write_atomic(self.root / path, result[path])
        write_atomic(self.base_file, data)
        return result, generation

    def run(self, push: bool) -> None:
        """Pull, and with push also upload the merged tree."""
        for _ in range(RETRIES):
            data = self.fetch()
            if data is None:
                if not push:
                    self.remote.fail(404, "pull")
                tree, generation = read_tree(self.root), secrets.token_hex(8)
            else:
                tree, generation = self.merge_in(data)
            if not push:
                return
            new = pack(tree, generation)
            if self.fetch() != data:
                continue
            self.remote.post(f"{self.remote.base}/?dir=1&name={self.remote.key}&ttl=7d", {"work.zip": new})
            write_atomic(self.base_file, new)
            return
        raise SyncError("the snapshot keeps changing right now — nothing lost, try again")


def main() -> int:
    """CLI entry point."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("pull", "push"))
    ap.add_argument("--base", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--root", type=Path, required=True)
    ap.add_argument("--state-dir", type=Path, required=True)
    args = ap.parse_args()
    remote = Remote(args.base, args.key, os.environ.get("ISSUES_SYNC_TOKEN", ""))
    snap = Snapshot(args.root, args.state_dir, remote)
    try:
        snap.base_file.parent.mkdir(parents=True, exist_ok=True)
        with open(snap.base_file.with_suffix(".lock"), "w", encoding="ascii") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            snap.run(args.mode == "push")
        print(f"  work  snapshot {args.mode}ed {'→' if args.mode == 'push' else '←'} {remote.url}")
        return 0
    except (SyncError, RemoteChanged, OSError) as e:
        note(f"could not {args.mode} work snapshot: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
