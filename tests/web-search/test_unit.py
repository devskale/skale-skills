#!/usr/bin/env python3
"""Offline tests for search.py: whole CLI runs with every network and credgoo call intercepted.

Runs under the skill venv's python, invoked by tests/web-search/test.sh.
"""
import argparse
import base64
import io
import json
import os
import sys
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "skills" / "web-search" / "scripts"))
import search  # noqa: E402

PASS = 0
FAIL = 0


def check(name, cond):
    global PASS, FAIL
    if cond:
        PASS += 1
    else:
        FAIL += 1
        print(f"  FAIL: {name}", file=sys.stderr)


# ── credgoo lookup: cache first, one refetch on a miss or error, no gate of its own ──
# (freshness is credgoo's job; a gate here once starved the second key of a two-key backend)
for name, answers, want in (
    ("hit", ["K"], "K"),
    ("miss, refetch finds it", [None, "K"], "K"),
    ("error, refetch finds it", [OSError("timeout"), "K"], "K"),
    ("error twice", [OSError("down"), OSError("down")], None),
):
    asked = []

    def lookup(service, no_cache=False):
        asked.append(no_cache)
        answer = answers[len(asked) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer

    search.get_api_key = lookup
    got = search._key_with_refresh("S")
    check(f"credgoo {name}", got == want and asked == [False, True][:len(answers)])

# ── backend order ──
ALL = dict.fromkeys(("exa", "brave", "tavily", "duck", "searxng", "private_searxng"), True)


def order(env=None, avail=ALL, **options):
    return search.select_backend_order(argparse.Namespace(**options), avail, env or {})


for name, got, want in (
    ("web", order(), ["duck", "searxng", "exa", "brave", "tavily"]),
    ("web, no private searxng", order(avail={**ALL, "private_searxng": False}), ["duck", "exa", "brave", "tavily", "searxng"]),
    ("images", order(categories="images"), ["searxng", "brave"]),
    ("filetype", order(filetype="pdf")[:3], ["duck", "searxng", "brave"]),
    ("--backend", order(backend="auto")[:1], ["duck"]),
    ("--engines", order(engines="google"), ["searxng"]),
    ("forced", order(tavily=True), ["tavily"]),
    ("env var beats credgoo", order(env={"brave": True})[:1], ["brave"]),
    ("nothing configured", order(avail={"searxng": True}), ["searxng"]),
):
    check(f"order: {name}", got == want)


# ── whole runs ──
class _Http:
    status_code = 200

    def __init__(self, payload):
        self.payload = payload

    def json(self):
        return self.payload

    def raise_for_status(self):
        pass


class _Sx(io.BytesIO):
    def __init__(self, payload):
        super().__init__(json.dumps(payload).encode())


KEYS = {}
http, sx = [], []
sx_payload = [{"title": "T", "url": "https://a.b/", "content": "c", "img_src": "//img/x.png", "engine": "flickr"}]
sx_down = set()
api_rows = [{"title": f"T{n}", "url": f"https://a.b/{n}", "content": "c", "text": "c", "description": "a <strong>b</strong> &amp; c"}
            for n in range(100)]


api_down = ""  # part of the URL of an API that is out


def fake_http(url, json=None, params=None, headers=None, timeout=None):
    p = json or params
    http.append((url, p))
    if api_down and api_down in url:
        raise search.requests.ConnectionError(f"no route, headers {headers}, body {p}")
    # ranks anew for every count, like the real ones: the last row comes first
    rows = api_rows[:p.get("numResults") or p.get("max_results") or p.get("count")]
    rows = rows[-1:] + rows[:-1] if json else rows
    return _Http({"results": rows, "web": {"results": rows}})


def fake_sx(req, timeout=15, context=None):
    sx.append((req.full_url, req.headers.get("Authorization"), req.unredirected_hdrs.get("Authorization"), context))
    if any(d in req.full_url for d in sx_down):
        raise OSError("down")
    return _Sx(sx_payload if isinstance(sx_payload, dict) else {"results": sx_payload})


def cli(*argv):
    """(exit code, stdout, stderr) of one run; http/sx hold its requests."""
    http.clear()
    sx.clear()
    out, err, rc = io.StringIO(), io.StringIO(), 0
    sys.argv = ["web-search", *argv]
    with redirect_stdout(out), redirect_stderr(err):
        try:
            search.main()
        except SystemExit as e:
            rc = e.code
    return rc, out.getvalue(), err.getvalue()


for var in ("EXA_API_KEY", "BRAVE_API_KEY", "TAVILY_API_KEY", "WEB_SEARCH_BEARER", "DUCK_API_URL", "SEARXNG_INSECURE_TLS"):
    os.environ.pop(var, None)
search.PRIVATE_SEARXNG_URL = ""
search.get_api_key = lambda service, **kw: KEYS.get(service)
search.urllib.request.urlopen = fake_sx
search.requests.get = search.requests.post = fake_http

# the login of the private instance goes nowhere else
KEYS["searx"] = "https://priv.example@me@pa@ss"
sx_down.add("priv.example")
rc, out, err = cli("q", "--searxng")
login = "Basic " + base64.b64encode(b"me:pa@ss").decode()
check("private instance gets the login, '@' in the password kept", sx[0][2] == login)
check("login is not sent along redirects", sx[0][1] is None)
check("public instances never get the login",
      len(sx) > 1 and all(a is None and b is None for _u, a, b, _c in sx[1:]))
check("private outage is named", "private SearXNG failed" in err and "priv.example" in err)
sx_down.clear()
check("certificates are verified", all(c is None for *_x, c in sx))
os.environ["SEARXNG_INSECURE_TLS"] = "1"
cli("q", "--searxng")
check("self-signed is opt-in", sx[0][3] is not None and sx[0][3].verify_mode.name == "CERT_NONE")
del os.environ["SEARXNG_INSECURE_TLS"]

search.PRIVATE_SEARXNG_URL = "@me@s3cret"
check("bad SEARXNG_URL: warning without the password", "s3cret" not in cli("q", "--searxng")[2])
search.PRIVATE_SEARXNG_URL = ""


def credgoo_down(service, **kw):
    raise OSError("credgoo down")


search.get_api_key = credgoo_down
rc, out, err = cli("q", "--searxng")
check("credgoo outage: warning, search goes on", rc == 0 and "credgoo lookup" in err)
search.get_api_key = lambda service, **kw: KEYS.get(service)

KEYS.update(exa="k", brave="k", tavily="k", WEB_SEARCH_BEARER="b", DUCK_API_URL="https://d")

# request parameters per backend
FILTERS = ("--site", "x.com", "--time-range", "week")
cli("q", "--exa", *FILTERS)
check("exa: site and date", http[0][1]["includeDomains"] == ["x.com"] and "startPublishedDate" in http[0][1])
cli("q", "--tavily", "--categories", "news", *FILTERS)
check("tavily: site, date, news", (http[0][1]["include_domains"], http[0][1]["time_range"], http[0][1]["topic"])
      == (["x.com"], "week", "news"))
cli("rust", "--brave", "--filetype", ".pdf", "--inurl", "async", "--exclude", "foo,bar", "--exact", *FILTERS)
check("brave: operators and date", (http[0][1]["q"], http[0][1]["freshness"])
      == ('"rust" site:x.com filetype:pdf inurl:async -foo -bar', "pw"))

# paging
for flag in ("--exa", "--tavily"):
    rc, out, err = cli("q", flag, "--max", "5", "--page", "2", "--json")
    check(f"{flag}: page 2 has all that page 1 had not",
          sorted(r["title"] for r in json.loads(out)) == [f"T{n}" for n in range(5, 10)])
cli("q", "--api", "--page", "2")
check("duck gets the page", http[0][1]["page"] == 2)
cli("q", "--searxng", "--page", "2")
check("searxng gets the page", "pageno=2" in sx[0][0])
out = cli("q", "--brave", "--categories", "images", "--max", "5", "--page", "2", "--json")[1]
check("brave images: page 2 starts after page 1", json.loads(out)[0]["title"] == "T5")
check("page out of range is an error", cli("q", "--tavily", "--page", "3")[0] == 1)
check("brave: page out of range", cli("q", "--brave", "--page", "11")[0] == 1 and not http)

# options are applied or named
cli("q", "--searxng", "--timelimit", "d")
check("--timelimit d reaches searxng as day", "time_range=day" in sx[0][0])
cli("q", "--searxng", "--region", "de-de")
check("--region reaches searxng as language", "language=de-DE" in sx[0][0])
for flag, names in (("--exa", ("--filetype", "--language")), ("--tavily", ("--filetype", "--region", "--language"))):
    err = cli("q", flag, "--filetype", "pdf", "--region", "de-de", "--language", "de")[2]
    check(f"{flag}: ignored options are named", all(n in err for n in names))
check("no warning without such options", cli("q", "--exa")[2] == "")
api_rows[0].update(content="about Foo here", text="about Foo here")
api_rows[1].update(content="food", text="food")
for flag in ("--exa", "--tavily"):
    titles = [r["title"] for r in json.loads(cli("q", flag, "--exclude", "foo", "--json")[1])]
    check(f"{flag}: excluded word filtered, longer word kept", "T0" not in titles and "T1" in titles)
check("--max above the cap is said", "at most 20" in cli("q", "--brave", "--max", "50")[2])
for bad in (("--max", "0"), ("--max=-3",), ("--page", "0"), ("--categories", "imgs")):
    check(f"rejected: {bad}", cli("q", "--searxng", *bad)[0] == 2 and not sx)
cli("q", "--api", "--categories", "News")
check("category in any case", http[0][0].endswith("/news"))
cli("q", "--categories", "science")
check("a category only searxng has goes there", not http and "categories=science" in sx[0][0])

# output
check("brave: no markup in the text", "a b & c" in cli("q", "--brave")[1])
sx_payload.insert(0, {"title": "Icon", "url": "https://i/i.svg", "engine": "devicons"})
out = cli("cat", "--searxng", "--categories", "image")[1]
check("images: image URL shown, icons left out", "Image: https://img/x.png" in out and "Icon" not in out)
check("no image line outside the image search", "Image:" not in cli("cat", "--searxng")[1])
check("icon engines on request", "Icon" in cli("cat", "--searxng", "--categories", "images", "--engines", "devicons")[1])

# outages: the next backend answers, every failure names its origin, no key in the output
api_down = "://d/"
healthy, sx_payload = sx_payload, [{"title": "T", "url": "https://x.com/t"}]
rc, out, err = cli("q", "--site", "x.com", "--exclude", "foo")
sx_payload = healthy
check("own API down: private searxng answers, with the filters", rc == 0 and len(http) == 1 and "priv.example" in sx[0][0]
      and "q=q+site%3Ax.com+-foo" in sx[0][0] and "Duck API request failed" in err)
sx_down.add("priv.example")
rc, out, err = cli("q")
check("both own servers down: exa answers, no public instance asked", rc == 0 and "exa.ai" in http[-1][0]
      and len(sx) == 1 and "falling back to exa" in err)
sx_down.clear()
api_down, kept = "", api_rows
api_rows = []
rc, out, err = cli("q")
check("nothing found: the next one is asked", rc == 0 and len(http) == 1 and "duck found nothing" in err and "[**T**]" in out)
api_rows = kept
del KEYS["searx"]
del KEYS["DUCK_API_URL"]
KEYS.update(exa="SECRET-KEY")
api_down = "exa.ai"
rc, out, err = cli("q", "-v")
check("exa down: brave answers, loudly", rc == 0 and "brave.com" in http[-1][0]
      and "Exa API request failed" in err and "falling back to brave" in err)
check("no key in the error", "SECRET-KEY" not in out + err)
check("forced backend does not fall back", cli("q", "--exa")[0] == 1 and len(http) == 1)
KEYS["DUCK_API_URL"] = "https://d"
api_down = "://d/"
rc, out, err = cli("q", "--api", "--site", "x.com")
check("forced duck down: searxng answers", rc == 0 and sx and "Duck API" in err)
KEYS["searx"] = "https://priv.example@me@pw"
api_down = ""

# searxng answering 200 with nothing because its engines are suspended is an outage, not a miss
healthy, sx_payload = sx_payload, {"results": [], "unresponsive_engines": [["google", "CAPTCHA"]]}
rc, out, err = cli("q", "--searxng")
check("suspended engines: every instance tried, reason shown", len(sx) == 1 + len(search.PUBLIC_SEARXNG_INSTANCES)
      and "engines suspended" in err and "google" in out)
sx_payload = {"results": []}
check("a real miss stops at the first instance", "No results found" in cli("q", "--searxng")[1] and len(sx) == 1)
sx_payload = [{"title": "Ad", "url": "https://www.bing.com/aclick?x"}, {"title": "Real", "url": "https://a.b/"}]
check("site: hits of engines that ignore it are dropped",
      json.loads(cli("q", "--searxng", "--json", "--site", "x.com")[1])["results"] == [])
for url, site, want in (("https://docs.x.com/a", "x.com", True), ("https://x.com/a", "https://www.x.com", True),
                        ("https://notx.com/", "x.com", False), ("https://x.com/b/c", "x.com/b", True),
                        ("https://x.com/c", "x.com/b", False)):
    check(f"site {site}: {url}", search._on_site(url, site) == want)
check("ad links are dropped", [r["title"] for r in json.loads(cli("q", "--searxng", "--json")[1])["results"]] == ["Real"])
sx_payload = healthy

KEYS.clear()
sx_down.update(("searx.be", "rowie"))
rc, out, err = cli("q")
check("nothing configured: no paid API is contacted", not http and sx)
for flag in ("--exa", "--brave", "--tavily"):
    rc, out, err = cli("q", flag)
    check(f"{flag} without key: error, no request", rc == 1 and "key not set" in err and not http)
rc, out, err = cli("q")
check("nothing configured, public down: says what to do", rc == 1 and "credgoo searx" in err)

print(f"PASS={PASS} FAIL={FAIL}")
sys.exit(FAIL > 0)
