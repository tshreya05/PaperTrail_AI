"""PDF parsing: page-by-page text with section headings, using PyMuPDF.

Output is a flat list of paragraphs, each tagged with its page number and the section
path it falls under (e.g. "3 Model Architecture > 3.2 Attention"). Headings are detected
with a font heuristic: a short, fully bold line set at or above the body font size.
"""

import hashlib
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

import pymupdf

NUMBERED = re.compile(r"^(\d+(?:\.\d+)*)\.?\s+\S")
PAGE_NUMBER = re.compile(r"^\d{1,3}$")


@dataclass
class Paragraph:
    page: int  # 1-based
    section: str  # section path, "" before the first heading
    text: str


@dataclass
class ParsedDoc:
    title: str
    n_pages: int
    sha256: str
    paragraphs: list[Paragraph] = field(default_factory=list)
    chars_per_page: list[int] = field(default_factory=list)  # non-whitespace characters in each page's text layer
    image_cover_per_page: list[float] = field(default_factory=list)  # share of each page's area covered by images


# Scanned-PDF detection. A page "has no text layer" when it has no text at all, or when it
# is mostly a picture (images cover at least half its area) carrying only a little text: a
# scanner stamp, a page number. A PDF is rejected as scanned when most (more than half) of
# its pages have no text layer. A plain character count is not enough: short text-only PDFs (16 to 90
# characters, as in this repo's tests) are legitimate, while a scan can carry a 20-character
# stamp. Measured on the 25 papers in eval/papers: no page meets the rule (every page has at
# least 91 characters; figure pages carry far more than SCAN_PAGE_MAX_CHARS of text).
SCAN_PAGE_MAX_CHARS = 200  # an image-covered page with fewer characters than this counts as scanned
SCAN_IMAGE_COVER = 0.5  # share of the page area covered by images
SCANNED_PAGE_FRACTION = 0.5  # reject when more than this share of pages has no text layer


def page_has_no_text(chars: int, image_cover: float) -> bool:
    return chars == 0 or (chars < SCAN_PAGE_MAX_CHARS and image_cover >= SCAN_IMAGE_COVER)


def has_text_layer(parsed: ParsedDoc) -> bool:
    """False for a scanned or image-only PDF: no or almost no extractable text."""
    if parsed.n_pages == 0:
        return False
    covers = parsed.image_cover_per_page or [0.0] * len(parsed.chars_per_page)
    empty = sum(page_has_no_text(c, cv) for c, cv in zip(parsed.chars_per_page, covers))
    return empty / parsed.n_pages <= SCANNED_PAGE_FRACTION


def _image_cover(page: pymupdf.Page) -> float:
    area = page.rect.width * page.rect.height
    covered = 0.0
    for info in page.get_image_info():
        r = pymupdf.Rect(info["bbox"]) & page.rect
        if not r.is_empty:
            covered += r.width * r.height
    return min(covered / area, 1.0) if area else 0.0


@dataclass
class _Line:
    text: str
    size: float
    bold: bool
    y: float


def _is_bold(span: dict) -> bool:
    font = span["font"].lower()
    return bool(span["flags"] & 16) or any(k in font for k in ("bold", "medi", "black", "semibold"))


def _block_lines(block: dict) -> list[_Line]:
    """Lines of a block, with same-baseline fragments (e.g. "3" + "Model Architecture") merged."""
    out: list[_Line] = []
    for line in block.get("lines", []):
        if abs(line["dir"][1]) > 0.01:  # rotated text, e.g. the arXiv side stamp
            continue
        # Whitespace-only spans are often the word spaces, so keep them in the text
        # but ignore them when judging font size and weight.
        spans = [s for s in line["spans"] if s["text"].strip()]
        if not spans:
            continue
        # NFKC turns ligatures ("ﬃ" -> "ffi") and other compatibility forms into plain text,
        # so what a reader copies from the PDF matches what is stored.
        text = unicodedata.normalize("NFKC", "".join(s["text"] for s in line["spans"])).strip()
        size = max(s["size"] for s in spans)
        bold = all(_is_bold(s) for s in spans)
        y = round(line["bbox"][3], 1)
        if out and abs(out[-1].y - y) < 2 and out[-1].bold == bold:
            prev = out[-1]
            out[-1] = _Line(f"{prev.text} {text}", max(prev.size, size), bold, y)
        else:
            out.append(_Line(text, size, bold, y))
    return out


def _body_size(doc: pymupdf.Document) -> float:
    sizes: Counter = Counter()
    for page in doc:
        for block in page.get_text("dict")["blocks"]:
            for line in block.get("lines", []):
                for s in line["spans"]:
                    sizes[round(s["size"])] += len(s["text"])
    return float(sizes.most_common(1)[0][0]) if sizes else 10.0


def _heading_level(line: _Line, body: float) -> int | None:
    """Return 1 (section) or 2 (subsection) if the line looks like a heading, else None.

    Styles seen so far: bold headings (NeurIPS, ACL) and non-bold ALL-CAPS headings set
    larger than the body (ICLR: "1 INTRODUCTION" at 12pt over 10pt text)."""
    t = line.text
    if len(t) > 90 or line.size < body - 0.5:
        return None
    if t.endswith((".", ",", ":", ";")) or not re.search(r"[A-Za-z]{3,}", t):
        return None
    if t[0].islower():
        return None
    if len(re.findall(r"\b\d+(?:\.\d+)?\b", t)) >= 3:
        return None  # a table row such as "53.09 42.34 75.30 FAIL 50.55", not a heading
    m = NUMBERED.match(t)
    if m and int(m.group(1).split(".")[0]) > 30:
        return None  # "71.71 FAIL 51.24": no paper has a section 71
    larger = line.size >= body + 1.5
    letters = re.sub(r"[^A-Za-z]", "", t)
    caps = len(letters) >= 3 and letters.isupper()
    if not (line.bold or (caps and (m or larger)) or (larger and m)):
        return None
    if m:
        return min(m.group(1).count(".") + 1, 3)
    if larger:
        return 1  # unnumbered heading such as "Abstract", "References"
    return None


def _reading_order(blocks: list[dict], width: float) -> list[dict]:
    """Order text blocks for one- and two-column layouts.

    Sorting purely top-to-bottom interleaves the columns of a two-column page. Instead,
    blocks spanning the page centre (title, abstract, wide figures, single-column body
    text) split the page into horizontal bands; within a band the left column is read
    before the right."""
    mid = width / 2
    blocks = sorted((b for b in blocks if "lines" in b), key=lambda b: (b["bbox"][1], b["bbox"][0]))

    def full_width(b: dict) -> bool:
        return b["bbox"][0] < mid - 20 and b["bbox"][2] > mid + 20

    ordered: list[dict] = []
    band: list[dict] = []

    def close_band():
        ordered.extend(sorted(band, key=lambda b: (b["bbox"][0] >= mid, b["bbox"][1])))
        band.clear()

    for b in blocks:
        if full_width(b):
            close_band()
            ordered.append(b)
        else:
            band.append(b)
    close_band()
    return ordered


def _title(doc: pymupdf.Document, body: float) -> tuple[str, set[str]]:
    """Title and the page-1 lines it was built from (so they are not indexed as text).

    The largest line on page 1, plus the lines directly below it that are still set well
    above body size: titles often wrap ("The Best of Both Worlds:" / "Combining ...")."""
    meta = (doc.metadata or {}).get("title", "").strip()
    if meta:
        return meta, {meta}
    blocks = _reading_order(doc[0].get_text("dict")["blocks"], doc[0].rect.width)
    lines = [line for block in blocks for line in _block_lines(block)]
    candidates = [i for i, line in enumerate(lines) if len(line.text) > 5]
    if not candidates:
        return "", set()
    start = max(candidates, key=lambda i: lines[i].size)
    parts = [lines[start].text]
    for line in lines[start + 1:]:
        if line.size < body + 3:
            break
        parts.append(line.text)
    return " ".join(parts), set(parts)


def parse_pdf(path: str | Path) -> ParsedDoc:
    return parse_pdf_bytes(Path(path).read_bytes())


def parse_pdf_bytes(data: bytes) -> ParsedDoc:
    doc = pymupdf.open(stream=data, filetype="pdf")
    body = _body_size(doc)
    title, title_lines = _title(doc, body)
    parsed = ParsedDoc(
        title=title,
        n_pages=doc.page_count,
        sha256=hashlib.sha256(data).hexdigest(),
        chars_per_page=[len(re.sub(r"\s", "", page.get_text())) for page in doc],
        image_cover_per_page=[_image_cover(page) for page in doc],
    )

    stack: list[tuple[int, str]] = []  # (level, heading text)

    for page in doc:
        pno = page.number + 1
        raw = page.get_text("dict", flags=pymupdf.TEXT_DEHYPHENATE)["blocks"]
        blocks = _reading_order(raw, page.rect.width)
        for block in blocks:
            buf: list[str] = []

            def flush():
                text = re.sub(r"\s+", " ", " ".join(buf)).strip()
                # Line-end hyphenation: "convolu- tional" -> "convolu-tional". The hyphen is
                # kept because real compounds ("position-wise") break the same way.
                text = re.sub(r"(\w)- (?=[a-z])", r"\1-", text)
                if text:
                    section = " > ".join(h for _, h in stack)
                    parsed.paragraphs.append(Paragraph(pno, section, text))
                buf.clear()

            for line in _block_lines(block):
                if PAGE_NUMBER.match(line.text) or (page.number == 0 and line.text in title_lines):
                    continue
                level = _heading_level(line, body)
                if level is not None:
                    flush()
                    while stack and stack[-1][0] >= level:
                        stack.pop()
                    stack.append((level, line.text))
                else:
                    buf.append(line.text)
            flush()

    doc.close()
    return parsed
