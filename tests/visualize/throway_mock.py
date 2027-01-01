#!/usr/bin/env python3
"""Minimal throway stand-in for the visualize suite — the surfaces the launcher uses.

usage: throway_mock.py <state_dir> <portfile>

Binds 127.0.0.1:0 and writes the chosen port into <portfile>. Any prefix is
accepted (the suite sets VISUALIZE_THROWAY=http://127.0.0.1:<port>/throway).

State lives in <state_dir> and is seeded by the test, never by this file:
    <key>.json            the comments of a dir — a captured GET response
                          ({"comments": [...]}); served VERBATIM on GET (plus
                          ETag), rewritten by POST/PATCH/DELETE
    <key>.write_token     marker: PATCH/DELETE on this dir answer 401
    files/<key>/<file>    uploaded pages (POST ?share=, PUT)

Routes (throway contract, 1.66.0 comments module):
    GET    <prefix>/api                       {"max_file_bytes": 5000000}
    POST   <prefix>/?name=<n>&share=<slug>    create-or-get dir → JSON with files[].url, expiry, comment state
    POST   <prefix>/d/<key>?comments=0|1      switch the comments of a dir
    PUT    <prefix>/d/<key>/<file>            replace → 200 JSON
    GET    <prefix>/d/<key>/<file>            the uploaded page (text/html) — browser tests
    GET    <prefix>/d/<key>/comments          list + strong ETag
    POST   <prefix>/d/<key>/comments          {target, text, author?} → 201 list
    PATCH  <prefix>/d/<key>/comments/<id>     {"status": open|done} → 200 list
    DELETE <prefix>/d/<key>/comments/<id>     → 200 list
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

STATE = Path()
ASSETS: Path | None = None   # throway's static dir, when the browser flow needs the client
MAX_BYTES = 5_000_000
ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _now() -> str:
    """Return the current UTC time in the server's ISO-8601 form."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _prefix(path: str) -> str:
    """Return the mount prefix of a request path (``/throway`` for ``/throway/api``)."""
    return path[: path.rfind("/")] if "/" in path else ""


def _etag(raw: bytes) -> str:
    """Return the strong ETag of a response body."""
    return '"' + hashlib.md5(raw).hexdigest() + '"'


class Handler(BaseHTTPRequestHandler):
    """One request; every answer is JSON with throway's error shape."""

    protocol_version = "HTTP/1.1"

    def log_message(self, fmt: str, *args: object) -> None:
        """Keep the default access log (stderr) — the suite captures it in a file."""
        sys.stderr.write("%s - %s\n" % (self.address_string(), fmt % args))

    # ── responses ──────────────────────────────────────────────────────────
    def send_json(self, code: int, payload: dict | list, extra: dict | None = None) -> None:
        """Send a JSON body with its status code and optional extra headers.

        Args:
            code: HTTP status code.
            payload: JSON-serialisable body.
            extra: Additional headers (ETag, Location, …).
        """
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(raw)

    def send_bytes(self, code: int, raw: bytes, ctype: str = "application/json",
                   etag: str | None = None) -> None:
        """Send bytes as they are (a GET of a seeded fixture stays byte-identical).

        Args:
            code: HTTP status code.
            raw: Body bytes.
            ctype: Content-Type of the body.
            etag: Strong ETag header value, if any.
        """
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        if etag:
            self.send_header("ETag", etag)
        self.end_headers()
        self.wfile.write(raw)

    def send_raw(self, code: int, raw: bytes, etag: str | None = None) -> None:
        """Send a JSON body verbatim (kept for the comments GET).

        Args:
            code: HTTP status code.
            raw: Body bytes.
            etag: Strong ETag header value, if any.
        """
        self.send_bytes(code, raw, "application/json", etag)

    def err(self, code: int, msg: str, hint: str | None = None) -> None:
        """Send throway's error shape: ``{"error": …, "code": …, "hint": …}``.

        Args:
            code: HTTP status code.
            msg: Human-readable error.
            hint: Optional hint line.
        """
        self.send_json(code, {"error": msg, "code": "mock", "hint": hint})

    def body(self) -> bytes:
        """Return the request body (empty when absent)."""
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(n) if n else b""

    # ── state helpers ──────────────────────────────────────────────────────
    def cfile(self, key: str) -> Path:
        """Return the comments state file of a dir.

        Args:
            key: Dir key (the slug).
        """
        return STATE / f"{key}.json"

    def exists(self, key: str) -> bool:
        """Return whether the dir is known (seeded comments or uploaded files).

        Args:
            key: Dir key.
        """
        return self.cfile(key).exists() or (STATE / "files" / key).is_dir()

    def load(self, key: str) -> list[dict]:
        """Return the comment list of a dir (empty for a dir without comments).

        Args:
            key: Dir key.
        """
        f = self.cfile(key)
        if not f.exists():
            return []
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        cs = data.get("comments") if isinstance(data, dict) else None
        return list(cs or [])

    def save(self, key: str, cs: list[dict]) -> None:
        """Write the comment list back (the canonical GET response shape).

        Args:
            key: Dir key.
            cs: Comments.
        """
        n_open = sum(1 for c in cs if c.get("status") != "done")
        self.cfile(key).write_text(
            json.dumps({"id": key, "comments": cs, "total": len(cs), "open": n_open}, indent=1),
            encoding="utf-8",
        )

    def listing(self, key: str) -> dict:
        """Return the canonical GET response for a dir's comments.

        Args:
            key: Dir key.
        """
        cs = self.load(key)
        return {
            "id": key,
            "comments": cs,
            "total": len(cs),
            "open": sum(1 for c in cs if c.get("status") != "done"),
        }

    def dir_url(self, key: str) -> str:
        """Return the public URL of a dir on this mock.

        Args:
            key: Dir key.
        """
        return f"http://127.0.0.1:{self.server.server_address[1]}{_prefix(self.path)}/d/{key}"

    # ── routes ─────────────────────────────────────────────────────────────
    def do_GET(self) -> None:  # noqa: N802 — http.server's naming
        """GET /api · GET /d/<key>/comments."""
        parts = urlsplit(self.path)
        if parts.path.endswith("/api"):
            return self.send_json(200, {"max_file_bytes": MAX_BYTES, "version": "mock"})
        a = re.search(r"/assets/(comments\.(?:js|css))$", parts.path)   # the client module (browser tests)
        if a:
            if ASSETS and (ASSETS / a.group(1)).is_file():
                ctype = "text/css; charset=utf-8" if a.group(1).endswith(".css") else "application/javascript; charset=utf-8"
                return self.send_bytes(200, (ASSETS / a.group(1)).read_bytes(), ctype)
            return self.err(404, "no such asset", "start the mock with a third argument: throway's static dir")
        m = re.search(r"/d/([^/]+)/comments$", parts.path)
        if not m:
            f = re.search(r"/d/([^/]+)/([^/]+)$", parts.path)   # the page itself (browser tests)
            if f and (STATE / "files" / f.group(1) / f.group(2)).is_file():
                raw = (STATE / "files" / f.group(1) / f.group(2)).read_bytes()
                return self.send_bytes(200, raw, "text/html; charset=utf-8")
            return self.err(404, "not found", "this mock serves /api, /d/<key>/<file> and /d/<key>/comments")
        key = m.group(1)
        if not self.exists(key):
            return self.err(404, "not found", "comments live on a dir: create one first")
        f = self.cfile(key)
        if f.exists():   # a seeded fixture is served byte-identical
            raw = f.read_bytes()
            return self.send_raw(200, raw, _etag(raw))
        return self.send_json(200, self.listing(key))

    def do_POST(self) -> None:  # noqa: N802
        """POST /?name=<n>&share=<slug> (create-or-get dir) · POST /d/<key>/comments."""
        parts = urlsplit(self.path)
        q = parse_qs(parts.query)
        raw = self.body()
        m = re.search(r"/d/([^/]+)/comments$", parts.path)
        if m:
            key = m.group(1)
            if not self.exists(key):
                return self.err(404, "not found", "comments live on a dir: create one first")
            wt = STATE / f"{key}.write_token"
            if wt.exists():
                expected = wt.read_text(encoding="utf-8").strip()
                given = (self.headers.get("X-Throway-Write") or "").strip()
                if not expected or given != expected:
                    return self.err(401, "write token required")
            if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
                return self.err(400, "unsupported content type — send application/json")
            try:
                b = json.loads(raw.decode("utf-8"))
                assert isinstance(b, dict)
            except Exception:
                return self.err(400, "invalid JSON body")
            if not str(b.get("text") or "").strip():
                return self.err(400, "text required")
            cs = self.load(key)
            cs.append({
                "id": secrets.token_hex(4), "target": str(b.get("target") or ""),
                "text": str(b.get("text") or "").strip(), "author": str(b.get("author") or "").strip(),
                "status": "open", "created": _now(),
            })
            self.save(key, cs)
            return self.send_json(201, self.listing(key))
        m = re.search(r"/d/([^/]+)$", parts.path)
        if m and "comments" in q:   # the switch on an existing dir
            if not self.exists(m.group(1)):
                return self.err(404, "not found")
            off = STATE / f"{m.group(1)}.comments_off"
            off.touch() if q["comments"] == ["0"] else off.unlink(missing_ok=True)
            return self.send_json(200, {"id": m.group(1), "comments_enabled": not off.exists()})
        if "share" in q and "name" in q:
            key = q["share"][0]
            if not re.fullmatch(r"[a-z0-9-]{5,32}", key):
                return self.err(400, "invalid dir name", "5-32 chars")
            d = STATE / "files" / key
            first = not d.exists()
            if first and q.get("comments") == ["0"]:   # flags only count on creation
                (STATE / f"{key}.comments_off").touch()
            d.mkdir(parents=True, exist_ok=True)
            (d / q["name"][0]).write_bytes(raw)
            payload = {
                "id": key, "url": self.dir_url(key), "dir": True, "editable": False,
                "writable": True,
                "files": [{"name": p.name, "url": f"{self.dir_url(key)}/{p.name}", "size": p.stat().st_size}
                          for p in sorted(d.iterdir())],
                "persistence": {"type": "dir", "expires_at": "2031-02-03T04:05:06Z"},
                "comments_enabled": not (STATE / f"{key}.comments_off").exists(),
            }
            return self.send_json(201 if first else 200, payload)
        return self.err(404, "not found", "POST /?name=<n>&share=<slug> or /d/<key>/comments")

    def do_PUT(self) -> None:  # noqa: N802
        """PUT /d/<key>/<file> — replace a page in place."""
        parts = urlsplit(self.path)
        m = re.search(r"/d/([^/]+)/([^/]+)$", parts.path)
        if not m or m.group(2) == "comments":
            return self.err(404, "not found")
        key, name = m.group(1), m.group(2)
        d = STATE / "files" / key
        if not d.is_dir():
            return self.err(404, "not found", "PUT edits an existing dir — create it with POST ?share=")
        raw = self.body()
        if len(raw) > MAX_BYTES:
            return self.err(413, "too large")
        (d / name).write_bytes(raw)
        return self.send_json(200, {"ok": True, "size": len(raw)})

    def do_PATCH(self) -> None:  # noqa: N802
        """PATCH /d/<key>/comments/<id> — {status: open|done}."""
        self._mutate("PATCH")

    def do_DELETE(self) -> None:  # noqa: N802
        """DELETE /d/<key>/comments/<id>."""
        self._mutate("DELETE")

    def _mutate(self, method: str) -> None:
        """Shared body of PATCH/DELETE on one comment.

        Args:
            method: ``PATCH`` (status change) or ``DELETE``.
        """
        parts = urlsplit(self.path)
        m = re.search(r"/d/([^/]+)/comments/([^/]+)$", parts.path)
        if not m:
            return self.err(404, "not found")
        key, cid = m.group(1), m.group(2)
        if not self.exists(key):
            return self.err(404, "not found")
        tok = STATE / f"{key}.write_token"
        if tok.exists():
            # throway contract: the X-Throway-Write header unlocks the dir. A marker
            # with a token in it demands exactly that token; an empty marker keeps
            # the old meaning (protected, token unknown here) → always 401.
            want = tok.read_text(encoding="utf-8").strip()
            if not want or self.headers.get("X-Throway-Write") != want:
                return self.send_json(401, {"code": "write_denied", "error": "write token required: send the X-Throway-Write header", "hint": "the token was shown exactly once in the create response"})
        cs = self.load(key)
        hit = next((c for c in cs if c.get("id") == cid), None)
        if hit is None:
            return self.err(404, "comment not found", f"GET /d/{key}/comments lists the ids")
        if method == "DELETE":
            cs.remove(hit)
        else:
            if (self.headers.get("Content-Type") or "").split(";")[0].strip() != "application/json":
                return self.err(400, "unsupported content type — send application/json")
            try:
                b = json.loads(self.body().decode("utf-8"))
            except Exception:
                return self.err(400, "invalid JSON body")
            if b.get("status") not in ("open", "done"):
                return self.err(400, f"invalid status: {b.get('status')!r} — use open or done")
            hit["status"] = b["status"]
        self.save(key, cs)
        self.send_json(200, self.listing(key))


def main(argv: list[str]) -> int:
    """Start the mock: bind an ephemeral port, publish it, serve until killed.

    Args:
        argv: ``[<state_dir>, <portfile>]`` plus, optionally, throway's static dir
            (``…/throway/static``) to serve the comment client from ``/assets/``.
    """
    global STATE, ASSETS
    if len(argv) not in (2, 3):
        print(__doc__, file=sys.stderr)
        return 2
    STATE = Path(argv[0])
    ASSETS = Path(argv[2]) if len(argv) == 3 else None
    (STATE / "files").mkdir(parents=True, exist_ok=True)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    Path(argv[1]).write_text(str(srv.server_address[1]) + "\n", encoding="utf-8")
    print(f"throway_mock: listening on 127.0.0.1:{srv.server_address[1]}", file=sys.stderr, flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
