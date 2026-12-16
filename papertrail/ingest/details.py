"""Paper details: publication date, venue and authors, read from a paper's own first pages.

Questions like "When were both papers published?" are about the papers, not about what they
say, and passage search cannot answer them: it finds reference lists full of other papers'
years. So these facts are read once per paper from fixed places on its first two pages,
kept in the database, and quoted back with a citation to the exact line they came from.

Where each fact comes from, in order of preference:
  date   an explicit publication date (ACM "Publication date: January 2023"), a conference or
         book-series line ("Published as a conference paper at ICLR 2015", "31st Conference on
         ... (NIPS 2017)", "(Eds.): xxAI 2020, LNAI 13200, pp. 13-38, 2022"), a date printed
         under the title, a copyright year; and the arXiv stamp, whose identifier gives the
         month the paper was first posted (1409.0473 -> September 2014) and whose date is
         that copy's version.
  venue  the same conference, journal and book-series lines; "Under review" marks.
  authors the PDF's author property when every name in it is printed on page 1; otherwise
         the language model lists the names in the front matter (the text before
         "Abstract"), and only names printed there are kept.

Nothing is guessed: a fact the first pages do not state is reported as not stated.
"""

import json
import re
import sqlite3
import threading
import unicodedata
from dataclasses import asdict, dataclass, field
from pathlib import Path

import pymupdf
from pydantic import BaseModel

from papertrail import db, llm
from papertrail.config import get_settings

VERSION = 1  # bump when extraction changes, so stored details are read again
PAGES = 2
FRONT_MATTER_CHARS = 900

MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September",
          "October", "November", "December"]
_MONTH = "(?:" + "|".join(MONTHS) + ")"
_MON3 = "(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)"
_YEAR = r"(?:19|20)\d{2}"


@dataclass
class Fact:
    kind: str  # publication_date, conference, book_series, date_line, copyright, arxiv, under_review
    value: str  # the date or venue, as printed
    page: int
    evidence: str  # the exact printed text the value was read from
    year: str = ""
    extra: dict = field(default_factory=dict)


@dataclass
class Details:
    facts: list[Fact] = field(default_factory=list)
    authors: list[str] = field(default_factory=list)
    authors_evidence: str = ""
    authors_source: str = ""  # "pdf_properties" or "model"; "" when none were found
    authors_checked: bool = False  # authors are read only when first asked for (it takes a model call)
    authors_error: bool = False  # the model could not be reached; try again next time

    def first(self, *kinds: str) -> Fact | None:
        for kind in kinds:
            for f in self.facts:
                if f.kind == kind:
                    return f
        return None


# --- Reading the first pages ---------------------------------------------------------------


def _flat(text: str) -> str:
    return " ".join(text.split())


def _patterns(text: str, page: int) -> list[Fact]:
    t = _flat(text)
    facts: list[Fact] = []

    for m in re.finditer(
        rf"(?P<venue>[A-Z][A-Za-z&:\- ]{{2,80}}, Vol\. \d+, No\. \d+)(?:, Article \d+)?\. "
        rf"Publication date: (?P<date>{_MONTH} {_YEAR})", t):
        facts.append(Fact("publication_date", m["date"], page, m.group(0), m["date"][-4:], {"venue": m["venue"]}))
    if not any(f.kind == "publication_date" for f in facts):
        for m in re.finditer(rf"Publication date: (?P<date>{_MONTH} {_YEAR})", t):
            facts.append(Fact("publication_date", m["date"], page, m.group(0), m["date"][-4:]))

    for m in re.finditer(rf"Published as a conference paper at (?P<v>[A-Z][A-Za-z\-]+ (?P<y>{_YEAR}))", t):
        facts.append(Fact("conference", m["v"], page, m.group(0), m["y"]))
    for m in re.finditer(
        rf"\d+(?:st|nd|rd|th) (?:Annual )?Conference on [A-Z][^()]{{5,120}}?\((?P<short>[A-Za-z\-]+) (?P<y>{_YEAR})\)", t):
        facts.append(Fact("conference", m.group(0), page, m.group(0), m["y"]))
    if page == 1:  # later pages may hold references, which name other papers' proceedings
        for m in re.finditer(rf"(?:In )?Proceedings of the [^.]{{10,150}}?{_YEAR}", t):
            facts.append(Fact("conference", m.group(0).removeprefix("In "), page, m.group(0), m.group(0)[-4:]))

    for m in re.finditer(rf"\(Eds\.\): (?P<v>[^,]{{2,60}}, (?:LNCS|LNAI|LNBI|CCIS) \d+), pp\. [\d\-–]+, (?P<y>{_YEAR})", t):
        facts.append(Fact("book_series", m["v"], page, m.group(0), m["y"]))

    for m in re.finditer(rf"Under review(?: as a conference paper at (?P<v>[A-Z]+ {_YEAR}))?", t):
        facts.append(Fact("under_review", m["v"] or "", page, m.group(0)))

    for m in re.finditer(rf"(?:©|\(c\)|⃝)\s*(?:The Author\(s\),?\s*|Copyright\s*)?(?P<y>{_YEAR})\b", t):
        facts.append(Fact("copyright", m["y"], page, m.group(0), m["y"]))

    for m in re.finditer(
        rf"arXiv:(?P<id>(?P<yy>\d{{2}})(?P<mm>\d{{2}})\.\d{{4,5}})(?P<v>v\d+)?\s*\[[^\]]+\]\s*(?P<date>\d{{1,2}} {_MON3} {_YEAR})", t):
        month = int(m["mm"])
        if 1 <= month <= 12:
            first = f"{MONTHS[month - 1]} 20{m['yy']}"
            facts.append(Fact("arxiv", first, page, m.group(0), f"20{m['yy']}",
                              {"id": m["id"], "version": m["v"] or "", "version_date": m["date"]}))

    if page == 1:  # a date printed on its own under the title, e.g. "November 9, 2023"
        front = front_matter(text)
        for m in re.finditer(rf"(?<![\w,])(?:{_MONTH} \d{{1,2}}, {_YEAR}|\d{{1,2}} {_MONTH} {_YEAR})(?!\w)", _flat(front)):
            facts.append(Fact("date_line", m.group(0), page, m.group(0), m.group(0)[-4:]))
    return facts


def front_matter(page_text: str) -> str:
    """Page-1 text before "Abstract" (title, authors, affiliations)."""
    m = re.search(r"\babstract\b", page_text, flags=re.IGNORECASE)
    return page_text[: m.start()] if m else page_text[:FRONT_MATTER_CHARS]


def _letters(text: str) -> str:
    text = unicodedata.normalize("NFKD", text)
    return "".join(c for c in text.lower() if c.isalpha())


def _split_names(raw: str) -> list[str]:
    parts = re.split(r",|;|\band\b|&", raw)
    names = []
    for p in parts:
        p = re.sub(r"[\d∗*†‡§¶#()]+", " ", p)
        p = " ".join(p.split()).strip(" .")
        if p:
            names.append(p.title() if p.isupper() else p)
    return names


def _printed(name: str, front: str, title: str) -> bool:
    n = _letters(name)
    return len(n) >= 4 and len(name.split()) >= 2 and n in _letters(front) and n not in _letters(title)


class AuthorsOut(BaseModel):
    authors: list[str]


AUTHORS_SYSTEM = """You read the front matter of a research paper: its title, author names, affiliations and emails.
List the names of the authors, in the order they appear.
Rules:
- Copy each name exactly as written. Leave out footnote marks, numbers, emails and affiliations.
- One person per list item.
- Do not include the title, universities, companies or departments.
- If no author names are printed, return an empty list."""


def _authors(doc: pymupdf.Document, front: str, title: str) -> tuple[list[str], str, bool]:
    """(names, source, error)."""
    prop = (doc.metadata or {}).get("author") or ""
    names = _split_names(prop)
    # A single name in the property is often just the first author or an editor, so it is
    # trusted only when it lists several people, all printed on page 1.
    if len(names) >= 2 and all(_printed(n, front, title) for n in names):
        return names, "pdf_properties", False
    if not front.strip():
        return [], "", False
    try:
        out = llm.complete_json(AUTHORS_SYSTEM, f"Front matter:\n\n{front.strip()}",
                                AuthorsOut, schema=AuthorsOut.model_json_schema())
    except Exception:
        return [], "", True
    kept: list[str] = []
    for raw in out.authors:
        for n in _split_names(raw):
            if _printed(n, front, title) and n not in kept:
                kept.append(n)
    return kept, ("model" if kept else ""), False


def _open(pdf: Path | bytes) -> pymupdf.Document:
    return pymupdf.open(stream=pdf, filetype="pdf") if isinstance(pdf, bytes) else pymupdf.open(pdf)


def extract(pdf: Path | bytes, title: str = "", authors: bool = True) -> Details:
    """Read the details from a PDF. `authors=False` skips the authors (and their model call)."""
    with _open(pdf) as doc:
        facts: list[Fact] = []
        for i in range(min(PAGES, doc.page_count)):
            for f in _patterns(doc[i].get_text(), i + 1):
                if not any(g.kind == f.kind and g.value == f.value for g in facts):
                    facts.append(f)
        front = front_matter(doc[0].get_text()) if doc.page_count else ""
        details = Details(facts, authors_evidence=_flat(front))
        if authors:
            _add_authors(details, doc, front, title)
    return details


def _add_authors(details: Details, doc: pymupdf.Document, front: str, title: str) -> None:
    names, source, error = _authors(doc, front, title)
    details.authors, details.authors_source, details.authors_error = names, source, error
    details.authors_checked = not error  # a model outage is not kept as "no authors"


# --- Stored details ------------------------------------------------------------------------


def _from_json(s: str) -> Details:
    d = json.loads(s)
    return Details([Fact(**f) for f in d.pop("facts")], **d)


def pdf_path(document: dict) -> Path:
    return get_settings().data_dir / "files" / f"{document['sha256']}.pdf"


def load(conn: sqlite3.Connection, document_id: str) -> Details | None:
    row = conn.execute("SELECT version, details_json FROM document_details WHERE document_id = ?",
                       (document_id,)).fetchone()
    return _from_json(row[1]) if row and row[0] == VERSION else None


def complete(document: dict, stored: Details | None, authors: bool) -> tuple[Details | None, bool]:
    """(details, changed): stored details with whatever is missing read from the PDF. Writes
    nothing, so a model call here never waits on this connection's own database lock.
    None when the PDF file is gone and nothing is stored."""
    if stored is not None and (stored.authors_checked or not authors):
        return stored, False
    path = pdf_path(document)
    if not path.exists():
        return stored, False
    title = document.get("title") or ""
    if stored is None:
        return extract(path, title, authors), True
    with _open(path) as doc:
        front = front_matter(doc[0].get_text()) if doc.page_count else ""
        _add_authors(stored, doc, front, title)
    return stored, True


def store(conn: sqlite3.Connection, document_id: str, details: Details) -> None:
    conn.execute(
        "INSERT INTO document_details VALUES (?, ?, ?, ?) ON CONFLICT(document_id) DO UPDATE SET "
        "version = excluded.version, details_json = excluded.details_json, created_at = excluded.created_at",
        (document_id, VERSION, json.dumps(asdict(details)), db.now()),
    )


_locks_guard = threading.Lock()
_locks: dict[str, threading.Lock] = {}


def paper_lock(document_id: str) -> threading.Lock:
    """One lock per paper: a question and the background reader never ask the model about the
    same paper at once; whoever comes second finds the details already stored."""
    with _locks_guard:
        return _locks.setdefault(document_id, threading.Lock())


def complete_one(conn: sqlite3.Connection, document: dict, authors: bool) -> Details | None:
    """`complete` and, when something new was read, save it and commit at once (the save opens
    this connection's write lock; the model's response cache, another connection, waits on it)."""
    with paper_lock(document["id"]):
        details, changed = complete(document, load(conn, document["id"]), authors)
        if changed and details is not None:
            store(conn, document["id"], details)
            conn.commit()
    return details


def complete_all(conn: sqlite3.Connection, documents: list[dict], authors: bool) -> dict[str, Details | None]:
    """Details for each document (by id), read from the PDFs where not stored yet, and saved."""
    if conn.in_transaction:  # finish this connection's earlier writes, which would block the model's cache
        conn.commit()
    return {doc["id"]: complete_one(conn, doc, authors) for doc in documents}
