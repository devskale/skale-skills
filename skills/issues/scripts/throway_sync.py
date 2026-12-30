#!/usr/bin/env python3
"""Three-way sync between a local issues board and a named throway folder.

The remote folder holds `<col>--<slug>.md` files, a generated `BOARD.md` and an
`issues.json` manifest. A machine-local base (the state both sides last agreed
on) tells "deleted here" from "new over there", so nobody's work is dropped:

* one side changed  -> that side wins (including moves and deletions)
* both changed      -> frontmatter merges per key, the body keeps both versions
* edited vs deleted -> the edit survives
* files removed locally by a sync are copied to `<state>/throway-backup/` first

Stdlib only, Python 3.9+. Called by the `issues` launcher, not by hand.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import hashlib
import http.client
import io
import json
import os
import re
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path
from typing import Iterator, NoReturn, Optional

COLS = ("backlog", "active", "review", "archive", "cancelled")
ETAG_RE = re.compile(r"^[0-9a-f]{20}$")
LIVE = ("backlog--", "active--", "review--")
NAME_RE = re.compile(r"^(%s)--([^/\\\"\x00-\x1f]+)\.md$" % "|".join(COLS))
PROJECT_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9._-]*$")
FIELD_RE = re.compile(r"^([A-Za-z0-9_-]+):")
MANIFEST = "issues.json"
FORMAT = "issues-md-v1"
MAX_UNPACKED = 100 * 1024 * 1024
BATCH = 40
RETRIES = 5

Files = dict[str, bytes]
Entry = Optional[tuple[str, bytes]]


class SyncError(Exception):
    """A sync problem the user has to know about."""


class RemoteChanged(Exception):
    """The remote moved between merge and write; merge again."""


def note(msg: str) -> None:
    """Print a notice to stderr (stdout is reserved for the JSON result)."""
    print(f"  NOTE  {msg}", file=sys.stderr)


@contextlib.contextmanager
def board_lock(state_dir: Path) -> Iterator[None]:
    """Hold the machine-wide lock the launcher takes for every change (lock_board)."""
    lock = state_dir / "lock"
    state_dir.mkdir(parents=True, exist_ok=True)
    for attempt in range(300):
        try:
            lock.mkdir()
            break
        except FileExistsError:
            try:
                os.kill(int((lock / "pid").read_text("ascii")), 0)
            except (ProcessLookupError, ValueError, FileNotFoundError):
                if attempt % 20 == 19:      # owner died, or never got to write its pid
                    with contextlib.suppress(OSError):
                        stale = lock.with_name(f"lock.stale.{os.getpid()}")
                        lock.rename(stale)
                        shutil.rmtree(stale)
            except PermissionError:
                pass  # loud-ok: owner is alive under another user, keep waiting
            time.sleep(0.1)
    else:
        raise SyncError(f"board is locked by another process — if none is running, remove {lock}")
    try:
        (lock / "pid").write_text(str(os.getpid()), "ascii")
        yield
    finally:
        shutil.rmtree(lock, ignore_errors=True)


# ---- names ------------------------------------------------------------------

def valid_name(name: str) -> bool:
    """Whether a file name is safe to write locally and survives throway as is."""
    m = NAME_RE.match(name)
    return bool(m) and not m.group(2).startswith((".", "-")) and m.group(2) == m.group(2).strip()


def valid_project(name: object) -> bool:
    """Whether a (possibly remote-supplied) project name is a plain dir name."""
    return isinstance(name, str) and bool(PROJECT_RE.match(name)) and ".." not in name


# ---- HTTP -------------------------------------------------------------------

class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """Never follow redirects: the write token must not reach another host."""

    def redirect_request(self, *args: object, **kwargs: object) -> None:
        return None


class Remote:
    """A named throway folder."""

    def __init__(self, base: str, key: str, token: str) -> None:
        self.base = base.rstrip("/")
        self.key = key
        self.token = token
        self.url = f"{self.base}/d/{key}"
        self._opener = urllib.request.build_opener(_NoRedirect)

    def request(self, method: str, url: str, data: Optional[bytes] = None,
                headers: Optional[dict[str, str]] = None) -> tuple[int, bytes, str]:
        """Send one request; return (status, body, etag). HTTP errors do not raise."""
        req = urllib.request.Request(url, data=data, method=method)
        req.add_header("User-Agent", "curl/issues")
        if self.token and method != "GET":
            req.add_header("X-Throway-Write", self.token)
        for k, v in (headers or {}).items():
            req.add_header(k, v)
        try:
            with self._opener.open(req, timeout=60) as r:
                return r.status, r.read(), r.headers.get("ETag", "")
        except urllib.error.HTTPError as e:
            with e:
                return e.code, e.read(), ""
        except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
            raise SyncError(f"transport error reaching {url} (offline? DNS?): {e}") from e

    def get_file(self, url: str) -> tuple[int, bytes, str]:
        """GET one file whose body matches its ETag (the first 20 hex of its sha256).

        throway rewrites files in place: a read in that instant can deliver an
        empty or cut body together with the ETag of the new content.
        """
        for _ in range(RETRIES):
            code, body, etag = self.request("GET", url)
            tag = etag.strip('"')
            if code != 200 or not ETAG_RE.match(tag) or hashlib.sha256(body).hexdigest()[:20] == tag:
                return code, body, etag
            time.sleep(0.05)
        raise SyncError(f"{url} is being rewritten all the time — nothing changed, try again")

    def fail(self, code: int, op: str) -> NoReturn:
        """Raise a SyncError with a readable diagnosis."""
        hint = {
            400: "invalid folder name (throway requires 5-32 chars, lowercase [a-z0-9-], >=1 letter)",
            401: "write token required or rejected (set ISSUES_THROWAY_WRITE)",
            403: "write token required or rejected (set ISSUES_THROWAY_WRITE)",
            404: "named folder not found or expired (none pushed yet?)",
            413: "file or folder exceeds the throway size limit",
            429: "rate limited; what is missing goes out with the next push",
        }.get(code, "unexpected answer")
        raise SyncError(f"HTTP {code} on {op} ({self.url}) — {hint}")

    def fetch(self, known: Optional[Files] = None) -> Optional[tuple[dict, Files]]:
        """Return (manifest, issue files), or None when the folder does not exist.

        The folder zip has no checksum per file. Content that differs from
        `known` counts only when two reads in a row agree, so a file caught
        half-written is never mistaken for an edit or a deletion.
        """
        seen = self._fetch_once()
        for _ in range(RETRIES):
            if seen is None or seen[1] == known:
                return seen
            time.sleep(0.05)
            again = self._fetch_once()
            if again == seen:
                return seen
            seen = again
        raise SyncError(f"{self.url} keeps changing right now — nothing lost, try again")

    def _fetch_once(self) -> Optional[tuple[dict, Files]]:
        code, body, _ = self.request("GET", self.url + "?zip=1")
        if code in (404, 410):
            return None
        if code != 200:
            self.fail(code, "pull")
        files: Files = {}
        manifest = None
        try:
            with zipfile.ZipFile(io.BytesIO(body)) as zf:
                if sum(i.file_size for i in zf.infolist()) > MAX_UNPACKED:
                    raise SyncError(f"{self.url} unpacks to more than {MAX_UNPACKED >> 20} MB — refused")
                for info in zf.infolist():
                    if info.filename == MANIFEST:
                        manifest = json.loads(zf.read(info))
                    elif valid_name(info.filename):
                        files[info.filename] = zf.read(info)
                    elif info.filename.startswith(tuple(c + "--" for c in COLS)):
                        note(f"ignoring remote file with an unsafe name: {info.filename!r}")
        except (zipfile.BadZipFile, ValueError) as e:
            raise SyncError(f"{self.url} is not a readable issues board: {e}") from e
        if not isinstance(manifest, dict) or manifest.get("format") != FORMAT:
            raise SyncError(f"{self.url} is not an issues board (no valid {MANIFEST})")
        return manifest, files

    def _file_url(self, name: str) -> str:
        return f"{self.url}/{urllib.parse.quote(name)}"

    def _expect(self, name: str, expected: Optional[bytes]) -> str:
        """Check that a remote file still has the expected content; return its ETag."""
        code, body, etag = self.get_file(self._file_url(name))
        current = body if code == 200 else None
        if code not in (200, 404):
            self.fail(code, "push")
        if current != expected:
            raise RemoteChanged(name)
        return etag

    def put(self, name: str, data: bytes, expected: Optional[bytes]) -> None:
        """Write one file only if the remote copy is still `expected`."""
        etag = self._expect(name, expected)
        guard = {"If-None-Match": "*"} if expected is None else ({"If-Match": etag} if etag else {})
        self.put_raw(name, data, guard)

    def put_raw(self, name: str, data: bytes, headers: Optional[dict[str, str]] = None) -> None:
        """Write one file with the given condition headers."""
        ctype = "application/json" if name.endswith(".json") else "text/markdown"
        code, _, _ = self.request("PUT", self._file_url(name), data, {"Content-Type": ctype, **(headers or {})})
        if code == 412:
            raise RemoteChanged(name)
        if code not in (200, 201):
            self.fail(code, "push")

    def delete(self, name: str, expected: bytes) -> None:
        """Delete one file only if the remote copy is still `expected`."""
        code, body, etag = self.get_file(self._file_url(name))
        if code == 404:
            return
        if code != 200:
            self.fail(code, "push")
        if body != expected:
            raise RemoteChanged(name)
        code, _, _ = self.request("DELETE", self._file_url(name), headers={"If-Match": etag} if etag else {})
        if code == 412:
            raise RemoteChanged(name)
        if code not in (200, 204, 404):
            self.fail(code, "push")

    def post(self, url: str, files: Files) -> dict:
        """Upload files as one multipart request; return the JSON answer."""
        boundary = "issues-" + secrets.token_hex(16)
        parts = []
        for name, data in files.items():
            ctype = {"json": "application/json", "zip": "application/zip"}.get(name.rsplit(".", 1)[-1], "text/markdown")
            parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{name}"\r\n'
                          f"Content-Type: {ctype}\r\n\r\n").encode() + data + b"\r\n")
        body = b"".join(parts) + f"--{boundary}--\r\n".encode()
        code, answer, _ = self.request("POST", url, body,
                                       {"Content-Type": f"multipart/form-data; boundary={boundary}"})
        if code not in (200, 201):
            self.fail(code, "push")
        try:
            parsed = json.loads(answer)
        except ValueError:
            return {}
        return parsed if isinstance(parsed, dict) else {}


# ---- merge ------------------------------------------------------------------

def _split(text: str) -> tuple[Optional[list[tuple[str, str]]], str]:
    """Split an issue into frontmatter blocks [(key, raw lines)] and body."""
    lines = text.splitlines(keepends=True)
    if not lines or lines[0].rstrip() != "---":
        return None, text
    blocks: list[tuple[str, str]] = []
    for i, line in enumerate(lines[1:], 1):
        if line.rstrip() == "---":
            return blocks, "".join(lines[i + 1:])
        m = FIELD_RE.match(line)
        if m:
            blocks.append((m.group(1), line))
        elif blocks:
            blocks[-1] = (blocks[-1][0], blocks[-1][1] + line)
        else:
            return None, text
    return None, text


def _merge_text(local: str, remote: str, base: str) -> str:
    """Line-based three-way merge that keeps both versions of a conflict."""
    if local == remote or remote == base:
        return local
    if local == base:
        return remote
    with tempfile.TemporaryDirectory(prefix="issues-merge-") as tmp:
        paths = []
        for name, text in (("local", local), ("base", base), ("remote", remote)):
            p = Path(tmp, name)
            if text and not text.endswith("\n"):
                text += "\n"
            p.write_bytes(text.encode("utf-8", "surrogateescape"))
            paths.append(str(p))
        try:
            res = subprocess.run(["git", "merge-file", "-p", "--union", *paths], capture_output=True, check=False)
        except OSError as e:
            raise SyncError(f"cannot merge concurrent edits, git is not runnable: {e}") from e
    if res.returncode != 0:
        raise SyncError(f"git merge-file failed: {res.stderr.decode(errors='replace').strip()}")
    return res.stdout.decode("utf-8", "surrogateescape")


def merge_content(local: bytes, remote: bytes, base: bytes) -> bytes:
    """Merge two versions of one issue; on a frontmatter clash the local value wins."""
    lt, rt, bt = (x.decode("utf-8", "surrogateescape") for x in (local, remote, base))
    lf, lbody = _split(lt)
    rf, rbody = _split(rt)
    bf, bbody = _split(bt)
    if lf is None or rf is None:
        return _merge_text(lt, rt, bt).encode("utf-8", "surrogateescape")
    ld, rd, bd = dict(lf), dict(rf), dict(bf or [])
    out = []
    for key in dict.fromkeys([k for k, _ in lf] + [k for k, _ in rf]):
        lv, rv, bv = ld.get(key), rd.get(key), bd.get(key)
        value = rv if lv == bv else lv if (rv == bv or lv is not None) else rv
        if key == "to" and None not in (lv, rv) and len({lv, rv, bv}) == 3:
            value = rv      # two claims at once: the one that reached the server first counts
        if value is not None:
            out.append(value)
    text = "---\n" + "".join(out) + "---\n" + _merge_text(lbody, rbody, bbody if bf is not None else "")
    return text.encode("utf-8", "surrogateescape")


def _merge_entry(slug: str, local: Entry, remote: Entry, base: Entry) -> Entry:
    """Three-way decision for one issue, column included."""
    if local == remote or remote == base:
        return local
    if local == base:
        return remote
    if local is None or remote is None:
        if base is not None:
            note(f"'{slug}' was edited on one side and removed on the other — keeping the edit")
        return local or remote
    base_col, base_data = base or (None, b"")
    col = remote[0] if local[0] == base_col else local[0]
    if local[0] != remote[0] and base_col not in (local[0], remote[0]):
        note(f"'{slug}' is in {local[0]}/ here and in {remote[0]}/ there — keeping {local[0]}/")
    if local[1] == remote[1] or remote[1] == base_data:
        data = local[1]
    elif local[1] == base_data:
        data = remote[1]
    else:
        data = merge_content(local[1], remote[1], base_data)
        note(f"'{slug}' was changed on both sides — merged, please check it")
    return col, data


def merge(local: Files, remote: Files, base: Files) -> Files:
    """Merge two boards against their common base.

    An issue is followed by slug, so moving it between columns is one change.
    With an old closed copy next to the live one, the live copies are followed
    and the closed ones compared file by file; with two live copies (a broken
    board) everything is compared file by file.
    """
    sides = []
    for files in (local, remote, base):
        by_slug: dict[str, list[str]] = {}
        for name in files:
            by_slug.setdefault(name.split("--", 1)[1], []).append(name)
        sides.append(by_slug)
    out: Files = {}
    for slug in sorted(set().union(*sides)):
        found = [side.get(slug, []) for side in sides]
        if all(len(names) <= 1 for names in found):
            groups = [[names[0] if names else None for names in found]]
        else:
            live = [[n for n in names if n.startswith(LIVE)] for names in found]
            groups = []
            if all(len(names) <= 1 for names in live):
                groups.append([names[0] if names else None for names in live])
                found = [[n for n in names if not n.startswith(LIVE)] for names in found]
            groups += [[n if n in names else None for names in found]
                       for n in sorted(set().union(*found))]
        for names in groups:
            entries = [(n.split("--", 1)[0], files[n]) if n else None
                       for n, files in zip(names, (local, remote, base))]
            result = _merge_entry(slug[:-3], *entries)
            if result:
                out[f"{result[0]}--{slug}"] = result[1]
    return out


# ---- local side -------------------------------------------------------------

def write_atomic(path: Path, data: bytes) -> None:
    """Write via a hidden temp file in the same dir, then rename."""
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    fd, tmp = tempfile.mkstemp(prefix=".issues-", dir=path.parent)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        os.unlink(tmp)
        raise


class Board:
    """Local board plus the machine-local base for one remote folder."""

    def __init__(self, project_dir: Path, state_dir: Path, remote: Remote) -> None:
        self.issues = project_dir / "issues"
        ident = f"{remote.url}|{project_dir.resolve()}"
        self.id = f"{remote.key}-{hashlib.sha256(ident.encode()).hexdigest()[:12]}"
        self.state_dir = state_dir
        self.base_file = state_dir / "throway-base" / f"{self.id}.json"
        self.manifest: Optional[dict] = None
        self.base: Files = {}
        self._warned: set[str] = set()

    def load_base(self) -> None:
        """Read the last agreed state, if any."""
        if not self.base_file.exists():
            return
        try:
            state = json.loads(self.base_file.read_text("utf-8"))
            self.manifest = state["manifest"]
            self.base = {n: t.encode("utf-8", "surrogateescape") for n, t in state["files"].items()}
        except (ValueError, KeyError, AttributeError) as e:
            raise SyncError(f"sync state {self.base_file} is damaged ({e}); move it away to merge from scratch") from e

    def save_base(self) -> None:
        """Persist the agreed state."""
        state = {"manifest": self.manifest,
                 "files": {n: d.decode("utf-8", "surrogateescape") for n, d in self.base.items()}}
        write_atomic(self.base_file, json.dumps(state).encode("ascii"))

    def read(self) -> Files:
        """Read all local issues as `<col>--<slug>.md` -> bytes."""
        files: Files = {}
        for col in COLS:
            for p in sorted((self.issues / col).glob("*.md")):
                name = f"{col}--{p.name}"
                if not p.is_file():
                    continue
                if valid_name(name):
                    files[name] = p.read_bytes()
                elif name not in self._warned:
                    self._warned.add(name)
                    note(f"not shared, unsupported file name: {col}/{p.name}")
        return files

    def _path(self, name: str) -> Path:
        col, fname = name.split("--", 1)
        return self.issues / col / fname

    def apply(self, before: Files, after: Files) -> int:
        """Bring local files from `before` to `after`; return the number of changes."""
        with board_lock(self.state_dir):
            if self.read() != before:
                raise RemoteChanged("local board")
            return self._apply(before, after)

    def _apply(self, before: Files, after: Files) -> int:
        backup = self.state_dir / "throway-backup" / self.id / time.strftime("%Y%m%d-%H%M%S")
        changed = {n for n in after if before.get(n) != after[n]}
        gone = set(before) - set(after)
        # remove first: on a case-insensitive disk Foo.md -> foo.md is one file
        for name in sorted(gone):
            write_atomic(backup / name, before[name])
            self._path(name).unlink()
        for name in sorted(changed):
            write_atomic(self._path(name), after[name])
        for col in COLS:
            (self.issues / col).mkdir(parents=True, exist_ok=True)
        return len({n.split("--", 1)[1] for n in changed | gone})


# ---- sync -------------------------------------------------------------------

def merge_remote(board: Board, manifest: dict, remote_files: Files) -> int:
    """Merge the remote state into the local board and advance the base."""
    base = board.base
    if board.manifest is not None:
        if board.manifest.get("board_id") != manifest.get("board_id"):
            raise SyncError("the remote folder now holds a DIFFERENT board (expired and taken over?) — "
                            "nothing changed; share under a new name: issues share <new-name>")
        if board.manifest.get("generation") != manifest.get("generation"):
            base = {}     # re-created after expiry: absence there no longer means "deleted"
    local = board.read()
    incoming = board.apply(local, merge(local, remote_files, base))
    board.manifest, board.base = manifest, dict(remote_files)
    board.save_base()
    return incoming


def render(cmd: str, project: str, issues: Path) -> bytes:
    """Let the launcher render BOARD.md."""
    env = {**os.environ, "SKALE_NO_AUTO_UPDATE": "1"}
    argv = [cmd, "__render-board", project, str(issues)]
    res = subprocess.run(argv, capture_output=True, env=env, check=False)
    if res.returncode != 0:     # e.g. a Latin-1 file: read bytes instead of characters
        res = subprocess.run(argv, capture_output=True, env={**env, "LC_ALL": "C"}, check=False)
    if res.returncode != 0:
        raise SyncError(f"could not render BOARD.md: {res.stderr.decode(errors='replace').strip()}")
    return res.stdout


def create(board: Board, remote: Remote, args: argparse.Namespace) -> Optional[str]:
    """Create the remote folder from the local board; return a new write token."""
    old = board.manifest or {}
    if old.get("protected") and not args.protected:
        raise SyncError("the write-protected folder has expired — refusing to re-create it open; "
                        f"run: issues share {remote.key} --protected")
    local = board.read()
    manifest = {"format": FORMAT, "project": old.get("project") or args.project,
                "board_id": old.get("board_id") or secrets.token_hex(8),
                "generation": secrets.token_hex(8), "protected": bool(args.protected)}
    head = {MANIFEST: json.dumps(manifest).encode(),
            "BOARD.md": render(args.launcher, args.project, board.issues)}
    query = {"dir": "1", "name": remote.key, "ttl": args.ttl}
    if args.protected:
        query["write"] = "1"
    answer = remote.post(f"{remote.base}/?{urllib.parse.urlencode(query)}", head)
    token = answer.get("write_token")
    if token:
        remote.token = token
    try:
        names = sorted(local)
        for i in range(0, len(names), BATCH):
            remote.post(remote.url, {n: local[n] for n in names[i:i + BATCH]})
        # Trust only what is really there: a file the server renamed or dropped
        # must not look like a remote deletion on the next sync.
        fetched = remote.fetch()
        if fetched is None or fetched[0].get("generation") != manifest["generation"]:
            raise SyncError("the folder was created by someone else at the same moment — try again")
    except SyncError as e:
        if token:
            raise SyncError(f"{e}\n        write token of the new folder (shown only once): {token}") from e
        raise
    board.manifest, board.base = fetched[0], {n: d for n, d in fetched[1].items() if local.get(n) == d}
    board.save_base()
    return token


def push_changes(board: Board, remote: Remote, args: argparse.Namespace) -> int:
    """Send local changes since the base; every write is conditional."""
    local = board.read()
    names = [n for n in sorted(local) if board.base.get(n) != local[n]]
    gone = sorted(set(board.base) - set(local))
    for name in names:
        remote.put(name, local[name], board.base.get(name))
        board.base[name] = local[name]
        board.save_base()
    for name in gone:
        remote.delete(name, board.base[name])
        del board.base[name]
        board.save_base()
    if names or gone or args.refresh_board:
        remote.put_raw("BOARD.md", render(args.launcher, args.project, board.issues))
    return len({n.split("--", 1)[1] for n in names + gone})


def sync(board: Board, remote: Remote, args: argparse.Namespace) -> dict:
    """Run one pull or push; retry the merge while others keep writing."""
    board.load_base()
    for attempt in range(RETRIES):
        try:
            fetched = remote.fetch(board.base)
            if fetched is None:
                if args.mode == "pull":
                    remote.fail(404, "pull")
                token = create(board, remote, args)
                return {"incoming": 0, "outgoing": len(board.base), "write_token": token}
            if args.new and board.manifest is None:
                raise SyncError(f"{remote.url} already exists — take part with 'issues join {remote.url}' "
                                "or pick another name")
            incoming = merge_remote(board, *fetched)
            outgoing = push_changes(board, remote, args) if args.mode == "push" else 0
            return {"incoming": incoming, "outgoing": outgoing, "write_token": None}
        except RemoteChanged:
            time.sleep(0.2 * (attempt + 1))
    raise SyncError("others keep changing the board right now — nothing lost, run 'issues push' again")


def main() -> int:
    """CLI entry point; prints one JSON result line on success."""
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("mode", choices=("probe", "pull", "push"))
    ap.add_argument("--base", required=True)
    ap.add_argument("--key", required=True)
    ap.add_argument("--project-dir", type=Path)
    ap.add_argument("--state-dir", type=Path)
    ap.add_argument("--launcher")
    ap.add_argument("--ttl", default="7d")
    ap.add_argument("--protected", action="store_true")
    ap.add_argument("--new", action="store_true", help="refuse a remote folder this machine does not know")
    ap.add_argument("--refresh-board", action="store_true")
    args = ap.parse_args()
    remote = Remote(args.base, args.key, os.environ.get("ISSUES_SYNC_TOKEN", ""))
    try:
        if args.mode == "probe":
            fetched = remote.fetch()
            if fetched is None:
                remote.fail(404, "pull")
            project = fetched[0].get("project")
            if not valid_project(project):
                raise SyncError(f"remote board has an unsafe project name: {project!r}")
            print(project)
            return 0
        args.project = args.project_dir.name
        board = Board(args.project_dir, args.state_dir, remote)
        board.base_file.parent.mkdir(parents=True, exist_ok=True)
        with open(board.base_file.with_suffix(".lock"), "w", encoding="ascii") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            print(json.dumps(sync(board, remote, args)))
        return 0
    except (SyncError, OSError) as e:
        note(f"throway {args.mode} failed: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
