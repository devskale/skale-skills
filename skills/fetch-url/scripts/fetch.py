#!/usr/bin/env python3
"""
Fetch URL content using text-based browsers (w3m or lynx) or via API.
Supports markdown.new and Jina.ai Reader for clean markdown output.
Auto-selects best tool for platform with automatic fallback.
Extracts readable text from web pages without rendering.
"""

import os
import ipaddress
import sys
import shutil
import tempfile
import argparse
import subprocess
import platform as platform_module
import json
import re
from html import escape as html_escape
import logging
from pathlib import Path
from urllib.parse import urlparse
from typing import Dict, List, Optional, Any

from noise import NoiseDetector, TextNoiseCleaner
from overview import misses_most, overview, words

_DETECTOR = NoiseDetector()
_TEXT_CLEANER = TextNoiseCleaner()

# Optional dependencies with graceful fallback
requests = None
try:
    import requests
except ImportError:
    pass  # loud-ok: API mode errors loudly at call time when requests is missing

# credgoo is a declared dependency (uv sync installs it into this skill's venv).
# The missing-key message is surfaced through `logging` at DEBUG — silent by
# default, opt-in loud. Configure a DEBUG handler to see "no key" diagnostics.
try:
    from credgoo import get_api_key
except ImportError:
    # Graceful fallback so importing this module (e.g. for logic tests under a
    # bare `python3`) never hard-fails when credgoo isn't installed in that
    # interpreter. The launcher runs under the skill venv, where credgoo exists.
    def get_api_key(service, **kwargs):  # type: ignore
        return None

logging.basicConfig(level=logging.WARNING)


# Configuration
SCRIPT_DIR = Path(__file__).parent
SKILL_DIR = SCRIPT_DIR.parent  # Config files are in skill root, not scripts/
W3M_CONFIG = SKILL_DIR / "w3m_config"
LYNX_CONFIG = SKILL_DIR / "lynx_config"
SETTINGS_FILE = SKILL_DIR / "settings.json"
DEFAULT_API_URL = "https://amd.skale.dev/api/fetch_url"

MARKDOWN_NEW_URL = "https://markdown.new"
JINA_READER_URL = "https://r.jina.ai"


# Defuddle (Obsidian Web Clipper's extraction engine): local main-content
# extraction, curl_fetched HTML -> `npx defuddle parse --json`.
# Pinned: pre-1.0 project, CLI/API may shift between minors.
DEFUDDLE_VERSION = "0.19.13"

# Below this word count defuddle output is a nav shell, not content —
# measured: JS shells (Medium) = ~48 words, shortest real page (pydocs) = 316.
_DEFUDDLE_MIN_WORDS = 100
# After rendering, a short page is really short; below this it is a shell.
_RENDER_MIN_WORDS = 20

# Outside the skill directory: package updates wipe everything untracked there.
CACHE_DIR = Path.home() / ".cache" / "skale-skills"
HEADLESS_SHELL_DIR = CACHE_DIR / "fetch-url-browser"
PUPPETEER_BROWSERS_VERSION = "3.3.3"

# These send the URL to somebody else's server.
REMOTE_TOOLS = frozenset({"jina", "markdown", "api"})
# Default order: cheap local readers, then a browser, then a third party. A page
# that needs JavaScript goes from defuddle straight to render (see PageProblem).
_DEFAULT_ORDER = ["defuddle", "w3m", "lynx", "render", "jina", "markdown", "chawan"]

# Browser-like User-Agent for plain-HTTP fallbacks (defuddle / direct fetch).
_CHROME_UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
              "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/144.0.0.0 Safari/537.36")

# Content negotiation header for the 2026 Markdown-for-Agents fast-path
# (Cloudflare, Mintlify, GitBook, modern doc sites).
_MARKDOWN_ACCEPT = "text/markdown, text/plain;q=0.8, text/html;q=0.1"
_DIRECT_MARKDOWN_MAX_BYTES = 2 * 1024 * 1024  # 2 MiB safety cap

# Strong error patterns: these never appear in legitimate article content.
# Any single match in the first 1500 chars is a definitive block.
STRONG_ERROR_PATTERNS = [
    r"been blocked by network security",
    r"blocked by network security",
    r"just a moment",
    r"checking your browser",
    r"please enable javascript",
    r"enable javascript and cookies",  # Cookie-Wall (z.B. w3.org via w3m)
    r"security verification",
    r"ray id:",
    r"you don.t have permission",
]

# Weak error patterns: can appear in article text (e.g. an HN headline
# about Cloudflare, a Wikipedia article about captchas). Only treated as
# a block when multiple patterns appear together in the first 1500 chars.
WEAK_ERROR_PATTERNS = [
    r"error 403",
    r"error 429",
    r"access denied",
    r"captcha",
    r"cloudflare",
    r"forbidden",
    r"rate limited",
]

# Login-wall shells: tiny pages whose whole visible text is a skip-to-
# content link (plus login redirect or markdown frontmatter). Measured
# 2026-10: old.reddit served this shell to w3m/lynx AND markdown.new/jina
# instead of the post. Too short to be an article.
_LOGIN_SHELL_MAX_CHARS = 400

ERROR_PATTERNS = STRONG_ERROR_PATTERNS + WEAK_ERROR_PATTERNS

# Site-specific tool preferences (domains that need specific tools)
# Default site-specific tool preferences (overridden by settings.json "site_tool_hints").
# Format: {"domain": ["tool1", "tool2", ...]}
_DEFAULT_SITE_TOOL_HINTS = {
    "github.com": ["defuddle"],
    "wikipedia.org": ["defuddle"],
    "reddit.com": ["w3m", "lynx"],
    "www.reddit.com": ["w3m", "lynx"],
    "old.reddit.com": ["w3m", "lynx"],
    "news.ycombinator.com": ["w3m", "lynx"],
    # 403 for local readers, also with a browser fingerprint (2026-12)
    "stackoverflow.com": ["defuddle", "markdown", "jina"],
    "stackexchange.com": ["defuddle", "markdown", "jina"],
    "superuser.com": ["defuddle", "markdown", "jina"],
    "askubuntu.com": ["defuddle", "markdown", "jina"],
    "serverfault.com": ["defuddle", "markdown", "jina"],
    "firmenabc.at": ["chrome"],
    "www.firmenabc.at": ["chrome"],
}


def load_settings() -> Dict[str, Any]:
    """Load settings from settings.json."""
    if SETTINGS_FILE.exists():
        try:
            return json.loads(SETTINGS_FILE.read_text())
        except json.JSONDecodeError as exc:
            # Corrupt settings are a real config error — warn loudly, then
            # fall back to defaults instead of hiding the breakage.
            print(f"Warning: {SETTINGS_FILE} is corrupt ({exc}) — "
                  f"using default settings.", file=sys.stderr)
    return get_default_settings()


def get_default_settings() -> Dict[str, Any]:
    """Return default settings if settings.json not found."""
    return {
        "tools": {
            "direct": {"platforms": ["Darwin", "Linux", "Windows"], "requires_install": False},
            "w3m": {"platforms": ["Darwin", "Linux"], "requires_install": True},
            "lynx": {"platforms": ["Darwin", "Linux"], "requires_install": True},
            "defuddle": {"platforms": ["Darwin", "Linux", "Windows"], "requires_install": True},
            "markdown": {"platforms": ["Darwin", "Linux", "Windows"], "requires_install": False},
            "render": {"platforms": ["Darwin", "Linux", "Windows"], "requires_install": True},
            "jina": {"platforms": ["Darwin", "Linux", "Windows"], "requires_install": False},
        },
        "defaults": {
            "Darwin": _DEFAULT_ORDER,
            "Linux": _DEFAULT_ORDER,
            "Windows": ["defuddle", "render", "jina", "markdown"]
        },
        "fallback_order": _DEFAULT_ORDER,
        "timeout": 30
    }


def get_platform() -> str:
    """Get current platform name."""
    system = platform_module.system()
    if system == "Darwin":
        return "Darwin"
    elif system == "Linux":
        return "Linux"
    elif system == "Windows":
        return "Windows"
    return system


def get_available_tools(settings: Dict[str, Any]) -> List[str]:
    """Get list of tools available for current platform."""
    current_platform = get_platform()
    available = []
    for tool_name, tool_config in settings.get("tools", {}).items():
        if current_platform in tool_config.get("platforms", []):
            available.append(tool_name)
    return available


def check_tool_available(tool: str, settings: Dict[str, Any]) -> bool:
    """Check if a tool is available on current platform."""
    current_platform = get_platform()
    tool_config = settings.get("tools", {}).get(tool, {})
    return current_platform in tool_config.get("platforms", [])


def _key_with_refresh(service: str) -> Optional[str]:
    """credgoo lookup: local cache first, refetch from source on miss/error.

    credgoo's own cache is the freshness authority (7-day TTL, override with
    CREDGOO_CACHE_TTL_SECONDS), so one refetch on a miss is correct and a
    per-skill refresh gate is not — it would track the wrong TTL and starve the
    second bearer lookup.
    """
    try:
        if key := get_api_key(service):
            return key
    except Exception:
        pass  # network hiccup / backend down → try the source once  # loud-ok: next statement retries with no_cache=True; final miss errors loudly at the caller
    try:
        return get_api_key(service, no_cache=True) or None
    except Exception:
        return None  # genuinely unavailable → caller falls back


def get_bearer_token() -> Optional[str]:
    """Get bearer token from env or credgoo. No silent fallbacks.

    Checks FETCH_URL_BEARER first, then WEB_SEARCH_BEARER
    (same token often works for both APIs).
    """
    # Environment variable (highest priority)
    for env_key in ("FETCH_URL_BEARER", "WEB_SEARCH_BEARER"):
        if token := os.environ.get(env_key):
            return token

    # Credgoo (cache-first, self-healing, cooldown-bounded refresh)
    for key in ("FETCH_URL_BEARER", "WEB_SEARCH_BEARER"):
        if token := _key_with_refresh(key):
            return token

    return None


class PageProblem(RuntimeError):
    """A failure that says which tools are still worth trying.

    Attributes:
        only: No other tools than these; an empty list ends the search.
        first: Try these next, before the rest.
        refused: The server answered with an error page. Text browsers do not
            report that, so a short result from them is that error page.
    """

    def __init__(self, message: str, only: Optional[List[str]] = None, first: Optional[List[str]] = None,
                 refused: bool = False) -> None:
        super().__init__(message)
        self.only = only
        self.first = first or []
        self.refused = refused


def is_private_url(url: str) -> bool:
    """Whether a URL must not be shown to a third party.

    True for intranet and local hosts and for URLs that carry a login.
    """
    parts = urlparse(url)
    host = (parts.hostname or "").rstrip(".").lower()
    if parts.username or parts.password:
        return True
    try:
        return not ipaddress.ip_address(host).is_global
    except ValueError:
        return "." not in host or host.endswith(
            (".local", ".localhost", ".internal", ".intranet", ".lan", ".home", ".corp", ".home.arpa", ".test"))


def extract_domain(url: str) -> str:
    """Extract domain from URL."""
    url = url.strip()
    if not url.startswith('http://') and not url.startswith('https://'):
        url = 'https://' + url
    
    # Extract domain
    match = re.match(r'https?://([^/]+)', url)
    if match:
        return match.group(1).lower()
    return ""


def get_site_tool_hint(url: str, settings: Dict[str, Any] = None) -> Optional[List[str]]:
    """Get preferred tools for a specific site based on domain.

    Checks settings.json "site_tool_hints" first, falls back to defaults.
    """
    hints = _DEFAULT_SITE_TOOL_HINTS
    if settings and "site_tool_hints" in settings:
        hints = settings["site_tool_hints"]

    domain = extract_domain(url)

    # Direct match
    if domain in hints:
        return hints[domain]

    # Partial match (e.g., subdomain)
    for site_domain, tools in hints.items():
        if domain.endswith("." + site_domain):
            return tools

    return None


# How many chars to scan for error patterns.
# Real error pages are short (<1000 chars). Article content mentioning
# these words appears much deeper in the text.
_ERROR_SCAN_WINDOW = 1500

# Content above this size is almost certainly valid — no error page
# is this long.
_MIN_VALID_LENGTH = 3000


def is_valid_content(content: str) -> bool:
    """Check if content is valid (not an error page).

    Strategy:
    - Empty/whitespace-only content is invalid.
    - Content above _MIN_VALID_LENGTH chars is always valid.
    - Scan only the first _ERROR_SCAN_WINDOW chars for error patterns.
    - Strong patterns (e.g. "checking your browser"): any single hit = block.
    - Weak patterns (e.g. "cloudflare"): need 2+ distinct hits = block.
      A single "cloudflare" mention in an HN headline is not a block.
    - Tiny login-wall shells (skip-to-content + login link only) are invalid.
    """
    if not content or not content.strip():
        return False

    # Long content is almost certainly real article text.
    if len(content) >= _MIN_VALID_LENGTH:
        return True

    scan = content[:_ERROR_SCAN_WINDOW].lower()

    # Login-wall shell: short page whose only substance is a skip-to-content
    # link (+ login redirect / markdown frontmatter). A real page never fits
    # this profile: content pages have body text beyond the nav link.
    stripped = content.strip()
    if len(stripped) <= _LOGIN_SHELL_MAX_CHARS and "skip to main content" in scan:
        return False

    # Strong patterns: any single match means block.
    for pattern in STRONG_ERROR_PATTERNS:
        if re.search(pattern, scan, re.IGNORECASE):
            return False

    # Weak patterns: need at least 2 distinct matches to indicate a block.
    weak_hits = 0
    for pattern in WEAK_ERROR_PATTERNS:
        if re.search(pattern, scan, re.IGNORECASE):
            weak_hits += 1
    if weak_hits >= 2:
        return False

    return True


def is_login_wall(content: str, url: str) -> bool:
    """Whether a rendered page is a login form instead of the requested content.

    A short text offering both a login and a password reset; an article that
    mentions them is longer. A login page that was asked for is fine.
    """
    if re.search(r"log-?in|sign-?in|anmeld", urlparse(url).path, re.IGNORECASE):
        return False
    text = re.sub(r"<[^>]*>|\]\([^)]*\)", " ", content).lower()
    return (len(text.split()) < 400
            and re.search(r"(forgot|reset)\W+(your\W+|my\W+)?password|passwort\W+vergessen", text) is not None
            and re.search(r"\b(log|sign) ?in\b|\banmelden\b|\beinloggen\b", text) is not None)


def get_w3m_path() -> str:
    """Determine the correct path for w3m based on the OS."""
    if platform_module.system() == 'Linux':
        return '/usr/bin/w3m'
    return 'w3m'


def get_lynx_path() -> str:
    """Determine the correct path for lynx based on the OS."""
    if platform_module.system() == 'Linux':
        return '/usr/bin/lynx'
    return 'lynx'


def _is_direct_markdown_response(url: str, content_type: str) -> bool:
    """Return True when HTTP Content-Type indicates native Markdown (or a raw .md/.txt URL)."""
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct in ("text/markdown", "text/x-markdown", "application/markdown"):
        return True
    if ct == "text/plain":
        path = re.sub(r"[?#].*$", "", url).lower()
        return path.endswith((".md", ".mdx", ".txt", ".rst", "/llms.txt", "/llms-full.txt"))
    return False


def _looks_like_html(body: str) -> bool:
    """Guard against misconfigured servers sending HTML with a markdown/plain Content-Type."""
    head = body.lstrip()[:200].lower()
    return head.startswith(("<!doctype html", "<html", "<head", "<body"))


def try_fetch_markdown_direct(url: str, timeout: int = 8) -> Optional[str]:
    """Fast-path: request native Markdown via `Accept: text/markdown`.

    Uses streaming so HTML responses are closed immediately without reading
    the body (~100ms overhead on misses, zero third-party API leak on hits).
    Returns clean Markdown string on hit, or None when the server doesn't serve
    native Markdown.
    """
    if requests is None:
        return None

    url = url.strip()
    if not url.startswith('http://') and not url.startswith('https://'):
        url = 'https://' + url

    headers = {
        "Accept": _MARKDOWN_ACCEPT,
        "User-Agent": _CHROME_UA,
    }
    try:
        with requests.get(
            url, headers=headers, timeout=(3, timeout), stream=True, allow_redirects=True
        ) as resp:
            if resp.status_code != 200:
                return None
            if not _is_direct_markdown_response(resp.url or url, resp.headers.get("Content-Type", "")):
                return None
            chunks: List[bytes] = []
            total = 0
            for chunk in resp.iter_content(chunk_size=16384):
                if not chunk:
                    continue
                total += len(chunk)
                if total > _DIRECT_MARKDOWN_MAX_BYTES:
                    break
                chunks.append(chunk)
            encoding = resp.encoding or "utf-8"
            body = b"".join(chunks).decode(encoding, errors="replace")
    except Exception:
        return None  # loud-ok: optional fast-path probe; caller runs the full fallback chain

    if not body.strip() or _looks_like_html(body) or not is_valid_content(body):
        return None
    return body


def fetch_with_direct_markdown(url: str, timeout: int = 15) -> str:
    """Explicit `--tool direct`: fetch native Markdown via `Accept: text/markdown`."""
    if requests is None:
        raise RuntimeError("'requests' library required. Install with: pip install requests")
    body = try_fetch_markdown_direct(url, timeout=timeout)
    if body is None:
        raise RuntimeError(f"direct markdown unavailable (server did not return text/markdown for {url})")
    return body


def fetch_with_markdown_new(url: str, method: str = 'auto', retain_images: bool = False, timeout: int = 30) -> str:
    """Fetch a webpage using markdown.new API."""
    if requests is None:
        raise RuntimeError("'requests' library required. Install with: pip install requests")

    url = url.strip()
    if not url.startswith('http://') and not url.startswith('https://'):
        url = 'https://' + url

    try:
        params = []
        if method != 'auto':
            params.append(f"method={method}")
        if retain_images:
            params.append("retain_images=true")

        query_string = "?" + "&".join(params) if params else ""
        api_url = f"{MARKDOWN_NEW_URL}/{url}{query_string}"

        response = requests.get(api_url, timeout=(5, timeout))
        response.raise_for_status()
        return response.text

    except requests.exceptions.Timeout:
        raise RuntimeError(f"markdown.new request timed out for URL: {url}")
    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"markdown.new failed: {e}")


def fetch_with_jina(url: str, timeout: int = 30) -> str:
    """Fetch a webpage using Jina.ai Reader API."""
    if requests is None:
        raise RuntimeError("'requests' library required. Install with: pip install requests")

    url = url.strip()
    if not url.startswith('http://') and not url.startswith('https://'):
        url = 'https://' + url

    try:
        api_url = f"{JINA_READER_URL}/{url}"
        response = requests.get(api_url, timeout=(5, timeout))
        response.raise_for_status()
        return response.text

    except requests.exceptions.Timeout:
        raise RuntimeError(f"Jina.ai request timed out for URL: {url}")
    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"Jina.ai failed: {e}")


def _load(url: str, timeout: int = 30) -> "tuple[str, str]":
    """Load a URL with a browser-like TLS fingerprint.

    curl_cffi (Chrome JA4 impersonation) first — TLS/JA4 gates are the most
    common block layer (apisniffer SOTA check 2026-10). Plain requests with a
    browser UA as fallback for environments where curl_cffi isn't installed.

    Returns:
        Content type (lower case, without parameters) and body as text.
    """
    try:
        from curl_cffi import requests as client
        options: Dict[str, Any] = {"timeout": timeout, "impersonate": "chrome"}
        label = "curl_cffi"
    except ImportError:
        if requests is None:
            raise RuntimeError("Neither curl_cffi nor requests available for defuddle fetch")
        client = requests
        options = {"timeout": (5, timeout), "headers": {"User-Agent": _CHROME_UA}}
        label = "requests"

    try:
        response = client.get(url, **options)
    except Exception as e:
        # No such host / connection refused: no other tool will get further.
        gone = getattr(e, "code", None) in (6, 7) or (
            requests is not None and type(e) is requests.exceptions.ConnectionError)
        raise PageProblem(f"defuddle fetch ({label}) failed: {e}", only=[] if gone else None)
    if response.status_code in (404, 410):
        raise PageProblem(f"page does not exist (HTTP {response.status_code})", only=[])
    if response.status_code >= 400:
        raise PageProblem(f"defuddle fetch ({label}) failed: HTTP {response.status_code}", refused=True)

    kind = (response.headers.get("Content-Type") or "").split(";")[0].strip().lower()
    if kind == "application/pdf":
        raise PageProblem("this is a PDF — read it locally with: pdf2mark <file.pdf>", only=["jina"])
    if kind.startswith(("image/", "audio/", "video/", "font/")) or kind in ("application/zip", "application/octet-stream"):
        raise PageProblem(f"not a text page ({kind})", only=[])
    if "charset" not in (response.headers.get("Content-Type") or "").lower() and "html" not in kind:
        response.encoding = "utf-8"
    return kind, response.text


def _fetch_html_chrome_tls(url: str, timeout: int = 30) -> str:
    """Body of a page, loaded with a browser-like TLS fingerprint."""
    return _load(url, timeout)[1]


def _visible_words(html: str) -> int:
    """Number of words a reader without JavaScript would see."""
    body = re.sub(r"(?is)<(script|style|noscript|template|svg|head)\b.*?</\1\s*>|<!--.*?-->", " ", html)
    return len(re.findall(r"\w{2,}", re.sub(r"<[^>]*>", " ", body)))


def needs_browser(html: str) -> bool:
    """Whether a page only gets its content by running JavaScript.

    Decided from the HTML that is already there, because starting a browser
    costs seconds. Signs: hardly any text, an empty container that a framework
    fills, or a request to turn JavaScript on.
    """
    if "<script" not in html.lower():
        return False
    words = _visible_words(html)
    if words < 20:
        return True
    if words < 200 and re.search(
            r"""(?i)<(div|main|section)\b[^>]*\bid=["']?(root|app|__next|__nuxt|app-root|react-root|main-app)\b[^>]*>\s*</\1>"""
            r"|<ytd-app\b", html):
        return True
    return words < 100 and re.search(
        r"(?i)(enable|activate|requires?|need|without|turn on) (\w+ ){0,2}javascript|javascript (is|must be|muss|ist) "
        r"|javascript (aktivieren|einschalten)", html) is not None


def _defuddle_cli() -> List[str]:
    """Command that runs defuddle, installed on first use.

    Called through `npx` it took twice as long, on every page.
    """
    node, npm = shutil.which("node"), shutil.which("npm")
    if not node or not npm:
        raise RuntimeError("node/npm not found. Install Node.js for the defuddle tool (nodejs.org)")
    home = CACHE_DIR / f"fetch-url-defuddle-{DEFUDDLE_VERSION}"
    cli = home / "node_modules" / "defuddle" / "dist" / "cli.js"
    if not cli.exists():
        # Build aside, then move: parallel first runs must not see half an install.
        CACHE_DIR.mkdir(parents=True, exist_ok=True)
        building = Path(tempfile.mkdtemp(prefix="fetch-url-defuddle-", dir=CACHE_DIR))
        try:
            subprocess.run([npm, "install", "--silent", "--no-audit", "--no-fund", "--prefix", str(building),
                            f"defuddle@{DEFUDDLE_VERSION}"], capture_output=True, text=True, check=True, timeout=120)
            try:
                building.rename(home)
            except OSError:
                if not cli.exists():        # not simply another run that was faster
                    raise
        except (subprocess.SubprocessError, OSError) as e:
            detail = (getattr(e, "stderr", "") or str(e)).strip()[-200:]
            raise RuntimeError(f"defuddle could not be installed: {detail}")
        finally:
            shutil.rmtree(building, ignore_errors=True)
    return [node, str(cli)]


def _defuddle(html: str, url: str, timeout: int) -> "tuple[str, int]":
    """Extract the main content of HTML as Markdown, with its word count."""
    if not re.search(r"(?i)<base\b[^>]*\bhref", html):
        # defuddle reads from stdin and cannot know what relative links mean
        base = f'<base href="{html_escape(url, quote=True)}">'
        html, found = re.subn(r"(?i)(<head\b[^>]*>)", lambda m: m.group(1) + base, html, count=1)
        html = html if found else base + html
    try:
        result = subprocess.run([*_defuddle_cli(), "parse", "--json"], input=html, capture_output=True,
                                text=True, check=True, timeout=timeout)
        data = json.loads(result.stdout)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"defuddle timed out for URL: {url}")
    except subprocess.CalledProcessError as e:
        if "No content could be extracted" in (e.stderr or ""):
            return "", 0
        raise RuntimeError(f"defuddle failed: {(e.stderr or '').strip()[:200] or e}")
    except json.JSONDecodeError as e:
        raise RuntimeError(f"defuddle returned invalid JSON: {e}")
    content = data.get("contentMarkdown") or data.get("content") or ""
    return content, data.get("wordCount", 0) if content.strip() else 0


def fetch_with_defuddle(url: str, timeout: int = 30) -> str:
    """Read main content locally with defuddle (Obsidian Web Clipper engine).

    No browser and no third party. Plain text, JSON, CSV and XML come back as
    they are. Of overview pages (front pages, listings) all text is kept. A page
    that needs JavaScript is passed on to `render`.
    """
    url = url.strip()
    if not url.startswith('http://') and not url.startswith('https://'):
        url = 'https://' + url
    kind, html = _load(url, timeout)
    if kind and "html" not in kind and not _looks_like_html(html):
        return html
    content, count = _defuddle(html, url, timeout)
    if count < _DEFUDDLE_MIN_WORDS and needs_browser(html):
        raise PageProblem(f"defuddle extracted only {count} words (nav shell / JS-built page)", first=["render"])
    content = _best_text(content, html, url)
    if not content.strip():
        raise RuntimeError("no text found")
    return content


def _best_text(extract: str, html: str, url: str) -> str:
    """The article defuddle found, or all text if the page is an overview."""
    whole = overview(html, url)
    return whole if misses_most(extract, whole) else extract


def fetch_with_render(url: str, timeout: int = 45) -> str:
    """Render a JS-built page in local headless Chrome, then extract it."""
    html = _chrome_dom(url, timeout)
    content = _best_text(_defuddle(html, url, timeout)[0], html, url)
    if words(content) < _RENDER_MIN_WORDS:
        raise RuntimeError(f"only {words(content)} words even after rendering")
    if is_login_wall(content, url):
        raise RuntimeError("the page only shows a login form")
    return content


def fetch_with_w3m(url: str, links: bool = False, timeout: int = 30) -> str:
    """Fetch a webpage using w3m."""
    w3m_path = get_w3m_path()

    try:
        cmd = [
            w3m_path,
            '-config', str(W3M_CONFIG),
            '-o', f'display_link_number={1 if links else 0}',
            '-dump',
            url
        ]

        result = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=timeout)
        return result.stdout

    except subprocess.TimeoutExpired:
        raise RuntimeError(f"w3m timed out for URL: {url}")
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"w3m failed: {e.stderr}")
    except FileNotFoundError:
        raise RuntimeError("w3m not found. Install with 'brew install w3m' (macOS) or 'sudo apt-get install w3m' (Linux)")


def fetch_with_lynx(url: str, timeout: int = 30) -> str:
    """Fetch a webpage using Lynx."""
    lynx_path = get_lynx_path()

    try:
        cmd = [
            lynx_path,
            url,
            '-dump',
            f'-cfg={LYNX_CONFIG}',
            '--display_charset=utf-8',
            '-accept_all_cookies',
            '-nomore'
        ]

        result = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=timeout)
        return result.stdout

    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Lynx timed out for URL: {url}")
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"Lynx failed: {e.stderr}")
    except FileNotFoundError:
        raise RuntimeError("Lynx not found. Install with 'brew install lynx' (macOS) or 'sudo apt-get install lynx' (Linux)")


def _html_to_text(html: str) -> str:
    """Convert raw HTML to readable text, stripping noise like cookie banners."""
    import html as html_mod

    # Try to extract TYPO3SEARCH content markers first (Austrian business sites)
    typo3 = re.search(r'TYPO3SEARCH_begin-->(.*?)<!--TYPO3SEARCH_end', html, flags=re.DOTALL)
    if typo3:
        html = typo3.group(1)
    else:
        # No TYPO3 markers — strip noise tags (nav, header, footer, aside, ...)
        html = _DETECTOR.clean(html)

    # Remove HTML comments
    html = re.sub(r'<!--.*?-->', '', html, flags=re.DOTALL)

    # Convert block-level tags to newlines, inline tags to spaces
    html = re.sub(r'<br\s*/?>', '\n', html, flags=re.IGNORECASE)
    html = re.sub(r'</?(p|div|h[1-6]|li|tr|section|article|header|footer|main|table|td|th|dd|dt|dl|blockquote|pre|ul|ol)[^>]*>', '\n', html, flags=re.IGNORECASE)
    html = re.sub(r'<[^>]+>', ' ', html)

    # Decode HTML entities
    html = html_mod.unescape(html)

    # Clean up whitespace
    lines = [line.strip() for line in html.split('\n')]
    lines = [line for line in lines if line and len(line) > 1]
    text = '\n'.join(lines)
    text = re.sub(r'\n{3,}', '\n\n', text)
    return text.strip()


def _find_chrome() -> Optional[str]:
    """Find Chrome/Chromium executable on the system."""
    candidates = [
        # macOS
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Google Chrome Beta.app/Contents/MacOS/Google Chrome Beta",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
        # Linux
        "/usr/bin/google-chrome",
        "/usr/bin/google-chrome-stable",
        "/usr/bin/chromium-browser",
        "/usr/bin/chromium",
        "/snap/bin/chromium",
        # Windows
        os.path.expandvars(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
        os.path.expandvars(r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe"),
    ]
    for candidate in candidates:
        if os.path.isfile(candidate):
            return candidate
    # Try PATH
    for name in ['google-chrome', 'google-chrome-stable', 'chromium-browser', 'chromium', 'chrome']:
        try:
            result = subprocess.run(['which', name], capture_output=True, text=True, timeout=5)
            if result.returncode == 0:
                return result.stdout.strip()
        except Exception:
            pass  # loud-ok: best-effort `which` probe; None is the defined miss
    return None


def _headless_shell() -> str:
    """Path of chrome-headless-shell, downloaded on first use (macOS).

    Even with --headless the normal Chrome registers as an app on macOS (Dock
    icon, takes the focus while the user is typing). This build has no user
    interface at all, so it cannot.
    """
    def installed() -> List[Path]:
        return sorted(HEADLESS_SHELL_DIR.glob("chrome-headless-shell/*/*/chrome-headless-shell"),
                      key=lambda f: f.stat().st_mtime)

    found = installed()
    if not found:
        npx = shutil.which("npx")
        if not npx:
            raise RuntimeError("npx not found. Install Node.js to render pages (nodejs.org)")
        print("NOTE  downloading a windowless Chrome once (about 200 MB on disk) …", file=sys.stderr)
        try:
            subprocess.run([npx, "-y", f"@puppeteer/browsers@{PUPPETEER_BROWSERS_VERSION}", "install",
                            "chrome-headless-shell@stable", "--path", str(HEADLESS_SHELL_DIR)],
                           capture_output=True, text=True, check=True, timeout=300)
        except subprocess.CalledProcessError as e:
            raise RuntimeError(f"windowless Chrome could not be installed: {(e.stderr or '').strip()[-200:]}")
        except subprocess.TimeoutExpired:
            raise RuntimeError("windowless Chrome could not be installed: download timed out")
        found = installed()
        if not found:
            raise RuntimeError(f"windowless Chrome not found in {HEADLESS_SHELL_DIR} after the download")
    return str(found[-1])


def _chrome_dom(url: str, timeout: int) -> str:
    """HTML of a page after its scripts ran, from a throwaway headless Chrome."""
    # macOS: never the user's own Chrome, see _headless_shell.
    chrome_path = _headless_shell() if platform_module.system() == "Darwin" else _find_chrome()
    if not chrome_path:
        raise RuntimeError("Chrome/Chromium not found. Install Google Chrome or Chromium.")
    profile = tempfile.mkdtemp(prefix="fetch-url-")
    cmd = [
        chrome_path,
        '--headless=new',
        '--disable-gpu',
        '--disable-dev-shm-usage',
        '--no-first-run',
        f'--user-data-dir={profile}',
        f'--user-agent={_CHROME_UA}',
        '--run-all-compositor-stages-before-draw',
        f'--virtual-time-budget={timeout * 250}',  # Allow JS to execute
        '--dump-dom',
    ]
    if hasattr(os, 'geteuid') and os.geteuid() == 0:
        cmd.append('--no-sandbox')      # Chrome refuses to run as root otherwise (containers)
    try:
        html = subprocess.run([*cmd, url], capture_output=True, text=True, check=True, timeout=timeout).stdout
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Chrome timed out for URL: {url}")
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"Chrome failed: {e.stderr}")
    finally:
        shutil.rmtree(profile, ignore_errors=True)      # Chrome may still be writing to it
    if not html.strip():
        raise RuntimeError("Chrome returned empty content")
    return html


def fetch_with_chrome(url: str, timeout: int = 45) -> str:
    """Text of a page rendered in headless Chrome. Handles Cloudflare JS challenges."""
    return _html_to_text(_chrome_dom(url, timeout))


def fetch_with_chawan(url: str, timeout: int = 30) -> str:
    """Fetch a webpage using Chawan browser."""
    try:
        cmd = ['cha', '-d', url]

        # Run with stderr suppressed (JS errors are common but don't affect output)
        result = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=timeout)
        return result.stdout

    except subprocess.TimeoutExpired:
        raise RuntimeError(f"Chawan timed out for URL: {url}")
    except subprocess.CalledProcessError as e:
        raise RuntimeError(f"Chawan failed: {e.stderr}")
    except FileNotFoundError:
        raise RuntimeError("Chawan not found. Install with 'brew install chawan' (macOS) or see https://github.com/devskale/chawan")


def fetch_via_api(url: str, tool: str = 'w3m', bearer: str = None, api_url: str = None, timeout: int = 30) -> str:
    """Fetch a webpage via the API endpoint."""
    if requests is None:
        raise RuntimeError("'requests' library required. Install with: pip install requests")

    if not bearer:
        bearer = get_bearer_token()
    if not bearer:
        raise ValueError("Bearer token required for API mode. Set FETCH_URL_BEARER or WEB_SEARCH_BEARER env var.")

    api_url = api_url or DEFAULT_API_URL

    url = url.strip()
    if not url.startswith('http://') and not url.startswith('https://'):
        url = 'https://' + url

    params = {'url': url, 'tool': tool}
    headers = {'accept': 'application/json', 'Authorization': f'Bearer {bearer}'}

    try:
        response = requests.get(api_url, params=params, headers=headers, timeout=(5, timeout))
        response.raise_for_status()
        data = response.json()
        return data.get('content', '')
    except requests.exceptions.RequestException as e:
        raise RuntimeError(f"API request failed: {e}")
    except (ValueError, KeyError) as e:
        raise RuntimeError(f"Failed to parse API response: {e}")


def fetch_with_tool(tool: str, url: str, links: bool = False, bearer: str = None,
                    api_url: str = None, md_method: str = 'auto',
                    md_retain_images: bool = False, timeout: int = 30,
                    settings: Dict[str, Any] = None) -> str:
    """Fetch URL using a specific tool."""
    if tool == 'direct':
        return fetch_with_direct_markdown(url, timeout)
    elif tool == 'w3m':
        return fetch_with_w3m(url, links, timeout)
    elif tool == 'lynx':
        return fetch_with_lynx(url, timeout)
    elif tool == 'chrome':
        return fetch_with_chrome(url, timeout)
    elif tool == 'chawan':
        return fetch_with_chawan(url, timeout)
    elif tool == 'markdown':
        return fetch_with_markdown_new(url, md_method, md_retain_images, timeout)
    elif tool == 'render':
        return fetch_with_render(url, timeout)
    elif tool == 'jina':
        return fetch_with_jina(url, timeout)
    elif tool == 'defuddle':
        return fetch_with_defuddle(url, timeout)
    elif tool == 'api':
        # Get API URL from settings if not provided
        if not api_url and settings:
            api_url = settings.get("tools", {}).get("api", {}).get("api_url", DEFAULT_API_URL)
        if not bearer:
            bearer = get_bearer_token()
        return fetch_via_api(url, 'w3m', bearer, api_url or DEFAULT_API_URL, timeout)
    else:
        raise ValueError(f"Unknown tool: {tool}")


def fetch_with_fallback(url: str, preferred_tool: str, settings: Dict[str, Any],
                        links: bool = False, bearer: str = None, api_url: str = None,
                        md_method: str = 'auto', md_retain_images: bool = False,
                        verbose: bool = False, local_only: bool = False) -> str:
    """Fetch URL with automatic fallback to other tools on failure or invalid content."""
    timeout = settings.get("timeout", 30)
    fallback_order = settings.get("fallback_order", _DEFAULT_ORDER)
    available = get_available_tools(settings)
    
    # Check if API tool can be used (requires auth)
    api_requires_auth = settings.get("tools", {}).get("api", {}).get("requires_auth", True)

    # Check for site-specific tool hints
    site_hints = get_site_tool_hint(url, settings)
    tool_order = []
    if preferred_tool in available:
        tool_order.append(preferred_tool)
    
    # Add site-specific tools next if available
    if site_hints:
        for tool in site_hints:
            if tool in available and tool not in tool_order:
                tool_order.append(tool)
    
    # Then add remaining fallback tools
    for tool in fallback_order:
        if tool in available and tool not in tool_order:
            # Skip api tool if no auth available
            if tool == 'api' and api_requires_auth and not (bearer or get_bearer_token()):
                continue
            tool_order.append(tool)

    if local_only:
        tool_order = [t for t in tool_order if t not in REMOTE_TOOLS]

    errors = []
    refused = False
    while tool_order:
        tool = tool_order.pop(0)
        try:
            if verbose and tool != preferred_tool:
                print(f"Trying {tool}...", file=sys.stderr)
            result = fetch_with_tool(tool, url, links, bearer, api_url, md_method, md_retain_images, timeout, settings)
            
            # Check if content is valid (not an error page)
            if refused and tool not in REMOTE_TOOLS and len((result or "").split()) < _DEFUDDLE_MIN_WORDS:
                errors.append(f"{tool}: only the server's error page")
            elif result and result.strip():
                if is_valid_content(result):
                    if tool in REMOTE_TOOLS and tool != preferred_tool:
                        print(f"NOTE  read via {tool} (third party) — local tools could not read this page",
                              file=sys.stderr)
                    return result
                else:
                    errors.append(f"{tool}: blocked/error response")
                    if verbose:
                        print(f"{tool}: detected blocked/error response, trying next...", file=sys.stderr)
            else:
                errors.append(f"{tool}: empty response")
        except PageProblem as e:
            errors.append(f"{tool}: {e}")
            refused = refused or e.refused
            if e.only is not None:
                tool_order = [t for t in e.only if t in tool_order]
            tool_order = [t for t in e.first if t in tool_order] + [t for t in tool_order if t not in e.first]
        except Exception as e:
            errors.append(f"{tool}: {e}")

    raise RuntimeError("All tools failed:\n  " + "\n  ".join(errors))


def fetch_url(url: str, tool: str = 'auto', links: bool = False, use_api: bool = False,
              bearer: str = None, api_url: str = None, md_method: str = 'auto',
              md_retain_images: bool = False, verbose: bool = False,
              local_only: bool = False) -> str:
    """Fetch a webpage using the specified tool or auto-select best available."""
    settings = load_settings()

    # Handle URL protocol
    url = url.strip()
    if not url.startswith(('http://', 'https://')):
        if not url or '://' in url.split('?')[0]:
            raise ValueError(f"Not a web address: '{url}' (http:// or https:// expected)")
        url = ('http://' if is_private_url('http://' + url) else 'https://') + url

    # Redirect www.reddit.com → old.reddit.com (works with w3m/lynx)
    if re.match(r'https?://(www\.)?reddit\.com', url):
        url = re.sub(r'https?://(www\.)?reddit\.com', 'https://old.reddit.com', url)
        if verbose:
            print("Redirected to old.reddit.com for text browser support", file=sys.stderr)

    private = is_private_url(url)
    local_only = local_only or private or os.environ.get("FETCH_URL_LOCAL", "") not in ("", "0")
    if local_only and (use_api or tool in REMOTE_TOOLS):
        why = "this address is private" if private else "--local / FETCH_URL_LOCAL is set"
        raise ValueError(f"'{'api' if use_api else tool}' would send the URL to another server, but {why}")

    # API mode doesn't use fallback
    if use_api:
        timeout = settings.get("timeout", 30)
        return fetch_via_api(url, 'w3m', bearer, api_url, timeout)

    # Auto-select tool if needed
    if tool == 'auto':
        # Check for site-specific preference first
        site_hints = get_site_tool_hint(url, settings)
        available = get_available_tools(settings)

        # Fast-path: try native `Accept: text/markdown` first (Cloudflare
        # Markdown-for-Agents, modern docs, raw .md / llms.txt) unless a site
        # hint explicitly routes to w3m/chrome (Reddit/HN/JS-wall).
        first_hint = site_hints[0] if site_hints else None
        if first_hint not in ("w3m", "chrome"):
            direct_md = try_fetch_markdown_direct(url)
            if direct_md is not None:
                if verbose:
                    print("Direct markdown fast-path hit (Accept: text/markdown)", file=sys.stderr)
                return direct_md

        if site_hints:
            for hint_tool in site_hints:
                if hint_tool in available:
                    tool = hint_tool
                    if verbose:
                        print(f"Site-specific tool: {tool} for {extract_domain(url)}", file=sys.stderr)
                    break
        
        if tool == 'auto':
            tool = next((t for t in settings.get("fallback_order", _DEFAULT_ORDER) if t in available), "jina")
            if verbose:
                print(f"Auto-selected tool: {tool}", file=sys.stderr)

    # Check tool availability
    if not check_tool_available(tool, settings):
        available = get_available_tools(settings)
        raise ValueError(f"Tool '{tool}' not available on {get_platform()}. Available: {', '.join(available)}")

    return fetch_with_fallback(url, tool, settings, links, bearer, api_url, md_method, md_retain_images,
                               verbose, local_only)


def clean_output(text: str, remove_empty_lines: bool = True) -> str:
    """Clean the output text."""
    if remove_empty_lines:
        lines = text.split('\n')
        cleaned = []
        prev_empty = False
        for line in lines:
            is_empty = not line.strip()
            if is_empty and prev_empty:
                continue
            cleaned.append(line)
            prev_empty = is_empty
        text = '\n'.join(cleaned)

    return text.strip()


def main():
    if sys.platform == 'win32':
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')

    parser = argparse.ArgumentParser(
        description='Fetch and extract text content from web URLs',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s "https://example.com"           # Just works (auto-select)
  %(prog)s "https://reddit.com/r/python"   # Auto-detects Reddit, uses w3m
  %(prog)s "https://stackoverflow.com/..." # Auto-detects, bypasses blocks
  %(prog)s "https://docs.python.org" --tool w3m   # Force specific tool
        """
    )

    parser.add_argument('url', help='URL to fetch')
    parser.add_argument('--tool', choices=['auto', 'direct', 'w3m', 'lynx', 'defuddle', 'render', 'chawan', 'chrome', 'markdown', 'jina', 'api'], 
                        default='auto', help='Tool to use (default: auto)')
    parser.add_argument('--local', action='store_true',
                        help='Never send the URL to a third party (also: FETCH_URL_LOCAL=1)')
    parser.add_argument('--links', action='store_true', help='Display link numbers (w3m only)')
    parser.add_argument('--clean', '-c', action='store_true', default=True, 
                        help='Remove consecutive empty lines (default: True)')
    parser.add_argument('--no-clean', action='store_true', help='Keep all empty lines')
    parser.add_argument('--verbose', '-v', action='store_true', help='Show tool selection')
    parser.add_argument('--api', action='store_true', help='Use custom API')
    parser.add_argument('--bearer', help='Bearer token for API mode')
    parser.add_argument('--md-method', choices=['auto', 'ai', 'browser'], default='auto',
                        help='markdown.new method (for JS sites, use: browser)')
    parser.add_argument('--md-images', action='store_true', help='Keep images in markdown')

    args = parser.parse_args()
    
    # Handle clean flag
    do_clean = not args.no_clean

    try:
        content = fetch_url(
            args.url,
            args.tool,
            args.links,
            use_api=args.api,
            bearer=args.bearer,
            md_method=args.md_method,
            md_retain_images=args.md_images,
            verbose=args.verbose,
            local_only=args.local
        )
        if do_clean:
            # Noise-Strip VOR dem Empty-Line-Squeeze: strukturelles Rauschen
            # (Nav-Listen, Consent-Banner, References-URL-Listen) entfernen.
            # --no-clean liefert den rohen Output komplett unangetastet.
            content = clean_output(_TEXT_CLEANER.clean(content))
        print(content)
    except (ValueError, RuntimeError) as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    main()
