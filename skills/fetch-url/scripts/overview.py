"""Readable text of overview pages: front pages, listings, search results.

Article extractors look for one main text and drop most of such a page. This
keeps every heading, list entry, paragraph and link outside the navigation, as
Markdown with absolute links. Standard library only.
"""
import re
from html.parser import HTMLParser
from typing import Dict, List, Optional, Set, Tuple
from urllib.parse import urljoin

_SKIP = {"script", "style", "noscript", "template", "svg", "head", "nav", "footer", "aside",
         "form", "button", "select", "iframe", "dialog", "canvas", "video", "audio"}
_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}
_BLOCK = {"p", "div", "section", "article", "main", "header", "ul", "ol", "li", "dl", "dt", "dd", "table", "tr",
          "blockquote", "pre", "figure", "figcaption", "h1", "h2", "h3", "h4", "h5", "h6", "body", "address"}
_HEADING = {"h1": "# ", "h2": "## ", "h3": "### ", "h4": "#### ", "h5": "#### ", "h6": "#### "}
_SPACE = re.compile(r"\s+")


class _Overview(HTMLParser):
    def __init__(self, url: str) -> None:
        super().__init__(convert_charrefs=True)
        self.url = url
        self.lines: List[str] = []
        self.seen: Set[str] = set()
        self.text: List[str] = []
        self.prefix = ""
        self.link: Optional[Tuple[str, int]] = None     # target, start in self.text
        self.skip: List[str] = []                       # open tags inside a skipped element

    def _flush(self) -> None:
        self._end_link()
        line = _SPACE.sub(" ", "".join(self.text)).strip(" |")
        self.text = []
        prefix, self.prefix = self.prefix, ""
        # The same teaser is often there twice (desktop and mobile).
        if re.search(r"\w", line) and (len(line) < 25 or line not in self.seen):
            self.seen.add(line)
            if not self.lines or self.lines[-1] != prefix + line:
                self.lines.append(prefix + line)

    def _end_link(self) -> None:
        if self.link is None:
            return
        target, start = self.link
        self.link = None
        label = _SPACE.sub(" ", "".join(self.text[start:])).strip()
        del self.text[start:]
        if label:
            self.text.append(f" [{label}]({target}) " if target else f" {label} ")

    def handle_starttag(self, tag: str, attrs: List[Tuple[str, Optional[str]]]) -> None:
        a: Dict[str, str] = {k: v or "" for k, v in attrs}
        if self.skip:
            if tag not in _VOID:
                self.skip.append(tag)
            return
        hidden = "hidden" in a or a.get("aria-hidden") == "true" or re.search(r"display:\s*none", a.get("style", ""))
        if (tag in _SKIP or hidden) and tag not in _VOID:
            self.skip.append(tag)
            return
        if tag == "a":
            self._end_link()
            href = a.get("href", "").strip()
            usable = href and not href.startswith(("#", "javascript:", "mailto:", "tel:"))
            self.link = (urljoin(self.url, href) if usable else "", len(self.text))
        elif tag == "br":
            self.text.append(" ")
        elif tag in ("td", "th"):
            self.text.append(" | ")
        elif tag in _BLOCK:
            if self.link is not None:
                self.text.append(" ")       # a teaser wrapped in one link stays one line
                self.prefix = self.prefix or _HEADING.get(tag, "")
                return
            prefix = self.prefix
            if "".join(self.text).strip():
                self._flush()
                prefix = ""
            self.prefix = _HEADING.get(tag) or ("- " if tag == "li" else prefix)

    def handle_endtag(self, tag: str) -> None:
        if self.skip:
            if tag in self.skip:            # tolerate unclosed inner tags
                while self.skip.pop() != tag:
                    pass
            return
        if tag == "a":
            self._end_link()
        elif tag in _BLOCK:
            if self.link is not None:
                self.text.append(" ")
            else:
                self._flush()
        else:
            self.text.append("" if tag in ("b", "strong", "i", "em", "span", "code", "sup", "sub") else " ")

    def handle_data(self, data: str) -> None:
        if not self.skip:
            self.text.append(data)

    def result(self) -> str:
        """The collected lines; list entries stay together, the rest is spaced."""
        self.close()
        self.skip = []
        self._flush()
        out: List[str] = []
        for line in self.lines:
            if out and not (line.startswith("- ") and out[-1].startswith("- ")):
                out.append("")
            out.append(line)
        return "\n".join(out)


def overview(html: str, url: str) -> str:
    """Return the text of an overview page as Markdown with absolute links."""
    parser = _Overview(url)
    parser.feed(html)
    return parser.result()


def words(markdown: str) -> int:
    """Number of words in Markdown, link targets not counted."""
    return len(re.findall(r"\w{2,}", re.sub(r"\]\([^)]*\)", "] ", markdown)))


def is_article(markdown: str) -> bool:
    """Whether extracted text reads like an article: several real paragraphs."""
    return sum(1 for block in markdown.split("\n\n") if words(block) >= 35) >= 3


def misses_most(extract: str, whole: str) -> bool:
    """Whether an article extract left out most of an overview page.

    Measured 2026-12 on 26 pages: articles keep 71-117 % of the text outside the
    navigation, front pages and listings 13-59 %.
    """
    kept, total = words(extract), words(whole)
    return kept < 0.3 * total or (kept < 0.7 * total and not is_article(extract))
