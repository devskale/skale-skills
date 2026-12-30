"""Minimal throway folder server for tests/issues/throway.sh.

Follows the contract of the real server (API.md: dirs, ETag/If-Match, write
tokens; conditional create/delete since throway 1.81.0).
Usage: throway_mock.py <root>  — writes <root>/port and <root>/requests.log.
"""

import hashlib
import http.server
import io
import json
import os
import re
import sys
import urllib.parse
import zipfile

ROOT = sys.argv[1]
DIRS: dict = {}     # key -> {"files": {name: bytes}, "token": str | None, "comments": list}


def etag(data: bytes) -> str:
    return '"' + hashlib.sha256(data).hexdigest()[:20] + '"'


class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass  # loud-ok: keep test output clean

    def answer(self, code, body=b"", headers=None):
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def route(self):
        url = urllib.parse.urlparse(self.path)
        with open(os.path.join(ROOT, "requests.log"), "a") as f:
            f.write(json.dumps({"method": self.command, "path": self.path,
                                "token": self.headers.get("X-Throway-Write", "")}) + "\n")
        body = self.rfile.read(int(self.headers.get("Content-Length", "0")))
        parts = [urllib.parse.unquote(p) for p in url.path.split("/") if p]
        qs = urllib.parse.parse_qs(url.query)
        if parts:
            key, name = parts[1], (parts[2] if len(parts) > 2 else None)
        else:
            key, name = qs["name"][0], None
        d = DIRS.get(key)
        commenting = self.command == "POST" and name == "comments"      # open to every reader
        if self.command != "GET" and not commenting and d and d["token"] and self.headers.get("X-Throway-Write") != d["token"]:
            return self.answer(401, b'{"code":"write_denied"}')
        if name == "comments" and d:
            if commenting:
                c = json.loads(body)
                d["comments"].append({"id": f"c{len(d['comments'])}", "text": c["text"], "status": "open",
                                      "author": c.get("author", ""), "created": "2026-12-30T10:00:00Z"})
            return self.answer(201 if commenting else 200, json.dumps({"id": key, "comments": d["comments"]}).encode())
        if self.command == "POST":
            return self.post(key, d, qs, body, create=not parts)
        if d is None:
            return self.answer(404)
        torn = os.path.join(ROOT, "torn")       # one read catches files half-written
        cut = self.command == "GET" and os.path.exists(torn)
        if cut:
            os.remove(torn)
        if self.command == "GET" and name is None:
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                for n, data in d["files"].items():
                    z.writestr(n, b"" if cut and n.endswith(".md") else data)
            return self.answer(200, buf.getvalue())
        if self.command == "PUT":
            want = self.headers.get("If-Match")
            if want and (name not in d["files"] or etag(d["files"][name]) != want):
                return self.answer(412)
            if self.headers.get("If-None-Match") == "*" and name in d["files"]:
                return self.answer(412)
            code = 200 if name in d["files"] else 201
            d["files"][name] = body
            return self.answer(code, b"{}", {"ETag": etag(body)})
        if self.command == "DELETE" and name is None:
            del DIRS[key]           # stands in for expiry
            return self.answer(200)
        if name not in d["files"]:
            return self.answer(404)
        if self.command == "DELETE":
            want = self.headers.get("If-Match")
            if want and etag(d["files"][name]) != want:
                return self.answer(412)
            del d["files"][name]
            return self.answer(200)
        return self.answer(200, b"" if cut else d["files"][name], {"ETag": etag(d["files"][name])})

    def post(self, key, d, qs, body, create):
        resp = {"id": key}
        if d is None:
            if not create:
                return self.answer(404)
            d = DIRS[key] = {"files": {}, "token": None, "comments": []}
            if qs.get("write") == ["1"]:
                d["token"] = resp["write_token"] = f"tok-prot-{key}"
        boundary = re.search(r"boundary=([^;\s]+)", self.headers["Content-Type"]).group(1).strip('"').encode()
        for part in body.split(b"--" + boundary):
            head, sep, data = part.partition(b"\r\n\r\n")
            m = re.search(rb'filename="([^"]+)"', head)
            if sep and m:
                d["files"][m.group(1).decode()] = data[:-2]
        return self.answer(200, json.dumps(resp).encode())

    do_GET = do_POST = do_PUT = do_DELETE = route


srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
with open(os.path.join(ROOT, "port.tmp"), "w") as f:
    f.write(str(srv.server_port))
os.replace(os.path.join(ROOT, "port.tmp"), os.path.join(ROOT, "port"))
srv.serve_forever()
