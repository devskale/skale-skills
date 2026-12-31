"""Local PDF -> Markdown with pdfplumber: headings, tables, columns, paragraphs.

Text layer only, no OCR, no ML, no upload. The rules prefer plain text over a
wrong guess: what is not clearly a heading or a table stays a paragraph. Only
running headers and footers and sideways text (margin stamps, axis labels) are
dropped.
"""
from __future__ import annotations

import logging
import math
import os
import re
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from typing import Any, Dict, List, Optional, Tuple

import pdfplumber

# broken colour operators and the like: noise, the text is read all the same
logging.getLogger("pdfminer").setLevel(logging.ERROR)

Word = Dict[str, Any]
Line = List[Word]
Block = Tuple[str, Any]          # ("line", Line) or ("table", rows)

PARALLEL_FROM = 16               # pages; below that starting workers costs more
BULLET_RE = re.compile(r"^([•▪■●◦‣–—*-]|\(?\d{1,2}[.)]|\(?[a-z]\))\s+\S")
LEADER_RE = re.compile(r"(?:\s*\.){4,}\s*")


# ---- words and lines ---------------------------------------------------------

def _upright(page: Any) -> Any:
    """The page without sideways text, unless the page itself is sideways."""
    turned = sum(not c["upright"] for c in page.chars)
    if not turned or turned > 0.3 * len(page.chars):
        return page
    return page.filter(lambda o: o["object_type"] != "char" or o["upright"])


def _words(page: Any) -> List[Word]:
    """Words of a page with size and font."""
    return page.dedupe_chars().extract_words(
        x_tolerance_ratio=0.15, y_tolerance=2, extra_attrs=["size", "fontname"],
        keep_blank_chars=False)


def _lines(words: List[Word]) -> List[Line]:
    """Group words into lines by vertical overlap, each sorted left to right."""
    out: List[Line] = []
    for w in sorted(words, key=lambda w: (w["top"] + w["bottom"], w["x0"])):
        mid = (w["top"] + w["bottom"]) / 2
        for line in out[-4:]:
            ref = max(line, key=lambda x: x["size"])
            if ref["top"] <= mid <= ref["bottom"] or w["top"] <= (ref["top"] + ref["bottom"]) / 2 <= w["bottom"]:
                line.append(w)
                break
        else:
            out.append([w])
    for line in out:
        line.sort(key=lambda w: w["x0"])
    return out


def _text(words: Line) -> str:
    return " ".join(w["text"] for w in words)


def _size(line: Line) -> float:
    c: Counter = Counter()
    for w in line:
        c[round(w["size"], 1)] += len(w["text"])
    return c.most_common(1)[0][0]


def _bold(line: Line) -> bool:
    return all(re.search(r"bold|black|heavy|medi|semib|demi", w["fontname"], re.I) for w in line)


# ---- reading order -----------------------------------------------------------

def _prose(words: Line) -> bool:
    """Mostly words, not the numbers of a wide table."""
    return sum(bool(re.search(r"[^\W\d_]{2}", w["text"])) for w in words) >= 0.6 * len(words)


def _gutter(lines: List[Line], width: float) -> Optional[float]:
    """x of the gap between two text columns, or None for a one-column page."""
    if len(lines) < 12:
        return None
    best: Tuple[int, float] = (0, 0.0)
    for x in range(int(width * 0.38), int(width * 0.62), 3):
        split = 0
        for line in lines:
            left = [w for w in line if w["x1"] <= x + 3]
            right = [w for w in line if w["x0"] >= x - 3]
            if (len(left) + len(right) == len(line) and len(left) >= 3 and len(right) >= 3
                    and right[0]["x0"] - left[-1]["x1"] >= 8 and _prose(left) and _prose(right)):
                split += 1
        if split > best[0]:
            best = (split, float(x))
    return best[1] if best[0] >= max(8, 0.35 * len(lines)) else None


def _reading_order(words: List[Word], width: float) -> List[List[Line]]:
    """Split a page into regions that are read one after the other."""
    lines = _lines(words)
    x = _gutter(lines, width)
    if x is None:
        return [lines]
    regions: List[List[Line]] = []
    left: List[Word] = []
    right: List[Word] = []

    def flush() -> None:
        for side in (left, right):
            if side:
                regions.append(_lines(side))
        left.clear()
        right.clear()

    for line in lines:
        lw = [w for w in line if (w["x0"] + w["x1"]) / 2 <= x]
        rw = [w for w in line if (w["x0"] + w["x1"]) / 2 > x]
        if lw and rw and rw[0]["x0"] - lw[-1]["x1"] < 6:       # runs across the gutter
            flush()
            regions.append([line])
        else:
            left.extend(lw)
            right.extend(rw)
    flush()
    return regions


# ---- tables ------------------------------------------------------------------

def _cells(words: List[Word], cuts: List[float]) -> List[str]:
    cols: List[List[str]] = [[] for _ in range(len(cuts) + 1)]
    for w in words:
        mid = (w["x0"] + w["x1"]) / 2
        cols[sum(mid > c for c in cuts)].append(w["text"])
    return [LEADER_RE.sub("", " ".join(c)).strip() for c in cols]


def _cuts(lines: List[Line], min_gap: float) -> List[float]:
    """Column borders: vertical gaps that (almost) no line writes across."""
    x0 = min(w["x0"] for ln in lines for w in ln)
    x1 = max(w["x1"] for ln in lines for w in ln)
    allowed = len(lines) // 4 if len(lines) >= 4 else 0        # spanning header cells
    hits = [0] * (int(x1) - int(x0) + 1)
    for ln in lines:
        covered = {x for w in ln if not LEADER_RE.fullmatch(w["text"])
                   for x in range(int(w["x0"]), math.ceil(w["x1"]))}
        for x in covered:
            if x - int(x0) < len(hits):
                hits[x - int(x0)] += 1
    cuts: List[float] = []
    i = 0
    while i < len(hits):
        j = i
        while j < len(hits) and hits[j] <= allowed:
            j += 1
        if i > 0 and j < len(hits) and j - i >= min_gap:
            low = min(hits[i:j])
            quiet = [k for k in range(i, j) if hits[k] == low]
            cuts.append(int(x0) + quiet[len(quiet) // 2] + 0.5)
        i = max(j, i + 1)
    return cuts


def _good(rows: List[List[str]]) -> bool:
    """Whether rows look like a table rather than a box or a figure."""
    if len(rows) < 2 or max(len(r) for r in rows) < 2 or len(rows) * max(len(r) for r in rows) < 6:
        return False
    filled = sum(1 for r in rows for c in r if c)
    return (filled >= 0.35 * sum(len(r) for r in rows)
            and sum(1 for r in rows if sum(bool(c) for c in r) >= 2) >= max(2, len(rows) // 2))


def _ruled_tables(page: Any, words: List[Word]) -> List[Tuple[Tuple[float, ...], List[List[str]]]]:
    """Tables with drawn cells, then tables between long horizontal rules."""
    found: List[Tuple[Tuple[float, ...], List[List[str]]]] = []
    for t in page.find_tables():
        rows = [[re.sub(r"\s+", " ", c or "").strip() for c in r] for r in t.extract(x_tolerance_ratio=0.15)]
        inside = [w for w in words if _in(w, t.bbox)]
        got = sum(len(c.replace(" ", "")) for r in rows for c in r)
        if _good(rows) and got >= 0.98 * sum(len(w["text"]) for w in inside):
            found.append((t.bbox, rows))
    rules: Dict[Tuple[int, int], List[float]] = {}
    for e in page.edges:
        if e["orientation"] == "h" and e["x1"] - e["x0"] > 80:
            rules.setdefault((round(e["x0"] / 4), round(e["x1"] / 4)), []).append(e["top"])
    for (a, b), tops in rules.items():
        ys = sorted(set(round(t) for t in tops))
        if len(ys) < 3:
            continue
        box = (a * 4 - 4, ys[0] - 1, b * 4 + 4, ys[-1] + 1)
        if any(_overlap(box, f[0]) for f in found):
            continue
        inside = [w for w in words if _in(w, box)]
        lines = _lines(inside)
        if len(lines) < 2:
            continue
        rows = [_cells(ln, _cuts(lines, 4)) for ln in lines]
        if _good(rows):
            found.append((box, rows))
    return found


def _in(w: Word, box: Tuple[float, ...]) -> bool:
    return box[0] <= (w["x0"] + w["x1"]) / 2 <= box[2] and box[1] <= (w["top"] + w["bottom"]) / 2 <= box[3]


def _overlap(a: Tuple[float, ...], b: Tuple[float, ...]) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def _segments(line: Line) -> int:
    n = 1
    for p, w in zip(line, line[1:]):
        n += w["x0"] - p["x1"] > max(9.0, 1.1 * w["size"]) or bool(LEADER_RE.fullmatch(w["text"]))
    return n


def _numeric_tables(lines: List[Line]) -> List[Block]:
    """Turn runs of aligned number rows without rules into tables."""
    out: List[Block] = []
    i = 0
    while i < len(lines):
        j = i
        while j < len(lines) and _segments(lines[j]) >= 2:
            j += 1
        run = lines[i:j]
        if len(run) >= 3:
            rows = [_cells(ln, _cuts(run, 7)) for ln in run]
            tail = [c for r in rows for c in r[1:] if c]
            if _good(rows) and tail and sum(bool(re.search(r"\d", c)) for c in tail) >= 0.6 * len(tail):
                out.append(("table", rows))
                i = j
                continue
        for ln in lines[i:max(j, i + 1)]:
            out.append(("line", ln))
        i = max(j, i + 1)
    return out


def _markdown_table(rows: List[List[str]]) -> str:
    n = max(len(r) for r in rows)
    keep = [k for k in range(n) if any(k < len(r) and r[k] for r in rows)]
    body = [[(r[k] if k < len(r) else "").replace("|", "\\|") for k in keep] for r in rows]
    out = ["| " + " | ".join(r) + " |" for r in body]
    out.insert(1, "|" + " --- |" * len(keep))
    return "\n".join(out)


# ---- pages -------------------------------------------------------------------

def _page_blocks(page: Any) -> Dict[str, Any]:
    """Blocks of one page in reading order, plus what the document needs to know."""
    page = _upright(page)
    words = _words(page)
    tables = _ruled_tables(page, words)
    rest = [w for w in words if not any(_in(w, box) for box, _ in tables)]
    # a marker word keeps each ruled table at its place in the reading order
    for k, (box, _) in enumerate(tables):
        rest.append({"text": "", "table": k, "x0": box[0], "x1": box[2], "top": box[1], "bottom": box[3],
                     "size": 0.1, "fontname": ""})
    blocks: List[Block] = []
    for region in _reading_order(rest, float(page.width)):
        plain: List[Line] = []
        for line in region:
            marks = [w for w in line if "table" in w]
            text = [w for w in line if "table" not in w]
            if text:
                plain.append(text)
            if marks:
                blocks.extend(_numeric_tables(plain))
                plain = []
                blocks.extend(("table", tables[m["table"]][1]) for m in marks)
        blocks.extend(_numeric_tables(plain))
    sizes: Counter = Counter()
    for w in words:
        sizes[round(w["size"] * 2) / 2] += len(w["text"])
    slim = [(k, v if k == "table" else
             {"text": LEADER_RE.sub(" … ", _text(v)).strip(), "size": _size(v), "bold": _bold(v), "x0": v[0]["x0"],
              "top": min(w["top"] for w in v), "bottom": max(w["bottom"] for w in v)}) for k, v in blocks]
    return {"blocks": slim, "sizes": sizes, "height": float(page.height)}


def _read(path: str, numbers: List[int]) -> List[Dict[str, Any]]:
    """Analyse the given pages (0-based); runs in a worker process."""
    out = []
    with pdfplumber.open(path) as pdf:
        for n in numbers:
            out.append(_page_blocks(pdf.pages[n]))
            pdf.pages[n].close()
    return out


def _edge_key(b: Dict[str, Any], height: float) -> Optional[str]:
    if b["bottom"] < 0.09 * height or b["top"] > 0.91 * height:
        return re.sub(r"\d+", "#", b["text"])
    return None


def _join(lines: List[str]) -> str:
    """Join the lines of a paragraph, undoing hyphenation."""
    text = lines[0]
    for nxt in lines[1:]:
        if re.search(r"[^\W\d_]-$", text) and re.match(r"[a-zäöüß]", nxt) \
                and not re.match(r"(und|oder|bzw|and|or)\b", nxt):
            text = text[:-1] + nxt
        else:
            text += " " + nxt
    return text


def _level(para: List[Dict[str, Any]], body: float, levels: Dict[float, int], before: float) -> int:
    """Heading level of a paragraph, 0 for ordinary text."""
    text = " ".join(b["text"] for b in para)
    if (len(para) > 3 or len(text) > 150 or re.search(r"[.,;:]$", text) or "…" in text
            or len(re.findall(r"[^\W\d_]{2,}", text)) < 1 or re.match(r"[a-zäöüß(]", text)):
        return 0
    size = max(round(b["size"] * 2) / 2 for b in para)
    if size in levels:
        return levels[size]
    if all(b["bold"] for b in para) and size >= body - 0.5 and before > 0.6 * size and len(para) <= 2:
        return min(6, max(levels.values(), default=1) + 1)
    return 0


def _render(page: Dict[str, Any], body: float, levels: Dict[float, int], running: set) -> str:
    out: List[str] = []
    para: List[Dict[str, Any]] = []
    before = 99.0

    def flush() -> None:
        if para:
            text = _join([b["text"] for b in para])
            level = _level(para, body, levels, before)
            out.append("#" * level + " " + text if level else re.sub(r"^[•▪■●◦‣]\s*", "- ", text))
            para.clear()

    for kind, b in page["blocks"]:
        if kind == "table":
            flush()
            out.append(_markdown_table(b))
            before = 99.0
            continue
        if not b["text"] or _edge_key(b, page["height"]) in running:
            continue
        if para:
            prev = para[-1]
            gap = b["top"] - prev["bottom"]
            goes_on = (-b["size"] < gap < 1.3 * b["size"] and re.match(r"[a-zäöüß(]", b["text"])
                       and not re.search(r"[.:;!?]$", prev["text"]) and abs(prev["size"] - b["size"]) < 0.6)
            if not goes_on and (gap > 0.75 * b["size"] or gap < -b["size"] or abs(prev["size"] - b["size"]) > 1.2
                    or BULLET_RE.match(b["text"]) or (prev["bold"] != b["bold"] and gap > 0.45 * b["size"])):
                flush()
                before = gap if gap > -b["size"] else 99.0
        para.append(b)
    flush()
    return "\n\n".join(out)


def convert(path: str) -> Tuple[str, int]:
    """Convert a PDF with a text layer.

    Args:
        path: The PDF file.

    Returns:
        The Markdown (empty when there is no text layer) and the page count.
    """
    with pdfplumber.open(path) as pdf:
        count = len(pdf.pages)
    workers = min(4, os.cpu_count() or 1)
    if count < PARALLEL_FROM or workers < 2:
        pages = _read(path, list(range(count)))
    else:
        size = max(1, count // (workers * 4))
        parts = [list(range(i, min(i + size, count))) for i in range(0, count, size)]
        with ProcessPoolExecutor(workers) as pool:
            pages = [p for part in pool.map(_read, [path] * len(parts), parts) for p in part]

    sizes: Counter = Counter()
    edges: Counter = Counter()
    for page in pages:
        sizes.update(page["sizes"])
        edges.update({k for kind, b in page["blocks"] if kind == "line"
                      for k in [_edge_key(b, page["height"])] if k})
    if not sizes:
        return "", count
    body = sizes.most_common(1)[0][0]
    total = sum(sizes.values())
    big = sorted((s for s, n in sizes.items() if s >= body * 1.13 and n < 0.2 * total), reverse=True)
    levels = {s: min(i + 1, 4) for i, s in enumerate(big)}
    running = {k for k, n in edges.items() if n >= max(3, count * 0.3)}
    chunks = []
    for i, page in enumerate(pages, 1):
        text = _render(page, body, levels, running)
        if text:
            chunks.append(f"<!-- page {i} -->\n\n{text}" if count > 1 else text)
    return "\n\n---\n\n".join(chunks) + ("\n" if chunks else ""), count
