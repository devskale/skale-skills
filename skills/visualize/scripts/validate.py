#!/usr/bin/env python3
"""One-file gate for visualize pages: the HTML is the only artifact.

What the page loads (scripts, styles, images, media, CSS urls, JS imports) must be inline
or come from a popular public CDN. A plain ``<a href>`` is navigation and never counts;
neither do HTML comments or markup shown as text in ``<code>``/``<pre>``.

Also fails on unfilled ``{{placeholders}}``. Files under ``templates/`` are exempt: they
are where the placeholders come from.

Exit codes: 0 = one file, 1 = findings, 2 = usage or unreadable file.
"""

from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from pathlib import Path

KNOWN_CDNS = ("cdn.tailwindcss.com", "cdn.jsdelivr.net", "unpkg.com",
              "cdnjs.cloudflare.com", "esm.sh", "cdn.skypack.dev",
              "fonts.googleapis.com", "fonts.gstatic.com", "cdn.plot.ly")
SRC_TAGS = {"script", "img", "source", "iframe", "audio", "video", "embed", "track", "input"}
NAV_RELS = {"canonical", "alternate", "author", "license", "me", "next", "prev", "help"}
CODE_TAGS = {"code", "pre", "samp", "kbd"}
PLACEHOLDER = re.compile(r"\{\{[^}]{1,80}\}\}")
CSS_IMPORT = re.compile(r"@import\s+(?:url\(\s*)?[\"']?([^)\"';\s]+)")
CSS_URL = re.compile(r"url\(\s*[\"']?([^\"')]+)[\"']?\s*\)")
JS_IMPORTS = (re.compile(r"\bimport\s*[\"']([^\"']+)[\"']"),
              re.compile(r"\bimport\s+[^\"';]*?\bfrom\s*[\"']([^\"']+)[\"']"),
              re.compile(r"\bimport\s*\(\s*[\"']([^\"']+)[\"']"))


class Page(HTMLParser):
    """Collects what the page loads, and its placeholders in and outside code samples."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.refs: list[tuple[str, str]] = []
        self.placeholders: list[str] = []
        self.code_placeholders: list[str] = []
        self._raw = ""            # "script" or "style" while inside one
        self._raw_text: list[str] = []
        self._code = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: (v or "") for k, v in attrs}
        for value in a.values():
            self.placeholders += PLACEHOLDER.findall(value)
        if tag in SRC_TAGS and "src" in a:
            self.refs.append(("src", a["src"]))
        if tag in ("img", "source") and "srcset" in a:
            # a comma inside a data: URI is not a separator; commas between candidates have a space
            self.refs += [("srcset", c.split()[0]) for c in re.split(r",\s+", a["srcset"]) if c.strip()]
        if tag == "video" and "poster" in a:
            self.refs.append(("poster", a["poster"]))
        if tag == "object" and "data" in a:
            self.refs.append(("object data", a["data"]))
        if tag == "link" and not NAV_RELS & set(a.get("rel", "").lower().split()):
            self.refs.append(("link href", a.get("href", "")))
        if tag in ("image", "use"):
            self.refs.append((f"svg {tag}", a.get("href") or a.get("xlink:href", "")))
        self.css(a.get("style", ""))
        if tag in CODE_TAGS:
            self._code += 1
        if tag in ("script", "style"):
            self._raw, self._raw_text = tag, []

    def handle_endtag(self, tag: str) -> None:
        if tag in CODE_TAGS and self._code:
            self._code -= 1
        if tag == self._raw:
            self.close_raw()

    def handle_data(self, data: str) -> None:
        if self._raw:
            self._raw_text.append(data)
        else:
            (self.code_placeholders if self._code else self.placeholders).extend(PLACEHOLDER.findall(data))

    def close_raw(self) -> None:
        """Check the script or style block that just ended."""
        text = "".join(self._raw_text)
        self.placeholders += PLACEHOLDER.findall(text)
        if self._raw == "style":
            self.css(text)
        elif self._raw == "script":
            self.refs += [("js import", m) for rx in JS_IMPORTS for m in rx.findall(text)]
        self._raw = ""

    def css(self, text: str) -> None:
        """Collect what CSS loads; comments do not load anything."""
        text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)
        self.refs += [("css @import", m) for m in CSS_IMPORT.findall(text)]
        self.refs += [("css url()", m) for m in CSS_URL.findall(text)]


def parse(path: Path) -> Page:
    """Parse a page; an unclosed script or style block is still checked."""
    page = Page()
    page.feed(path.read_text(encoding="utf-8", errors="replace"))
    page.close()
    page.close_raw()
    return page


def problem(kind: str, ref: str) -> str | None:
    """Return the finding for one reference, or None if it is fine."""
    ref = ref.strip()
    if not ref or ref.lower().startswith(("#", "data:", "blob:", "about:")):
        return None
    m = re.match(r"(?:https?:)?//([^/:?#]+)", ref, re.I)
    if not m:
        return f"local file reference in {kind} (breaks the single file): {ref}"
    host = m.group(1).lower()
    if any(host == c or host.endswith("." + c) for c in KNOWN_CDNS):
        return None
    return f"unknown external {kind}: {ref}"


def unfilled(page: Page) -> list[str]:
    """Placeholders left in the page.

    A ``{{ name }}`` inside a code sample is usually content (Jinja, Vue, Handlebars), so there
    only the ones our own templates carry in code count.
    """
    ours: set[str] = set()
    if page.code_placeholders:
        for template in (Path(__file__).resolve().parent.parent / "templates").glob("*.html"):
            ours.update(parse(template).code_placeholders)
    found = page.placeholders + [p for p in page.code_placeholders if p in ours]
    return list(dict.fromkeys(found))


def main() -> int:
    """CLI entry: validate one file."""
    if len(sys.argv) != 2:
        print("usage: validate <file.html>", file=sys.stderr)
        return 2
    path = Path(sys.argv[1])
    try:
        page = parse(path)
    except OSError as err:
        print(f"visualize validate: {err}", file=sys.stderr)
        return 2
    bad = [p for kind, ref in page.refs if (p := problem(kind, ref))]
    if "/templates/" not in str(path.resolve()).replace("\\", "/"):
        left = unfilled(page)
        if left:
            bad.append("unfilled template placeholder(s): " + ", ".join(left[:5]))
    if not bad:
        print(f"visualize validate: OK — one file ({path.stat().st_size} bytes; content inline, CDN deps allowed)")
        return 0
    print("visualize validate: FAILED:")
    for line in dict.fromkeys(bad):
        print("  - " + line)
    print("References: inline them or use a popular CDN (" + ", ".join(KNOWN_CDNS[:5]) + ", …); local files always fail.")
    print("Placeholders: fill every {{…}} with real content.")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
