#!/usr/bin/env python3
"""
Web Search - Unified search with SOTA API and public/private backends.

Auto-detects the ideal available backend for each query:
  Exa → Brave → Tavily → Duck API → Private/Public SearXNG
with explicit override flags (--exa, --brave, --tavily, --api, --searxng)
and loud, origin-labeled fallback on backend outages.
"""

import argparse
import base64
import datetime
import io
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional, Tuple, Union

# Fix Windows console encoding: reconfigure stdout to UTF-8 so that
# Unicode characters from search results (✓, →, ☎, etc.) don't
# crash on cp1252 terminals.
if sys.stdout and hasattr(sys.stdout, 'reconfigure'):
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:
        # Fallback: wrap in a TextIOWrapper that won't crash on unencodable chars
        try:
            sys.stdout = io.TextIOWrapper(
                sys.stdout.buffer, encoding='utf-8', errors='replace'
            )
        except Exception:
            pass  # loud-ok: display-encoding fallback for exotic terminals

# Optional dependencies with graceful fallback
try:
    import requests
except ImportError:
    requests = None  # type: ignore

# credgoo is a declared dependency (uv sync installs it into this skill's venv).
# The missing-key message is surfaced through `logging` at DEBUG — silent by
# default, opt-in loud. Configure a DEBUG handler to see "no key" diagnostics.
try:
    from credgoo import get_api_key
except ImportError:
    # Graceful fallback so importing this module never hard-fails when credgoo
    # isn't installed in the running interpreter (e.g. bare `python3` logic tests).
    # The launcher runs under the skill venv, where credgoo exists.
    def get_api_key(service, **kwargs):  # type: ignore
        return None


# =============================================================================
# Configuration
# =============================================================================

EXA_API_URL = "https://api.exa.ai/search"
BRAVE_API_BASE = "https://api.search.brave.com/res/v1"
TAVILY_API_URL = "https://api.tavily.com/search"

# Public SearXNG instances (no auth required)
PUBLIC_SEARXNG_INSTANCES = [
    "https://searx.be",
    "https://search.bus-hit.me",
    "https://search.rowie.at",
    "https://searx.fmac.xyz",
]

# Private instance (if configured)
PRIVATE_SEARXNG_URL = os.environ.get("SEARXNG_URL", "")

# Ad-click redirect URLs (bing/yahoo engine byproducts since the 2026-09
# ddgs/yahoo primary). Never organic results — strip them client-side.
_AD_URL_MARKERS = (
    "bing.com/aclick",
    "bing.com/aclk",
    "doubleclick.net",
    "google.com/aclk",
)


def filter_ads(results: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Drop ad-click redirect rows (bing.com/aclick, doubleclick, ...)."""
    return [
        r for r in results
        if not any(marker in (r.get("href") or r.get("url") or "").lower()
                   for marker in _AD_URL_MARKERS)
    ]


# =============================================================================
# Credentials (Optional)
# =============================================================================

def _key_with_refresh(service: str) -> Optional[str]:
    """credgoo lookup: local cache first, refetch from source on miss/error.

    credgoo's own cache is the freshness authority — it carries a 7-day TTL
    (CREDGOO_CACHE_TTL_SECONDS), so a key added or rotated in the backend is
    picked up automatically. A cache miss therefore means "stale or absent",
    and one refetch is the correct response. No refresh gate lives here on
    purpose: a per-skill gate would need to track the backend's TTL, go stale
    of its own, and starve the second lookup of a multi-key skill.
    """
    try:
        if key := get_api_key(service):
            return key
    except Exception:
        pass  # network hiccup / backend down → try the source once  # loud-ok: next statement retries with no_cache=True; final miss errors loudly at the caller
    try:
        return get_api_key(service, no_cache=True) or None
    except Exception:
        return None  # genuinely unavailable → caller falls back (SearXNG)


def _key_cached_only(service: str) -> Optional[str]:
    """Non-refetching credgoo lookup for fast auto-detect probes.

    Avoids burning network round-trips for optional providers the user never
    configured; explicit flags (--exa/--brave/--tavily) use _key_with_refresh.
    """
    try:
        return get_api_key(service) or None
    except Exception:
        return None


def _resolve_provider_key(
    env_var: str,
    credgoo_names: Tuple[str, ...],
    refresh: bool = False,
) -> Optional[str]:
    """Resolve a provider API key: env var first, then credgoo service names."""
    if val := os.environ.get(env_var):
        return val.strip() or None
    lookup = _key_with_refresh if refresh else _key_cached_only
    for name in credgoo_names:
        if key := lookup(name):
            return key.strip() or None
    return None


def get_exa_api_key(refresh: bool = False) -> Optional[str]:
    """Get Exa API key from EXA_API_KEY env var or credgoo (exa / EXA_API_KEY)."""
    return _resolve_provider_key("EXA_API_KEY", ("exa", "EXA_API_KEY"), refresh=refresh)


def get_brave_api_key(refresh: bool = False) -> Optional[str]:
    """Get Brave Search API key from BRAVE_API_KEY env or credgoo (brave / BRAVE_API_KEY)."""
    return _resolve_provider_key("BRAVE_API_KEY", ("brave", "BRAVE_API_KEY"), refresh=refresh)


def get_tavily_api_key(refresh: bool = False) -> Optional[str]:
    """Get Tavily API key from TAVILY_API_KEY env or credgoo (tavily / TAVILY_API_KEY)."""
    return _resolve_provider_key("TAVILY_API_KEY", ("tavily", "TAVILY_API_KEY"), refresh=refresh)


def get_bearer_token() -> Optional[str]:
    """Get bearer token from env or credgoo. No silent fallbacks."""
    if token := os.environ.get("WEB_SEARCH_BEARER"):
        return token

    return _key_with_refresh("WEB_SEARCH_BEARER")


def _resolve_url(env_key: str, credgoo_key: str) -> str:
    """Resolve a config URL from env var, then credgoo. Empty if unset."""
    if url := os.environ.get(env_key):
        return url
    return (_key_with_refresh(credgoo_key) or "").strip()


def get_duck_api_url() -> str:
    """Duck API base URL: env DUCK_API_URL → credgoo DUCK_API_URL → ''.

    This is the BASE (e.g. https://host/api/duck); the search and news
    endpoints are derived by appending /search and /news.
    """
    return _resolve_url("DUCK_API_URL", "DUCK_API_URL").rstrip("/")


def get_duck_search_url() -> str:
    """Duck search endpoint: {base}/search."""
    base = get_duck_api_url()
    return f"{base}/search" if base else ""


def get_duck_news_url() -> str:
    """Duck news endpoint: {base}/news (optional; empty when base unset)."""
    base = get_duck_api_url()
    return f"{base}/news" if base else ""


def _parse_searxng_cred(cred: str) -> Optional[Dict[str, str]]:
    """Parse a SearXNG credential string (URL or URL@USER@PASS).

    Returns None if the URL part is empty.
    """
    if not cred:
        return None
    parts = cred.split("@")
    url = parts[0]
    if not url:
        return None
    return {
        "url": url,
        "user": parts[1] if len(parts) > 1 else "",
        "pass": parts[2] if len(parts) > 2 else "",
    }


def get_searxng_credentials() -> Optional[Dict[str, str]]:
    """Get SearXNG credentials if configured.

    Returns:
        Dict with url/user/pass keys, or None if nothing is configured.
    """
    # Environment variable: URL or URL@USER@PASS
    if PRIVATE_SEARXNG_URL:
        result = _parse_searxng_cred(PRIVATE_SEARXNG_URL)
        if result:
            return result
        # Fail loud: a set-but-unparseable SEARXNG_URL is a config error,
        # not a reason to silently drop to credgoo/public instances.
        print(f"Warning: SEARXNG_URL is set but unparseable "
              f"(expected URL or URL@USER@PASS): {PRIVATE_SEARXNG_URL!r} — "
              f"ignoring it and trying credgoo/public instances.", file=sys.stderr)

    # Credgoo (no silent fallback to searx.json — that masked failures)
    if cred := get_api_key("searx"):
        result = _parse_searxng_cred(cred)
        if result:
            return result

    return None


# =============================================================================
# Backend Selection (Auto-Detect Ideal Method)
# =============================================================================

def _time_range_letter(args: argparse.Namespace) -> Optional[str]:
    """Normalize --timelimit / --time-range to d|w|m|y."""
    if getattr(args, "timelimit", None):
        return args.timelimit
    if getattr(args, "time_range", None):
        return args.time_range[0]
    return None


def _time_range_word(args: argparse.Namespace) -> Optional[str]:
    """Normalize --time-range / --timelimit to day|week|month|year."""
    if getattr(args, "time_range", None):
        return args.time_range
    mapping = {"d": "day", "w": "week", "m": "month", "y": "year"}
    return mapping.get(getattr(args, "timelimit", None) or "")


def _env_backends() -> Dict[str, bool]:
    """Backends explicitly configured via process environment variables."""
    return {
        "exa": bool(os.environ.get("EXA_API_KEY", "").strip()),
        "brave": bool(os.environ.get("BRAVE_API_KEY", "").strip()),
        "tavily": bool(os.environ.get("TAVILY_API_KEY", "").strip()),
        "duck": bool(os.environ.get("WEB_SEARCH_BEARER", "").strip() and os.environ.get("DUCK_API_URL", "").strip()),
    }


def _available_backends() -> Dict[str, bool]:
    """Probe which optional backends have credentials available right now."""
    return {
        "exa": bool(get_exa_api_key(refresh=False)),
        "brave": bool(get_brave_api_key(refresh=False)),
        "tavily": bool(get_tavily_api_key(refresh=False)),
        "duck": bool(get_bearer_token() and get_duck_api_url()),
        "searxng": True,
    }


def select_backend_order(
    args: argparse.Namespace,
    avail: Optional[Dict[str, bool]] = None,
    env_avail: Optional[Dict[str, bool]] = None,
) -> List[str]:
    """Return ordered candidate backends for auto-detect + fallback.

    Precedence:
      1. Explicit CLI flags (--exa, --brave, --tavily, --api, --searxng).
      2. Backends configured via process env vars (caller explicitly targeted
         this invocation) ahead of ambient credgoo keys.
      3. Ambient credgoo keys in ideal order for the query intent, ending in SearXNG.
    """
    if getattr(args, "exa", False):
        return ["exa"]
    if getattr(args, "brave", False):
        return ["brave"]
    if getattr(args, "tavily", False):
        return ["tavily"]
    if getattr(args, "api", False):
        return ["duck"]
    if getattr(args, "searxng", False):
        return ["searxng"]

    if avail is None:
        avail = _available_backends()
    if env_avail is None:
        env_avail = _env_backends() if avail is not None else {}

    cat = (getattr(args, "categories", None) or "").strip().lower()
    has_duck_engine_override = bool(getattr(args, "backend", None))
    has_web_ops = bool(getattr(args, "filetype", None) or getattr(args, "inurl", None))
    has_engines_flag = bool(getattr(args, "engines", None))

    # Explicit SearXNG engine list → SearXNG directly
    if has_engines_flag:
        return ["searxng"]

    # Images / videos: Brave supports them natively; Exa/Tavily/Duck do not.
    if cat in ("images", "videos"):
        order = ["brave", "searxng"]
    # Explicit Duck ddgs engine override (--backend yahoo,brave) → Duck first.
    elif has_duck_engine_override:
        order = ["duck", "brave", "exa", "tavily", "searxng"]
    # Web-operator queries (--filetype / --inurl): Brave and Duck execute them natively.
    elif has_web_ops:
        order = ["brave", "duck", "exa", "tavily", "searxng"]
    # General web & news: SOTA AI/independent search APIs first, then Duck, then SearXNG.
    else:
        order = ["exa", "brave", "tavily", "duck", "searxng"]

    # Process env vars beat ambient credgoo keys within the query's eligible backends.
    eligible = [b for b in order if avail.get(b, False)]
    env_first = [b for b in eligible if b != "searxng" and env_avail.get(b, False)]
    rest = [b for b in eligible if b not in env_first]
    return (env_first + rest) or ["searxng"]


def select_backend(args: argparse.Namespace) -> str:
    """Select the primary backend based on args and available credentials."""
    return select_backend_order(args)[0]


def _compose_operator_query(
    query: str,
    site: Optional[str] = None,
    filetype: Optional[str] = None,
    inurl: Optional[str] = None,
    exclude: Optional[str] = None,
    exact: bool = False,
) -> str:
    """Build an operator-enriched query string for engines that parse inline operators."""
    parts: List[str] = []
    q = f'"{query}"' if exact and not (query.startswith('"') and query.endswith('"')) else query
    parts.append(q)
    if site:
        parts.append(f"site:{site}")
    if filetype:
        parts.append(f"filetype:{filetype.lstrip('.')}")
    if inurl:
        parts.append(f"inurl:{inurl}")
    if exclude:
        for term in (t.strip() for t in exclude.split(",") if t.strip()):
            parts.append(f"-{term}")
    return " ".join(parts)


def _start_date_iso(time_word: Optional[str]) -> Optional[str]:
    """Convert day/week/month/year into an ISO-8601 UTC start timestamp."""
    days = {"day": 1, "week": 7, "month": 30, "year": 365}.get(time_word or "")
    if not days:
        return None
    dt = datetime.datetime.now(datetime.timezone.utc) - datetime.timedelta(days=days)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


def _sanitize_error(err: Exception, secret: Optional[str] = None) -> str:
    """Strip auth headers and raw API keys from exception text."""
    msg = str(err).split("Authorization")[0].rstrip(": ,")
    if secret:
        msg = msg.replace(secret, "[REDACTED]")
    return msg


# =============================================================================
# Exa API Search (SOTA neural + keyword hybrid)
# =============================================================================

def search_exa(
    query: str,
    api_key: str,
    max_results: int = 10,
    site: Optional[str] = None,
    exclude: Optional[str] = None,
    exact: bool = False,
    time_word: Optional[str] = None,
    categories: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Search using Exa API (POST /search with highlights)."""
    if not requests:
        raise RuntimeError("requests library required. Run: uv pip install requests")

    q = f'"{query}"' if exact and not (query.startswith('"') and query.endswith('"')) else query
    payload: Dict[str, Any] = {
        "query": q,
        "numResults": max(1, min(max_results, 100)),
        "type": "auto",
        "contents": {
            "highlights": {"maxCharacters": 400},
        },
    }
    if site:
        payload["includeDomains"] = [s.strip() for s in site.split(",") if s.strip()]
    if exclude:
        excl_domains: List[str] = []
        excl_terms: List[str] = []
        for item in (t.strip() for t in exclude.split(",") if t.strip()):
            if "." in item and " " not in item:
                excl_domains.append(item)
            else:
                excl_terms.append(item)
        if excl_domains:
            payload["excludeDomains"] = excl_domains
        if excl_terms:
            payload["query"] = payload["query"] + " " + " ".join(f"-{t}" for t in excl_terms)
    if start_iso := _start_date_iso(time_word):
        payload["startPublishedDate"] = start_iso
    if categories and categories.strip().lower() == "news":
        payload["category"] = "news"

    headers = {
        "Accept": "application/json",
        "Content-Type": "application/json",
        "x-api-key": api_key,
    }
    try:
        resp = requests.post(EXA_API_URL, json=payload, headers=headers, timeout=(5, 20))
        if resp.status_code in (401, 403):
            return [{"error": f"Exa API auth error {resp.status_code} (check EXA_API_KEY / credgoo exa)"}]
        if resp.status_code == 429:
            return [{"error": "Exa API rate limited (429)"}]
        resp.raise_for_status()
        raw_results = resp.json().get("results", [])
        out: List[Dict[str, Any]] = []
        for item in raw_results:
            highlights = item.get("highlights") or []
            snippet = " … ".join(
                re.sub(r"\s+", " ", h).strip()
                for h in highlights
                if isinstance(h, str) and h.strip()
            )
            if not snippet:
                snippet = re.sub(r"\s+", " ", item.get("text") or item.get("summary") or "").strip()
            out.append({
                "title": item.get("title") or item.get("url") or "No title",
                "url": item.get("url", ""),
                "content": snippet,
                "date": (item.get("publishedDate") or "").strip(),
                "source": "exa",
            })
        return filter_ads(out)
    except requests.RequestException as e:
        return [{"error": f"Exa API request failed: {_sanitize_error(e, api_key)}"}]
    except Exception as e:
        return [{"error": f"Exa API unexpected error ({type(e).__name__}): {_sanitize_error(e, api_key)}"}]


# =============================================================================
# Brave Search API (independent index: web, news, images, videos)
# =============================================================================

def search_brave(
    query: str,
    api_key: str,
    max_results: int = 10,
    site: Optional[str] = None,
    filetype: Optional[str] = None,
    inurl: Optional[str] = None,
    exclude: Optional[str] = None,
    exact: bool = False,
    time_letter: Optional[str] = None,
    categories: Optional[str] = None,
    region: str = "wt-wt",
    language: str = "en",
    page: int = 1,
) -> List[Dict[str, Any]]:
    """Search using Brave Search API (web, news, images, videos)."""
    if not requests:
        raise RuntimeError("requests library required. Run: uv pip install requests")

    cat = (categories or "").strip().lower()
    endpoint_map = {
        "news": f"{BRAVE_API_BASE}/news/search",
        "images": f"{BRAVE_API_BASE}/images/search",
        "videos": f"{BRAVE_API_BASE}/videos/search",
    }
    endpoint = endpoint_map.get(cat, f"{BRAVE_API_BASE}/web/search")

    q = _compose_operator_query(
        query, site=site, filetype=filetype, inurl=inurl, exclude=exclude, exact=exact,
    )
    params: Dict[str, Any] = {
        "q": q,
        "count": max(1, min(max_results, 20)),
    }
    if page > 1 and cat not in ("images",):
        params["offset"] = page - 1
    freshness_map = {"d": "pd", "w": "pw", "m": "pm", "y": "py"}
    if time_letter and time_letter in freshness_map:
        params["freshness"] = freshness_map[time_letter]
    if region and region != "wt-wt" and "-" in region:
        country = region.split("-")[0].upper()
        if len(country) == 2:
            params["country"] = country
    if language and cat not in ("images",):
        params["search_lang"] = language

    headers = {
        "Accept": "application/json",
        "X-Subscription-Token": api_key,
    }
    try:
        resp = requests.get(endpoint, params=params, headers=headers, timeout=(5, 15))
        if resp.status_code in (401, 403):
            return [{"error": f"Brave API auth error {resp.status_code} (check BRAVE_API_KEY / credgoo brave)"}]
        if resp.status_code == 429:
            return [{"error": "Brave API rate limited (429)"}]
        resp.raise_for_status()
        data = resp.json()

        if cat in ("news", "images", "videos"):
            raw = data.get("results", [])
        else:
            raw = (data.get("web") or {}).get("results", [])

        out: List[Dict[str, Any]] = []
        for item in raw[:max_results]:
            snippet = (
                item.get("description")
                or " ".join(item.get("extra_snippets") or [])
                or ""
            ).strip()
            meta = item.get("meta_url") or {}
            src = meta.get("hostname") or item.get("source") or "brave"
            out.append({
                "title": item.get("title") or item.get("url") or "No title",
                "url": item.get("url") or (item.get("properties") or {}).get("url", ""),
                "content": snippet,
                "date": (item.get("page_age") or item.get("age") or "").strip(),
                "source": src,
            })
        return filter_ads(out)
    except requests.RequestException as e:
        return [{"error": f"Brave API request failed: {_sanitize_error(e, api_key)}"}]
    except Exception as e:
        return [{"error": f"Brave API unexpected error ({type(e).__name__}): {_sanitize_error(e, api_key)}"}]


# =============================================================================
# Tavily API Search (AI-native search excerpts)
# =============================================================================

def search_tavily(
    query: str,
    api_key: str,
    max_results: int = 10,
    site: Optional[str] = None,
    exclude: Optional[str] = None,
    exact: bool = False,
    time_word: Optional[str] = None,
    categories: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Search using Tavily API (POST /search)."""
    if not requests:
        raise RuntimeError("requests library required. Run: uv pip install requests")

    q = f'"{query}"' if exact and not (query.startswith('"') and query.endswith('"')) else query
    payload: Dict[str, Any] = {
        "api_key": api_key,
        "query": q,
        "max_results": max(1, min(max_results, 20)),
        "topic": "news" if (categories and categories.strip().lower() == "news") else "general",
        "search_depth": "basic",
    }
    if site:
        payload["include_domains"] = [s.strip() for s in site.split(",") if s.strip()]
    if exclude:
        excl_domains = [t.strip() for t in exclude.split(",") if "." in t.strip() and " " not in t.strip()]
        if excl_domains:
            payload["exclude_domains"] = excl_domains
    if time_word in ("day", "week", "month", "year"):
        payload["time_range"] = time_word

    try:
        resp = requests.post(
            TAVILY_API_URL,
            json=payload,
            headers={"Accept": "application/json", "Content-Type": "application/json"},
            timeout=(5, 20),
        )
        if resp.status_code in (401, 403):
            return [{"error": f"Tavily API auth error {resp.status_code} (check TAVILY_API_KEY / credgoo tavily)"}]
        if resp.status_code == 429:
            return [{"error": "Tavily API rate limited (429)"}]
        resp.raise_for_status()
        out: List[Dict[str, Any]] = []
        for item in resp.json().get("results", []):
            out.append({
                "title": item.get("title") or item.get("url") or "No title",
                "url": item.get("url", ""),
                "content": (item.get("content") or "").strip(),
                "date": (item.get("published_date") or "").strip(),
                "source": "tavily",
            })
        return filter_ads(out)
    except requests.RequestException as e:
        return [{"error": f"Tavily API request failed: {_sanitize_error(e, api_key)}"}]
    except Exception as e:
        return [{"error": f"Tavily API unexpected error ({type(e).__name__}): {_sanitize_error(e, api_key)}"}]


# =============================================================================
# Duck API Search (requires token)
# =============================================================================

def search_duck(
    query: str,
    max_results: int = 10,
    site: Optional[str] = None,
    filetype: Optional[str] = None,
    inurl: Optional[str] = None,
    exclude: Optional[str] = None,
    exact: bool = False,
    timelimit: Optional[str] = None,
    region: str = "wt-wt",
    safesearch: str = "off",
    page: int = 1,
    backend: Optional[str] = None,
    bearer: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Search using Duck API (requires token)."""
    if not requests:
        raise RuntimeError("requests library required. Run: uv pip install requests")

    if not bearer:
        raise ValueError("Bearer token required. Set WEB_SEARCH_BEARER env var.")

    params: Dict[str, Any] = {
        "query": query,
        "max_results": max_results,
        "region": region,
        "safesearch": safesearch,
        "exact": str(exact).lower(),
        "page": page,
    }

    if site:
        params["site"] = site
    if filetype:
        params["filetype"] = filetype
    if inurl:
        params["inurl"] = inurl
    if exclude:
        params["exclude"] = exclude
    if timelimit:
        params["timelimit"] = timelimit
    if backend:
        # ddgs engine override: comma list (yahoo,brave) or "auto"
        params["backend"] = backend

    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {bearer}"
    }

    try:
        resp = requests.get(
            get_duck_search_url(), params=params, headers=headers, timeout=(5, 45),
        )
        if resp.status_code == 404:
            # Server raises 404 for a genuinely empty result set —
            # that's "no results", not an error.
            return []
        if resp.status_code == 502:
            # All upstream backends failed or the box-wide ddgs queue is
            # saturated — retrying immediately just deepens the queue.
            return [{"error": "Duck API error 502 (all upstream backends "
                              "failed or the ddgs queue is saturated). "
                              "Retry in a few seconds."}]
        resp.raise_for_status()
        return filter_ads(resp.json().get("results", []))
    except requests.RequestException as e:
        safe_msg = str(e).split("Authorization")[0].rstrip(": ,")
        host = urllib.parse.urlparse(get_duck_search_url()).netloc
        return [{"error": f"Duck API request failed ({host}): {safe_msg}"}]
    except Exception as e:
        return [{"error": f"Duck API unexpected error "
                         f"({type(e).__name__}): {e}"}]


def search_duck_news(
    topic: str,
    max_results: int = 10,
    timelimit: Optional[str] = None,
    region: str = "wt-wt",
    safesearch: str = "off",
    page: Optional[int] = None,
    backend: Optional[str] = None,
    bearer: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Search news via the Duck API /duck/news endpoint (requires token).

    Rows carry title/url/body/date/source. Server-side timelimit defaults
    to "m" (past month) when unset.
    """
    if not requests:
        raise RuntimeError("requests library required. Run: uv pip install requests")

    if not bearer:
        raise ValueError("Bearer token required. Set WEB_SEARCH_BEARER env var.")

    params: Dict[str, Any] = {
        "topic": topic,
        "max_results": max_results,
        "region": region,
        "safesearch": safesearch,
    }
    if timelimit:
        params["timelimit"] = timelimit
    if page:
        params["page"] = page
    if backend:
        params["backend"] = backend

    headers = {
        "Accept": "application/json",
        "Authorization": f"Bearer {bearer}",
    }

    try:
        resp = requests.get(
            get_duck_news_url(), params=params, headers=headers, timeout=(5, 45),
        )
        if resp.status_code == 404:
            return []
        if resp.status_code == 502:
            return [{"error": "Duck news API error 502 (all upstream backends "
                              "failed or the ddgs queue is saturated). "
                              "Retry in a few seconds."}]
        resp.raise_for_status()
        return filter_ads(resp.json().get("results", []))
    except requests.RequestException as e:
        safe_msg = str(e).split("Authorization")[0].rstrip(": ,")
        host = urllib.parse.urlparse(get_duck_news_url()).netloc
        return [{"error": f"Duck news API request failed ({host}): "
                         f"{safe_msg}"}]
    except Exception as e:
        return [{"error": f"Duck news API unexpected error "
                         f"({type(e).__name__}): {e}"}]


# =============================================================================
# SearXNG Search (public or private)
# =============================================================================

def search_searxng(
    query: str,
    max_results: int = 10,
    categories: Optional[str] = None,
    engines: Optional[str] = None,
    time_range: Optional[str] = None,
    language: str = "en",
    instance_url: Optional[str] = None,
    auth: Optional[str] = None,
) -> Dict[str, Any]:
    """Search using SearXNG (public or private instance)."""
    params = {
        "q": query,
        "format": "json",
        "language": language,
        "safesearch": 0,
    }

    if categories:
        params["categories"] = categories
    if engines:
        params["engines"] = engines
    if time_range:
        params["time_range"] = time_range

    # Try private instance first, then public instances
    instances_to_try = []
    if instance_url:
        instances_to_try.append(instance_url)
    instances_to_try.extend(PUBLIC_SEARXNG_INSTANCES)

    # SSL context: allow self-signed certs for private instances,
    # strict verification for public instances
    import ssl

    last_error: Optional[str] = None
    degraded: Optional[Dict[str, Any]] = None
    for i, instance in enumerate(instances_to_try):
        url = f"{instance}/search?{urllib.parse.urlencode(params)}"
        try:
            req = urllib.request.Request(url)
            if auth:
                req.add_header("Authorization", f"Basic {auth}")

            # Private instance (index 0 if configured) may have self-signed cert
            ssl_ctx = None
            if i == 0 and instance_url and instance == instance_url:
                ssl_ctx = ssl.create_default_context()
                ssl_ctx.check_hostname = False
                ssl_ctx.verify_mode = ssl.CERT_NONE

            with urllib.request.urlopen(req, timeout=15, context=ssl_ctx) as resp:
                data = json.loads(resp.read().decode())
                if "results" in data:
                    data["results"] = filter_ads(data["results"])[:max_results]
                    data["_instance"] = instance
                    if not data["results"] and data.get("unresponsive_engines"):
                        if degraded is None:
                            degraded = data
                        dead = ", ".join(e for e, _ in data["unresponsive_engines"])
                        last_error = f"{instance}: engines suspended ({dead})"
                        print(f"Warning: {instance}: all engines suspended "
                              f"({dead}) — trying next instance.", file=sys.stderr)
                        continue
                return data
        except Exception as exc:
            last_error = f"{instance}: {exc}"
            continue

    if degraded is not None:
        return degraded
    detail = f" — last error: {last_error}" if last_error else ""
    return {"error": f"SearXNG error: all {len(instances_to_try)} instances "
                     f"failed{detail}"}


# =============================================================================
# Dispatch & Fallback Helpers
# =============================================================================

def _duck_only_flags(args: argparse.Namespace) -> List[str]:
    """Flags only the Duck/Brave APIs support (SearXNG ignores them)."""
    return [f for f, v in (
        ("--site", args.site), ("--filetype", args.filetype),
        ("--inurl", args.inurl), ("--exclude", args.exclude),
        ("--exact", args.exact),
    ) if v]


def _extract_error(results: Union[List, Dict, None]) -> Optional[str]:
    """Return error string if results carry a backend error payload, else None."""
    if isinstance(results, dict) and "error" in results:
        return str(results["error"])
    if isinstance(results, list) and results and isinstance(results[0], dict) and "error" in results[0]:
        return str(results[0]["error"])
    return None


def _run_searxng_search(args: argparse.Namespace) -> Dict[str, Any]:
    """One SearXNG pass: private instance (if configured) first, then public."""
    creds = get_searxng_credentials()
    instance_url = creds["url"] if creds else None
    auth = None
    if creds and creds.get("user") and creds.get("pass"):
        auth = base64.b64encode(
            f"{creds['user']}:{creds['pass']}".encode()
        ).decode()
    return search_searxng(
        query=args.query,
        max_results=args.max,
        categories=args.categories,
        engines=args.engines,
        time_range=args.time_range or (args.timelimit[0] if args.timelimit else None),
        language=args.language,
        instance_url=instance_url,
        auth=auth,
    )


def _searxng_fallback(
    args: argparse.Namespace, results: List[Dict[str, Any]],
) -> Tuple[Any, bool]:
    """Fall back from a failed Duck API call to SearXNG (one attempt).

    A Duck error row is a backend OUTAGE, not "no results" — retry the query
    via SearXNG instead of giving up. Every error names its origin (Duck API
    vs SearXNG) so the failure trail stays readable.

    Returns (results, fell_back). results is None when both backends failed
    (both errors already printed to stderr, origin-labeled).
    """
    if not (results and isinstance(results[0], dict) and "error" in results[0]):
        return results, False

    duck_error = results[0]["error"]
    print(f"Warning: {duck_error}", file=sys.stderr)

    is_news = bool(args.categories and args.categories.strip() == "news")
    if not is_news:
        unsupported = _duck_only_flags(args)
        if unsupported:
            print(f"Warning: {', '.join(unsupported)} cannot carry over to "
                  f"SearXNG (Duck-only filters).", file=sys.stderr)
    print("Warning: falling back to SearXNG (private instance first, then "
          "public instances)...", file=sys.stderr)

    sx = _run_searxng_search(args)
    if isinstance(sx, dict) and "error" in sx:
        print(f"Error: Duck API failed first: {duck_error}", file=sys.stderr)
        print(f"Error: SearXNG fallback failed too: {sx['error']}", file=sys.stderr)
        return None, True
    return sx, True


def _run_backend(
    backend: str,
    args: argparse.Namespace,
    explicit: bool = False,
) -> Union[List[Dict[str, Any]], Dict[str, Any]]:
    """Execute one search against the named backend."""
    if backend == "exa":
        key = get_exa_api_key(refresh=explicit)
        if not key:
            return [{"error": "Exa API key not set (set EXA_API_KEY or credgoo exa)"}]
        return search_exa(
            query=args.query,
            api_key=key,
            max_results=args.max,
            site=args.site,
            exclude=args.exclude,
            exact=args.exact,
            time_word=_time_range_word(args),
            categories=args.categories,
        )

    if backend == "brave":
        key = get_brave_api_key(refresh=explicit)
        if not key:
            return [{"error": "Brave API key not set (set BRAVE_API_KEY or credgoo brave)"}]
        return search_brave(
            query=args.query,
            api_key=key,
            max_results=args.max,
            site=args.site,
            filetype=args.filetype,
            inurl=args.inurl,
            exclude=args.exclude,
            exact=args.exact,
            time_letter=_time_range_letter(args),
            categories=args.categories,
            region=args.region,
            language=args.language,
            page=args.page,
        )

    if backend == "tavily":
        key = get_tavily_api_key(refresh=explicit)
        if not key:
            return [{"error": "Tavily API key not set (set TAVILY_API_KEY or credgoo tavily)"}]
        return search_tavily(
            query=args.query,
            api_key=key,
            max_results=args.max,
            site=args.site,
            exclude=args.exclude,
            exact=args.exact,
            time_word=_time_range_word(args),
            categories=args.categories,
        )

    if backend == "duck":
        if not get_duck_api_url():
            return [{"error": "Duck API error: DUCK_API_URL not configured"}]
        bearer = get_bearer_token()
        if not bearer:
            return [{"error": "Duck API error: WEB_SEARCH_BEARER not set"}]
        duck_timelimit = _time_range_letter(args)
        if args.categories and args.categories.strip() == "news":
            news_flags = _duck_only_flags(args)
            if news_flags:
                print(f"Warning: {', '.join(news_flags)} ignored "
                      f"(not supported for news).", file=sys.stderr)
            return search_duck_news(
                topic=args.query,
                max_results=args.max,
                timelimit=duck_timelimit,
                region=args.region,
                page=args.page if args.page > 1 else None,
                backend=args.backend,
                bearer=bearer,
            )
        return search_duck(
            query=args.query,
            max_results=args.max,
            site=args.site,
            filetype=args.filetype,
            inurl=args.inurl,
            exclude=args.exclude,
            exact=args.exact,
            timelimit=duck_timelimit,
            region=args.region,
            backend=args.backend,
            bearer=bearer,
        )

    duck_only = _duck_only_flags(args)
    if duck_only:
        print(f"Warning: {', '.join(duck_only)} ignored (SearXNG does not support these filters).", file=sys.stderr)
    return _run_searxng_search(args)


# =============================================================================
# Output Formatting
# =============================================================================

def format_results(results: Union[List, Dict], backend: str, query: str, limit: int = 10, verbose: bool = False) -> str:
    """Format search results as markdown."""
    if isinstance(results, dict) and "error" in results:
        return f"**Error:** {results['error']}"
    if isinstance(results, list) and results and "error" in results[0]:
        return f"**Error:** {results[0]['error']}"

    items = results if isinstance(results, list) else results.get("results", [])
    if not items:
        if isinstance(results, dict) and results.get("unresponsive_engines"):
            dead = ", ".join(e for e, _ in results["unresponsive_engines"])
            where = results.get("_instance", "the instance")
            return (f"No results found for '{query}'.\n\n"
                    f"⚠ Instance degraded ({where}): all queried engines "
                    f"suspended — {dead}. Not a query miss; engines usually "
                    f"recover after their suspension window.")
        return f"No results found for '{query}'."

    lines = [f"# Results for '{query}'\n"]

    if verbose and isinstance(results, dict) and "_instance" in results:
        lines.append(f"_Instance: {results['_instance']}_\n")

    for i, r in enumerate(items[:limit], 1):
        title = r.get("title", "No title")
        url = r.get("href") or r.get("url", "")
        snippet = r.get("body") or r.get("content", "") or ""
        source = r.get("engine") or r.get("source") or ""
        date = (r.get("date") or "").strip()

        lines.append(f"{i}. [**{title}**]({url})")
        if date:
            lines.append(f"   _{date[:10]}_")
        if snippet:
            if len(snippet) > 200:
                snippet = snippet[:197] + "..."
            lines.append(f"   {snippet}")
        if source:
            lines.append(f"   _Source: {source}_")
        lines.append("")

    return "\n".join(lines)


# =============================================================================
# Main
# =============================================================================

def main() -> None:
    """CLI entrypoint for web-search."""
    parser = argparse.ArgumentParser(
        description="Web search — auto-detects the ideal available backend (Exa/Brave/Tavily/Duck/SearXNG)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  %(prog)s "react hooks tutorial"
  %(prog)s "python async" --site github.com --max 20
  %(prog)s "cats" --categories images
  %(prog)s "AI news" --categories news --time-range day
  %(prog)s "error fix" --exact

Backends (auto-detected from env / credgoo):
  - Exa:     EXA_API_KEY or `credgoo exa` (neural+keyword hybrid + highlights)
  - Brave:   BRAVE_API_KEY or `credgoo brave` (independent web/news/images/videos)
  - Tavily:  TAVILY_API_KEY or `credgoo tavily` (AI excerpts + news)
  - Duck:    WEB_SEARCH_BEARER + DUCK_API_URL (advanced filters + news)
  - SearXNG: Private (`credgoo searx`) or public instances (zero-config fallback)
        """
    )

    parser.add_argument("query", help="Search query")
    parser.add_argument("--max", type=int, default=10, help="Max results (default: 10)")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parser.add_argument("--verbose", "-v", action="store_true", help="Show backend info")

    # Filters
    parser.add_argument("--site", help="Filter by domain")
    parser.add_argument("--filetype", help="Filter by file type (pdf, txt, etc.)")
    parser.add_argument("--inurl", help="Filter by URL fragment")
    parser.add_argument("--exclude", help="Comma-separated terms/domains to exclude")
    parser.add_argument("--exact", action="store_true", help="Exact phrase match")
    parser.add_argument("--timelimit", "--time-limit", choices=["d", "w", "m", "y"],
                        help="Time filter shorthand: d/w/m/y")
    parser.add_argument("--region", default="wt-wt", help="Region (e.g., us-en, de-de)")
    parser.add_argument("--page", type=int, default=1, help="Results page")

    # Category / SearXNG options
    parser.add_argument("--categories", help="Category (images, news, videos)")
    parser.add_argument("--engines", help="Comma-separated SearXNG engines")
    parser.add_argument("--time-range", choices=["day", "week", "month", "year"],
                        help="Time range (day/week/month/year)")
    parser.add_argument("--language", default="en", help="Search language (e.g., en, de, ja)")

    # Backend selection
    parser.add_argument("--exa", action="store_true", help="Force Exa API")
    parser.add_argument("--brave", action="store_true", help="Force Brave Search API")
    parser.add_argument("--tavily", action="store_true", help="Force Tavily API")
    parser.add_argument("--api", action="store_true", help="Force Duck API")
    parser.add_argument("--searxng", action="store_true", help="Force SearXNG")
    parser.add_argument("--backend", help="Duck API ddgs engine override: comma "
                        "list (yahoo,brave) or 'auto' (Duck backend only)")

    args = parser.parse_args()

    if not args.query or not args.query.strip():
        print("Error: query must not be empty", file=sys.stderr)
        sys.exit(1)

    explicit = bool(args.exa or args.brave or args.tavily or args.api or args.searxng)
    env_targeted_duck = _env_backends().get("duck", False) and not any(
        _env_backends().get(b, False) for b in ("exa", "brave", "tavily")
    )
    candidates = select_backend_order(args)
    backend = candidates[0]

    # Preserve loud upfront errors when --api is requested without config
    if args.api and not get_duck_api_url():
        print("Error: DUCK_API_URL not configured. Set the env var or add a "
              "credgoo key (DUCK_API_URL), or use --searxng for public search.",
              file=sys.stderr)
        sys.exit(1)
    if args.api and not get_bearer_token():
        print("Error: WEB_SEARCH_BEARER not set. Use --searxng for public search.", file=sys.stderr)
        sys.exit(1)

    if args.verbose:
        print(f"# Backend: {backend}", file=sys.stderr)

    results: Union[List[Dict[str, Any]], Dict[str, Any], None] = None
    if backend == "duck" and (explicit or env_targeted_duck or candidates == ["duck", "searxng"]):
        results = _run_backend("duck", args, explicit=explicit)
        if isinstance(results, list):
            results, fell_back = _searxng_fallback(args, results)
            if results is None:
                sys.exit(1)
            if fell_back:
                backend = "searxng"
                if args.verbose:
                    print("# Backend: searxng (fallback)", file=sys.stderr)
    elif explicit:
        results = _run_backend(backend, args, explicit=True)
    else:
        # Auto-detect chain: try candidates in ideal order; fall back loudly on outage.
        errors: List[str] = []
        for idx, cand in enumerate(candidates):
            if idx > 0 and args.verbose:
                print(f"# Backend: {cand} (fallback)", file=sys.stderr)
            res = _run_backend(cand, args, explicit=False)
            err = _extract_error(res)
            if err is None:
                results = res
                backend = cand
                break
            errors.append(err)
            if idx + 1 < len(candidates):
                next_b = candidates[idx + 1]
                print(f"Warning: {err}", file=sys.stderr)
                if next_b == "searxng":
                    print("Warning: falling back to SearXNG (private instance first, then "
                          "public instances)...", file=sys.stderr)
                else:
                    print(f"Warning: falling back to {next_b}...", file=sys.stderr)
        if results is None:
            for e in errors:
                print(f"Error: {e}", file=sys.stderr)
            sys.exit(1)

    err = _extract_error(results)
    if err is not None:
        print(f"Error: {err}", file=sys.stderr)
        sys.exit(1)

    if args.json:
        if isinstance(results, dict) and "_instance" in results:
            del results["_instance"]
        print(json.dumps(results, indent=2))
    else:
        print(format_results(results, backend, args.query, args.max, args.verbose))


if __name__ == "__main__":
    main()
