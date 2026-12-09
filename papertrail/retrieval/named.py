"""Find the papers a question names, using only the papers' own text.

A question like "How do Reformer and Longformer each make attention cheaper?" needs passages
from both papers, but one shared top-k list often fills up with only one of them (FAILURES.md
F9). Knowing which papers are named lets retrieval search each one separately.

Three rules, fixed in advance (PLAN.md, named-paper retrieval pre-registration). A paper is
named if:
  1. its short title (before a colon, or the whole title if it has no colon and <= 6 words)
     appears in the question as whole words, case-insensitive;
  2. the question says "<Surname> et al." and that surname is in the front matter (first
     chunk, before "Abstract") of exactly one paper;
  3. a name-like term in the question (has a capital or digit, not a sentence's first word or a
     stop word) occurs >= 5 times in one paper and >= 2x as often as in any other paper. A
     hyphenated term with no such paper falls back to its parts.
"""

import re
import sqlite3
from dataclasses import dataclass

from papertrail.retrieval.keyword import STOP_WORDS

MIN_COUNT = 5
DOMINANCE = 2.0
MAX_TITLE_WORDS = 6
FRONT_MATTER_CHARS = 600  # used when the first chunk has no "Abstract" marker

_TERM = re.compile(r"[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")
_ET_AL = re.compile(r"\b([A-Z][A-Za-z'À-ſ-]+)\s+et\s+al\b")


@dataclass
class PaperProfile:
    document_id: str
    short_title: str | None
    front_matter: str
    text: str


def short_title(title: str) -> str | None:
    title = " ".join((title or "").split())
    if ":" in title:
        head = title.split(":", 1)[0].strip()
    elif len(title.split()) <= MAX_TITLE_WORDS:
        head = title
    else:
        return None
    return head if len(head) >= 3 else None


def front_matter(first_chunk_text: str) -> str:
    m = re.search(r"\babstract\b", first_chunk_text, flags=re.IGNORECASE)
    return first_chunk_text[: m.start()] if m else first_chunk_text[:FRONT_MATTER_CHARS]


def candidate_terms(question: str) -> list[str]:
    """Name-like terms: contain a capital or digit; not first in a sentence; not stop words."""
    terms = []
    for m in _TERM.finditer(question):
        before = question[: m.start()].rstrip()
        if not before or before[-1] in ".?!":
            continue  # first word of a sentence: capitalised by grammar, not because it is a name
        w = m.group()
        if w.lower() in STOP_WORDS or not any(c.isupper() or c.isdigit() for c in w):
            continue
        if w not in terms:
            terms.append(w)
    return terms


def _count(term: str, text: str) -> int:
    return len(re.findall(rf"(?<![A-Za-z0-9-]){re.escape(term)}s?(?![A-Za-z0-9])", text))


def dominant_paper(term: str, profiles: list[PaperProfile]) -> str | None:
    """The one paper that uses `term` far more than any other, if there is one."""
    counts = sorted(((_count(term, p.text), p.document_id) for p in profiles), reverse=True)
    if not counts or counts[0][0] < MIN_COUNT:
        return None
    runner_up = counts[1][0] if len(counts) > 1 else 0
    return counts[0][1] if counts[0][0] >= DOMINANCE * runner_up else None


def named_papers(question: str, profiles: list[PaperProfile]) -> list[str]:
    """Document ids the question names, in the order the rules find them."""
    found: list[str] = []

    def add(doc_id: str | None) -> None:
        if doc_id and doc_id not in found:
            found.append(doc_id)

    for p in profiles:  # rule 1: short title
        if p.short_title and re.search(
            rf"(?<![A-Za-z0-9]){re.escape(p.short_title)}(?![A-Za-z0-9])", question, flags=re.IGNORECASE
        ):
            add(p.document_id)

    for surname in _ET_AL.findall(question):  # rule 2: "<Surname> et al."
        pattern = rf"(?<![A-Za-z]){re.escape(surname)}(?![a-z])"
        hits = [p.document_id for p in profiles if re.search(pattern, p.front_matter)]
        if len(hits) == 1:
            add(hits[0])

    for term in candidate_terms(question):  # rule 3: a name one paper uses far more than the others
        doc = dominant_paper(term, profiles)
        if doc is None and "-" in term:
            for part in term.split("-"):
                if part.lower() not in STOP_WORDS and any(c.isupper() or c.isdigit() for c in part):
                    add(dominant_paper(part, profiles))
        add(doc)
    return found


_cache: dict[str, tuple[tuple, list[PaperProfile]]] = {}


def get_profiles(conn: sqlite3.Connection, workspace_id: str) -> list[PaperProfile]:
    """One profile per paper in the workspace; cached until the set of chunks changes."""
    rows = conn.execute(
        """SELECT c.id, c.document_id, c.ordinal, c.text, d.title
           FROM chunks c JOIN documents d ON d.id = c.document_id
           WHERE d.workspace_id = ? ORDER BY c.document_id, c.ordinal""",
        (workspace_id,),
    ).fetchall()
    signature = (len(rows), rows[0]["id"] if rows else "", rows[-1]["id"] if rows else "")
    cached = _cache.get(workspace_id)
    if cached and cached[0] == signature:
        return cached[1]
    by_doc: dict[str, list] = {}
    for r in rows:
        by_doc.setdefault(r["document_id"], []).append(r)
    profiles = [
        PaperProfile(doc_id, short_title(rs[0]["title"]), front_matter(rs[0]["text"]), "\n".join(r["text"] for r in rs))
        for doc_id, rs in by_doc.items()
    ]
    _cache[workspace_id] = (signature, profiles)
    return profiles


def detect_named_papers(conn: sqlite3.Connection, question: str, workspace_id: str) -> list[str]:
    return named_papers(question, get_profiles(conn, workspace_id))
