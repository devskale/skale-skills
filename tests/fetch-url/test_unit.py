#!/usr/bin/env python3
"""Unit tests for credgoo refresh-retry in fetch.py (_key_with_refresh).

Cache-first, self-heal on miss/error, but at most one forced refetch per
cooldown window. Runs under the skill venv's python (monkeypatches
get_api_key → no network, no credgoo store). Invoked by
tests/fetch-url/test.sh.
"""
import os
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[2] / "skills" / "fetch-url" / "scripts"
sys.path.insert(0, str(SCRIPTS))
import fetch  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
    else:
        FAIL += 1
        print(f"  FAIL: {name}", file=sys.stderr)


def run(calls, key):
    calls.clear()

    def fake(service, no_cache=False, **kw):
        calls.append((service, no_cache))
        return key(no_cache)

    fetch.get_api_key = fake


# 1. cache hit → single call, no refresh
calls = []
run(calls, lambda n: "TOKEN")
check("cache hit returns key", fetch._key_with_refresh("S") == "TOKEN")
check("cache hit: 1 call, no no_cache", len(calls) == 1 and calls[0][1] is False)

# 2. miss → one forced refetch succeeds
calls = []
run(calls, lambda n: None if not n else "FRESH")
check("miss then refresh returns key", fetch._key_with_refresh("S") == "FRESH")
check("refetch forced with no_cache=True", len(calls) == 2 and calls[1][1] is True)

# 3. total miss → None
calls = []
run(calls, lambda n: None)
check("total miss returns None", fetch._key_with_refresh("S") is None)
check("total miss tries twice", len(calls) == 2)

# 3b. NO refresh gate: a repeated miss retries the source every time.
# Regression test for the removed per-skill gate.
calls2 = []
run(calls2, lambda n: None)
check("repeat miss returns None", fetch._key_with_refresh("S") is None)
check("repeat miss still hits the source (no gate)", len(calls2) == 2 and calls2[1][1] is True)

# 4. network error → refetch recovers
calls = []


def raiser(n):
    if not n:
        raise OSError("read timed out")
    return "RECOVERED"


run(calls, raiser)
check("error then refresh returns key", fetch._key_with_refresh("S") == "RECOVERED")
check("error path retried with no_cache", len(calls) == 2 and calls[1][1] is True)

# 5. both raise → None, never propagates
calls = []
run(calls, lambda n: (_ for _ in ()).throw(OSError("down")))
check("both fail returns None", fetch._key_with_refresh("S") is None)

# 6. get_bearer_token prefers env, then credgoo refresh path
calls = []
run(calls, lambda n: None if not n else "CREDGOO-TOKEN")
os.environ["FETCH_URL_BEARER"] = "ENV-TOKEN"
check("env wins over credgoo", fetch.get_bearer_token() == "ENV-TOKEN")
check("env short-circuits (0 credgoo calls)", len(calls) == 0)
del os.environ["FETCH_URL_BEARER"]
check("credgoo refresh path used when env unset", fetch.get_bearer_token() == "CREDGOO-TOKEN")

# ── Direct Accept: text/markdown fast-path (offline unit tests) ─────────
check("text/markdown content-type accepted",
      fetch._is_direct_markdown_response("https://docs.example/guide", "text/markdown; charset=utf-8"))
check("text/plain accepted for llms.txt and .md",
      fetch._is_direct_markdown_response("https://example.com/llms.txt", "text/plain")
      and fetch._is_direct_markdown_response("https://raw.example/README.md", "text/plain; charset=utf-8"))
check("text/plain rejected for generic web URL",
      not fetch._is_direct_markdown_response("https://example.com/page", "text/plain"))
check("text/html rejected",
      not fetch._is_direct_markdown_response("https://example.com/guide", "text/html; charset=utf-8"))
check("HTML detector catches disguised HTML",
      fetch._looks_like_html("  <!DOCTYPE html><html><body>hi</body></html>")
      and not fetch._looks_like_html("# Real Markdown\n\nSome text."))


class _FakeStreamResp:
    def __init__(self, status_code, content_type, body, url="https://docs.example/page"):
        self.status_code = status_code
        self.headers = {"Content-Type": content_type}
        self._body = body.encode("utf-8")
        self.encoding = "utf-8"
        self.url = url
        self.iter_called = False

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def iter_content(self, chunk_size=16384):
        self.iter_called = True
        yield self._body


if fetch.requests is not None:
    orig_get = fetch.requests.get
    last_req = {}

    def make_get(resp):
        def fake_get(url, headers=None, timeout=None, stream=False, allow_redirects=True):
            last_req["url"] = url
            last_req["headers"] = headers
            last_req["stream"] = stream
            return resp
        return fake_get

    md_resp = _FakeStreamResp(200, "text/markdown; charset=utf-8", "# Title\n\nClean markdown body.")
    fetch.requests.get = make_get(md_resp)
    got = fetch.try_fetch_markdown_direct("https://docs.example/page")
    check("direct fast-path returns clean markdown", got == "# Title\n\nClean markdown body.")
    check("direct fast-path sends Accept: text/markdown and streams",
          "text/markdown" in last_req["headers"].get("Accept", "") and last_req["stream"] is True)

    html_resp = _FakeStreamResp(200, "text/html; charset=utf-8", "<html><body>not markdown</body></html>")
    fetch.requests.get = make_get(html_resp)
    got_html = fetch.try_fetch_markdown_direct("https://docs.example/page")
    check("direct fast-path returns None on HTML without reading body",
          got_html is None and html_resp.iter_called is False)

    disguised_resp = _FakeStreamResp(200, "text/markdown", "<!doctype html><html><body>fake</body></html>")
    fetch.requests.get = make_get(disguised_resp)
    check("direct fast-path rejects HTML disguised as text/markdown",
          fetch.try_fetch_markdown_direct("https://docs.example/page") is None)

    fetch.requests.get = orig_get

# ── Local first, third parties last ─────────────────────────────────────
_orig = (fetch.fetch_with_tool, fetch.try_fetch_markdown_direct, fetch.get_bearer_token)
_tried = []


def _tools(working):
    def fake(tool, *a, **k):
        _tried.append(tool)
        if tool in working:
            return f"content from {tool} " * 5
        raise RuntimeError("no")
    _tried.clear()
    fetch.fetch_with_tool = fake


fetch.try_fetch_markdown_direct = lambda *a, **k: None
fetch.get_bearer_token = lambda: None
try:
    for _name, _settings in (("settings.json", fetch.load_settings()), ("defaults", fetch.get_default_settings())):
        _order = _settings["fallback_order"]
        _first = min(_order.index(t) for t in _order if t in fetch.REMOTE_TOOLS)
        check(f"{_name}: every local reader but chawan comes before a third party",
              {"defuddle", "render", "w3m", "lynx"} <= set(_order[:_first]))
    _tools({"defuddle", "jina"})
    fetch.fetch_url("https://en.wikipedia.org/wiki/Kanban")
    check("auto reads locally, nobody else sees the URL", _tried == ["defuddle"])
    _tools({"jina"})
    check("auto still ends at jina when nothing local works",
          "jina" in fetch.fetch_url("https://blog.example.com/post") and _tried.index("render") < _tried.index("jina"))
    for _url in ("http://localhost:3000/", "http://192.168.1.4/x", "http://nas/", "https://wiki.corp.local/a",
                 "http://[::1]/", "https://user:pw@example.com/"):
        _tools({"jina", "markdown"})
        try:
            fetch.fetch_url(_url)
            check(f"private address must not succeed via a third party: {_url}", False)
        except RuntimeError:
            check(f"private address never reaches a third party: {_url}", not set(_tried) & fetch.REMOTE_TOOLS)
    check("public address is not private", not fetch.is_private_url("https://example.com/a"))
    for _kw in ({"tool": "jina"}, {"use_api": True}):
        try:
            fetch.fetch_url("https://example.com/", local_only=True, **_kw)
            check("--local with a third-party tool must be refused", False)
        except ValueError:
            check("--local with a third-party tool is refused", True)
finally:
    fetch.fetch_with_tool, fetch.try_fetch_markdown_direct, fetch.get_bearer_token = _orig

# ── A login form is not the page that was asked for ─────────────────────
_wall = "## Log In\n\nContinue with Phone Number\n\n[Forgot password?](https://x.example/reset)\n\nLog In"
check("login wall is recognised", fetch.is_login_wall(_wall, "https://old.reddit.com/r/x/comments/1/"))
check("German login wall is recognised", fetch.is_login_wall("Anmelden\nPasswort vergessen?", "https://x.example/a"))
check("a requested login page is content", not fetch.is_login_wall(_wall, "https://x.example/login"))
check("an article about logins is content", not fetch.is_login_wall(_wall + " word" * 500, "https://x.example/a"))
check("a page with a login link is content", not fetch.is_login_wall("Log in\n\nNews of today", "https://x.example/a"))

# ── Rendering must not take the user's focus (macOS) ────────────────────
_saved = (fetch.subprocess.run, fetch.platform_module.system, fetch._find_chrome, fetch.HEADLESS_SHELL_DIR)
_cmds = []
with tempfile.TemporaryDirectory() as _tmp:
    _shell = Path(_tmp) / "chrome-headless-shell" / "mac-1" / "x" / "chrome-headless-shell"

    def _fake_run(cmd, **k):
        _cmds.append(cmd)
        if "install" in cmd:
            _shell.parent.mkdir(parents=True)
            _shell.touch()
        return fetch.subprocess.CompletedProcess(cmd, 0, "<p>ok</p>", "")

    try:
        fetch.subprocess.run = _fake_run
        fetch.HEADLESS_SHELL_DIR = Path(_tmp)
        fetch._find_chrome = lambda: "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
        fetch.platform_module.system = lambda: "Darwin"
        if fetch.shutil.which("npx"):
            fetch._chrome_dom("https://a.example/", 5)
            fetch._chrome_dom("https://b.example/", 5)
            check("macOS: windowless Chrome is downloaded once, then reused",
                  ["install" in c for c in _cmds] == [True, False, False])
            check("macOS: the user's own Chrome is never started",
                  not any("/Applications/" in a for c in _cmds for a in c)
                  and _cmds[1][0] == _cmds[2][0] == str(_shell))
        _cmds.clear()
        fetch.platform_module.system = lambda: "Linux"
        fetch._chrome_dom("https://a.example/", 5)
        check("Linux: installed Chrome is used, nothing downloaded", len(_cmds) == 1 and "Google Chrome" in _cmds[0][0])
    finally:
        (fetch.subprocess.run, fetch.platform_module.system, fetch._find_chrome, fetch.HEADLESS_SHELL_DIR) = _saved

# ── Overview pages: keep the whole list, not one "article" ─────────────
import overview  # noqa: E402

_list_html = ("<nav><a href='/n'>Menue</a></nav><h1>News</h1><ul>" + "".join(
    f"<li><a href='/a/{n}'>Meldung Nummer {n} aus der Region</a></li>" for n in range(40))
    + "</ul><table><tr><td>Preis</td><td>12 Euro</td></tr></table><p hidden>versteckt</p><footer>Impressum</footer>")
_out = overview.overview(_list_html, "https://x.example/front")
check("overview keeps every entry with an absolute link",
      _out.count("(https://x.example/a/") == 40 and "# News" in _out and "Preis | 12 Euro" in _out)
check("overview drops navigation, footer and hidden text",
      not any(w in _out for w in ("Menue", "Impressum", "versteckt")))
check("overview survives unclosed tags", "nach" in overview.overview("<nav><div>x</nav><p>nach dem Menue", ""))
_article = "\n\n".join(["wort " * 60] * 4)
check("an article is not taken for an overview", not overview.misses_most(_article, _article + " mehr" * 120))
check("a teaser of a long list is", overview.misses_most("wort " * 50, "wort " * 400))

# ── A browser only when the page needs one (real local server) ──────────
import http.server  # noqa: E402
import threading  # noqa: E402

_text = "Ein Satz mit Umlauten äöü und Inhalt. " * 40
_pages = {
    "/article": ("text/html; charset=utf-8", f"<nav>Menue</nav><article><h1>Titel</h1><p>{_text}<a href='/ziel'>Quelle</a></p></article><script>1</script>".encode()),
    "/latin": ("text/html; charset=iso-8859-1", f"<article><h1>Groesse</h1><p>{_text}</p></article>".encode("latin-1")),
    "/short": ("text/html", b"<p>Eine kurze Seite mit Text, die ohne JavaScript komplett lesbar ist, "
                            b"auch wenn sie ein Skript zum Zaehlen der Besucher und sonst nichts weiter hat.</p><script>1</script>"),
    "/front": ("text/html", _list_html.encode()),
    "/app": ("text/html", b"<div id='root'></div><script src='/a.js'></script>"),
    "/json": ("application/json", '{"name": "Wört"}'.encode()),
    "/pdf": ("application/pdf", b"%PDF-1.4 binary"),
    "/png": ("image/png", b"\x89PNG"),
}


class _Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_GET(self):
        kind, body = _pages.get(self.path, ("text/html", b"<h1>Not Found</h1>"))
        self.send_response(200 if self.path in _pages else 500 if self.path == "/broken" else 404)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


_server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
threading.Thread(target=_server.serve_forever, daemon=True).start()
_base = f"127.0.0.1:{_server.server_port}"
_dom, _real_tool = fetch._chrome_dom, fetch.fetch_with_tool
_used = []


def _spy(tool, *a, **k):
    _used.append(tool)
    return _real_tool(tool, *a, **k)


def _read(path):
    _used.clear()
    try:
        return fetch.fetch_url(f"http://{_base}{path}")
    except (RuntimeError, ValueError) as e:
        return f"ERROR {e}"


fetch.fetch_with_tool = _spy
def _fake_dom(url, timeout):
    if url.endswith("/broken"):
        return "<h1>Internal error</h1>"
    return f"<article><h1>App</h1><p>{'gerendert ' * 60}</p></article>"


fetch._chrome_dom = _fake_dom
try:
    if fetch.shutil.which("npm"):
        check("article: main content only, no browser",
              "Umlauten äöü" in _read("/article") and "Menue" not in _read("/article") and _used == ["defuddle"])
        check("latin-1 page keeps its umlauts", "äöü" in _read("/latin"))
        check("links in articles are absolute", f"(http://{_base}/ziel)" in _read("/article"))
        check("front page: every entry, no browser",
              _read("/front").count("Meldung Nummer") == 40 and _used == ["defuddle"])
        check("short page with a script needs no browser", "kurze Seite" in _read("/short") and _used == ["defuddle"])
        check("JavaScript app goes straight to the browser", "gerendert" in _read("/app") and _used == ["defuddle", "render"])
    check("JSON comes back as it is", _read("/json") == '{"name": "Wört"}' and _used == ["defuddle"])
    check("404 is an error, at once", "does not exist" in _read("/nothing") and _used == ["defuddle"])
    check("server error page is not content", _read("/broken").startswith("ERROR") and "HTTP 500" in _read("/broken"))
    check("image is an error, at once", "not a text page" in _read("/png") and _used == ["defuddle"])
    check("private PDF: points to pdf2mark, no third party", "pdf2mark" in _read("/pdf") and _used == ["defuddle"])
    _used.clear()
    check("local address without scheme uses http", "Wört" in fetch.fetch_url(f"{_base}/json"))
    _server.shutdown()
    _server.server_close()
    check("unreachable server ends the search", _read("/article").startswith("ERROR") and _used == ["defuddle"])
finally:
    fetch._chrome_dom, fetch.fetch_with_tool = _dom, _real_tool

for _bad in ("", "file:///etc/hosts", "ftp://example.com/a"):
    try:
        fetch.fetch_url(_bad)
        check(f"must be refused: {_bad!r}", False)
    except ValueError:
        check("not a web address is refused", True)
_hints = {"site_tool_hints": {"reddit.com": ["w3m"]}}
check("subdomain gets the hint", fetch.get_site_tool_hint("https://old.reddit.com/a", _hints) == ["w3m"])
check("another domain with the same ending does not", fetch.get_site_tool_hint("https://notreddit.com/", _hints) is None)

print("")
print(f"PASS={PASS} FAIL={FAIL}")
sys.exit(0 if FAIL == 0 else 1)
