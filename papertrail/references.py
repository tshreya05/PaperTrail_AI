"""Reference entries (BibTeX and a plain reference line) built from each paper's own details.

Everything in an entry comes from the paper's first pages (see papertrail.ingest.details):
the authors printed under the title, the publication line (journal, conference, book series),
the year it gives, and the arXiv stamp. Nothing is looked up elsewhere and nothing is guessed:
what the first pages do not state is left out of the entry and listed in `missing`, and the
BibTeX file says so in a comment above the entry.
"""

import re
import sqlite3
import unicodedata
from dataclasses import asdict, dataclass, field

from papertrail import db
from papertrail.ingest.details import MONTHS, Details, Fact, complete_all

_STOPWORDS = {"a", "an", "the", "on", "of", "in", "for", "to", "and", "with", "from", "by", "at", "is", "are", "towards", "toward"}
_BIB_MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]


@dataclass
class Reference:
    document_id: str
    key: str
    entry_type: str  # article, inproceedings, unpublished, misc
    title: str
    authors: list[str]
    year: str = ""
    month: str = ""  # "September", when the first pages give one
    venue: str = ""  # journal, conference or book series, as printed
    fields: dict[str, str] = field(default_factory=dict)  # extra BibTeX fields: volume, number, pages, series, eprint...
    arxiv_id: str = ""
    note: str = ""
    missing: list[str] = field(default_factory=list)  # "authors", "year", "venue"
    authors_error: bool = False  # the model could not be reached to read the authors; try again
    text: str = ""  # one-line reference, e.g. for a Markdown reference list
    bibtex: str = ""


def _ascii(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def _word(text: str) -> str:
    return re.sub(r"[^a-z0-9]", "", _ascii(text).lower())


def _title(text: str) -> str:
    """A title printed in capitals ("NEURAL MACHINE TRANSLATION BY ...") in title case. Short words
    that are not small linking words stay in capitals: in such a title they are likely acronyms (AI, GAN)."""
    text = " ".join(text.split())
    if not any(c.isalpha() for c in text) or text != text.upper():
        return text
    words = []
    for i, w in enumerate(text.split(" ")):
        core = re.sub(r"[^A-Za-z]", "", w).lower()
        small = core in _STOPWORDS | {"by", "or", "as", "via", "vs"}
        if small and i > 0:
            words.append(w.lower())
        elif len(core) <= 3 and not small:
            words.append(w)
        else:
            words.append("-".join(p[:1] + p[1:].lower() for p in w.split("-")))
    return " ".join(words)


def _month(name: str) -> str:
    for m in MONTHS:
        if m in name:
            return m
    return ""


def _from_details(document_id: str, title: str, d: Details | None) -> Reference:
    ref = Reference(document_id, "", "misc", title, list(d.authors) if d else [])
    if d is None:
        ref.note = "The PDF file is missing, so its details could not be read."
        ref.missing = ["authors", "year", "venue"]
        return ref
    ref.authors_error = d.authors_error

    arxiv = d.first("arxiv")
    main: Fact | None = d.first("publication_date", "book_series", "conference")
    if main is not None and main.kind == "publication_date":
        ref.year, ref.month = main.year, _month(main.value)
        venue = main.extra.get("venue", "")
        m = re.fullmatch(r"(?P<j>.+?), Vol\. (?P<vol>\d+), No\. (?P<no>\d+)", venue)
        if m:
            ref.entry_type, ref.venue = "article", m["j"].strip()
            ref.fields.update(journal=ref.venue, volume=m["vol"], number=m["no"])
        elif venue:
            ref.entry_type, ref.venue = "article", venue
            ref.fields["journal"] = venue
    elif main is not None and main.kind == "book_series":
        ref.entry_type, ref.year = "inproceedings", main.year
        book, _, series = main.value.rpartition(", ")
        ref.venue = main.value
        ref.fields["booktitle"] = book or main.value
        s = re.fullmatch(r"(?P<series>[A-Z]+) (?P<vol>\d+)", series)
        if s:
            ref.fields.update(series=s["series"], volume=s["vol"])
        pages = re.search(r"pp\. (\d+)\s*[-–]\s*(\d+)", main.evidence)
        if pages:
            ref.fields["pages"] = f"{pages[1]}--{pages[2]}"
    elif main is not None:  # conference
        ref.entry_type, ref.year, ref.venue = "inproceedings", main.year, main.value
        ref.fields["booktitle"] = main.value

    if not ref.year:
        dated = d.first("date_line", "copyright")
        if dated is not None:
            ref.year, ref.month = dated.year, _month(dated.value) if dated.kind == "date_line" else ""
    if arxiv is not None:
        ref.arxiv_id = arxiv.extra["id"]
        ref.fields.update(eprint=ref.arxiv_id, archivePrefix="arXiv")
        if not ref.year:  # the identifier gives the year and month the paper was first posted
            ref.year, ref.month = arxiv.year, _month(arxiv.value)

    review = d.first("under_review")
    if not ref.venue and review is not None:
        ref.entry_type = "unpublished"
        ref.note = f"Under review at {review.value}" if review.value else "Under review"
    elif not ref.venue and arxiv is not None:
        ref.fields["howpublished"] = f"arXiv preprint arXiv:{ref.arxiv_id}"

    if not ref.authors:
        ref.missing.append("authors")
    if not ref.year:
        ref.missing.append("year")
    if not ref.venue and not ref.arxiv_id and ref.entry_type != "unpublished":
        ref.missing.append("venue")
    return ref


def _key(ref: Reference, taken: set[str]) -> str:
    who = _word(ref.authors[0].split()[-1]) if ref.authors else ""
    words = [w for w in (_word(t) for t in ref.title.split()) if w and w not in _STOPWORDS]
    first = words[0] if words else "paper"
    base = f"{who or first}{ref.year}{first if who else ''}" or "paper"
    key, n = base, 0
    while key in taken:
        n += 1
        key = base + "abcdefghijklmnopqrstuvwxyz"[(n - 1) % 26] * ((n - 1) // 26 + 1)
    taken.add(key)
    return key


def _bib_escape(text: str) -> str:
    text = " ".join(text.split())
    text = text.replace("\\", r"\textbackslash{}")
    text = re.sub(r"([&%$#_{}])", r"\\\1", text)
    return text.replace("~", r"\textasciitilde{}").replace("^", r"\textasciicircum{}")


def _bibtex(ref: Reference) -> str:
    lines: list[str] = []
    if ref.missing:
        lines.append(f"% PaperTrail: the paper's first pages do not state its {_join(ref.missing)}.")
    if ref.authors_error:
        lines.append("% PaperTrail: the authors could not be read just now (the language model did not respond).")
    body = [("title", "{" + _bib_escape(ref.title) + "}")]  # double braces keep the title's capitals
    if ref.authors:
        body.append(("author", " and ".join(_bib_escape(a) for a in ref.authors)))
    for name in ("journal", "booktitle", "series", "volume", "number", "pages"):
        if name in ref.fields:
            body.append((name, _bib_escape(ref.fields[name]) if name != "pages" else ref.fields[name]))
    if ref.year:
        body.append(("year", ref.year))
    if ref.month:
        body.append(("month", _BIB_MONTHS[MONTHS.index(ref.month)]))
    for name in ("eprint", "archivePrefix", "howpublished"):
        if name in ref.fields:
            body.append((name, _bib_escape(ref.fields[name])))
    if ref.note:
        body.append(("note", _bib_escape(ref.note)))
    lines.append(f"@{ref.entry_type}{{{ref.key},")
    for name, value in body:
        lines.append(f"  {name} = {value if name == 'month' else '{' + value + '}'},")
    lines.append("}")
    return "\n".join(lines)


def _join(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " or " + items[-1]


def _authors_text(names: list[str]) -> str:
    if len(names) <= 2:
        return " and ".join(names)
    return ", ".join(names[:-1]) + ", and " + names[-1]


def _text(ref: Reference) -> str:
    parts = []
    if ref.authors:
        parts.append(_authors_text(ref.authors) + (f" ({ref.year})." if ref.year else "."))
    elif ref.year:
        parts.append(f"({ref.year}).")
    parts.append(ref.title.rstrip(".") + ".")
    if ref.entry_type == "article" and ref.venue:
        extra = ""
        if "volume" in ref.fields:
            extra = f", {ref.fields['volume']}" + (f"({ref.fields['number']})" if "number" in ref.fields else "")
        parts.append(f"{ref.venue}{extra}.")
    elif ref.venue:
        series = f", {ref.fields['pages'].replace('--', '–')}" if "pages" in ref.fields else ""
        parts.append(f"In {ref.venue}{series}.")
    elif ref.note:
        parts.append(ref.note + ".")
    if ref.arxiv_id:
        parts.append(f"arXiv:{ref.arxiv_id}.")
    return " ".join(parts)


def references(conn: sqlite3.Connection, workspace_id: str, document_ids: list[str] | None = None) -> list[Reference]:
    """One entry per paper, in the workspace's order (or the order of `document_ids`). Reading a
    paper's authors for the first time asks the language model (about 15 s a paper); after that
    they are stored."""
    docs = db.list_documents(conn, workspace_id)
    if document_ids is not None:
        by_id = {d["id"]: d for d in docs}
        docs = [by_id[i] for i in dict.fromkeys(document_ids) if i in by_id]
    found = complete_all(conn, docs, authors=True)
    taken: set[str] = set()
    out = []
    for doc in docs:
        ref = _from_details(doc["id"], _title(doc.get("title") or doc["filename"]), found[doc["id"]])
        ref.key = _key(ref, taken)
        ref.text = _text(ref)
        ref.bibtex = _bibtex(ref)
        out.append(ref)
    return out


def to_bibtex(refs: list[Reference]) -> str:
    head = "% References exported from PaperTrail AI, read from each paper's own first pages.\n"
    return head + "".join("\n" + r.bibtex + "\n" for r in refs)


def to_dict(ref: Reference) -> dict:
    return asdict(ref)
