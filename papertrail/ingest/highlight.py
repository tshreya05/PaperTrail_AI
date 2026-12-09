"""Locate a piece of text on a PDF page, for highlighting it in the UI.

PyMuPDF gives every word on the page with its position. The text to find (a cited passage
or the exact phrase an answer quoted) is matched against the page's words, tolerating
punctuation, ligatures, spacing, and words split across lines by hyphenation: a stretch
of the page counts as a match when enough of the text's words appear in it, in order.
The matched words are merged into one box per printed line.

Boxes are returned as fractions of the page size (0-1), so the UI can draw them over the
page image at any zoom. Nothing is returned when the text cannot be found well enough:
a missing highlight is better than a wrong one.
"""

import re
import unicodedata
from dataclasses import dataclass, field
from difflib import SequenceMatcher
from pathlib import Path

import pymupdf

# Minimum share of the text's words that must be found, in order.
MIN_RATIO = {"passage": 0.6, "quote": 0.8}
MAX_WORDS = 600  # longer texts are truncated (chunks are at most ~400 tokens)


def _norm(token: str) -> str:
    return re.sub(r"[^0-9a-z]", "", unicodedata.normalize("NFKC", token).lower())


@dataclass
class Located:
    match: float  # share of the text's words found
    rects: list[list[float]] = field(default_factory=list)  # [x0, y0, x1, y1] as page fractions


def locate_words(words: list[tuple], text: str, min_ratio: float, page_w: float, page_h: float) -> Located:
    """`words` as from page.get_text("words"): (x0, y0, x1, y1, word, block, line, word_no)."""
    query = [t for t in (_norm(w) for w in text.split()[:MAX_WORDS]) if t]
    page = [_norm(w[4]) for w in words]
    if not query or not page:
        return Located(0.0)

    starts_with = set(query[:4])
    window = int(len(query) * 1.3) + 3
    best_m, best_span = 0, None
    for start, tok in enumerate(page):
        if tok not in starts_with:
            continue
        blocks = [b for b in SequenceMatcher(None, query, page[start:start + window], autojunk=False).get_matching_blocks() if b.size]
        m = sum(b.size for b in blocks)
        if blocks and (m > best_m or (m == best_m and best_span and blocks[-1].b + blocks[-1].size - blocks[0].b < best_span[1] - best_span[0])):
            best_m, best_span = m, (start + blocks[0].b, start + blocks[-1].b + blocks[-1].size)

    ratio = best_m / len(query)
    if ratio < min_ratio or best_span is None:
        return Located(round(ratio, 3))

    lines: dict[tuple[int, int], list[float]] = {}
    for w in words[best_span[0]:best_span[1]]:
        r = lines.setdefault((w[5], w[6]), [w[0], w[1], w[2], w[3]])
        r[0], r[1], r[2], r[3] = min(r[0], w[0]), min(r[1], w[1]), max(r[2], w[2]), max(r[3], w[3])
    rects = [[round(r[0] / page_w, 4), round(r[1] / page_h, 4), round(r[2] / page_w, 4), round(r[3] / page_h, 4)] for r in lines.values()]
    return Located(round(ratio, 3), rects)


def locate_on_page(pdf_path: Path, page_no: int, texts: list[tuple[str, str]]) -> list[dict]:
    """Locate each (kind, text) on 1-based page `page_no`. Returns one result per text, in order."""
    with pymupdf.open(pdf_path) as pdf:
        page = pdf[page_no - 1]
        words = page.get_text("words")
        w, h = page.rect.width, page.rect.height
    out = []
    for kind, text in texts:
        found = locate_words(words, text, MIN_RATIO.get(kind, MIN_RATIO["passage"]), w, h)
        out.append({"kind": kind, "match": found.match, "rects": found.rects})
    return out
