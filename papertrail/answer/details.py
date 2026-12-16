"""Answer questions about the papers themselves (when published, where, by whom) from the
details read off their first pages (papertrail.ingest.details), not from passage search.

A question is routed here only when it asks for one of these facts and nothing else: "When
were both papers published?" or "Who wrote BERT?", but not "What do the authors of BERT
propose?". The papers asked about are the ones the question names (papertrail.retrieval.named),
or every paper in the workspace when it names none.

Each sentence cites the printed line its fact was read from, so it can be checked on the page.
The sentences are built from those lines by code, not written by the language model, so they
are marked supported without a model check; the reason says which line decides it.
"""

import re
import sqlite3

from papertrail import db
from papertrail.answer.generate import Answer, Citation, Sentence
from papertrail.ingest.details import Details, Fact, complete_all
from papertrail.retrieval.named import detect_named_papers, short_title

REFUSAL_NO_DETAILS = "The papers' first pages don't state this."

_DATE = [
    r"\bwhen (?:and where )?(?:was|were|is|are|did)\b.*\b(?:publish\w*|release\w*|written|come out|came out|appear\w*|submitted|posted|presented)\b",
    r"\b(?:what|which) (?:year|date|month)s?\b.*\b(?:publish\w*|release\w*|written|appear\w*|submitted|posted|presented)\b",
    r"\b(?:publication|release|submission) (?:dates?|years?)\b",
    r"\b(?:dates?|years?) of publication\b",
    r"\bhow old (?:is|are)\b",
]
_VENUE = [
    r"\b(?:which|what|in which|at which) (?:journal|conference|venue|proceedings|workshop)s?\b",
    r"\bwhere (?:was|were|is|are|did)\b.*\b(?:publish\w*|presented|appear\w*)\b",
    r"\bwhen and where\b.*\bpublish\w*\b",
    r"\bpublished (?:in|at) (?:which|what)\b",
]
_AUTHORS = [
    r"\bwho (?:wrote|authored|co-?authored)\b",
    r"\bwho (?:are|were|is|was) the (?:authors?|writers?)\b",
    r"\b(?:name|list)(?: all)? (?:of )?the authors\b",
    r"\bauthors? of\b",
    r"\bwritten by whom\b",
]
# Anything asking about the content sends the question to normal passage search instead.
_CONTENT = re.compile(
    r"\b(?:propos\w*|claim\w*|argu\w*|find|finds|found|findings?|show\w*|say|says|said|suggest\w*|"
    r"use|uses|used|using|compar\w*|methods?|results?|achiev\w*|why|explain\w*|describ\w*|think|believe|"
    r"mean\w*|differ\w*|improv\w*|scores?|accuracy|bleu|perform\w*|introduc\w*|how (?:does|do|did|is|are|can))\b",
    re.IGNORECASE,
)


_QUOTED = re.compile(r'"[^"]+"|“[^”]+”|‘[^’]+’|(?<!\w)\'[^\']+\'(?!\w)')


def _without_titles(question: str, titles: list[str]) -> str:
    """The question with quoted text and the workspace's paper titles taken out, so a title's own
    words ("Explainable AI Methods", "... Techniques and Solutions") do not decide what is asked."""
    q = _QUOTED.sub(" ", question)
    names = {t for title in titles for t in (title, short_title(title)) if t}
    for name in sorted(names, key=len, reverse=True):
        q = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", " ", q, flags=re.IGNORECASE)
    return " ".join(q.split())


def detail_fields(question: str, titles: list[str] | None = None) -> list[str]:
    """The details a question asks for ("date", "venue", "authors"), or [] for any other question.
    `titles`, the workspace's paper titles, are ignored when reading the question."""
    q = _without_titles(question, titles or [])
    if _CONTENT.search(q):
        return []
    fields = []
    for name, patterns in (("date", _DATE), ("venue", _VENUE), ("authors", _AUTHORS)):
        if any(re.search(p, q, flags=re.IGNORECASE) for p in patterns):
            fields.append(name)
    return fields


# --- Sentences -----------------------------------------------------------------------------


def _version(f: Fact) -> str:
    v = f.extra.get("version", "")
    n = v[1:] if v.startswith("v") else ""
    return f"version {n}, dated {f.extra['version_date']}" if n else f"dated {f.extra['version_date']}"


def _date_sentences(t: str, d: Details) -> list[tuple[str, Fact | None, str]]:
    """(sentence, fact it rests on, why the fact supports it)."""
    out: list[tuple[str, Fact | None, str]] = []
    main = d.first("publication_date", "book_series", "conference", "date_line", "copyright")
    if main is None:
        pass
    elif main.kind == "publication_date":
        venue = f" in {main.extra['venue']}" if main.extra.get("venue") else ""
        out.append((f'"{t}" was published{venue}, with the publication date {main.value}.', main,
                    f'The cited line states "Publication date: {main.value}".'))
    elif main.kind == "book_series":
        out.append((f'"{t}" was published in {main.year}, in {main.value}.', main,
                    f"The cited line gives the series {main.value} and the year {main.year}."))
    elif main.kind == "conference":
        out.append((f'"{t}" was published at {main.value}.', main, f"The cited line names {main.value}."))
    elif main.kind == "date_line":
        out.append((f'"{t}" is dated {main.value}.', main, f"The date {main.value} is printed under the title."))
    else:
        out.append((f'"{t}" carries the copyright year {main.value}.', main, f"The copyright line gives {main.value}."))
    arxiv = d.first("arxiv")
    if arxiv:
        out.append((
            f'"{t}" was first posted on arXiv in {arxiv.value} (arXiv:{arxiv.extra["id"]}); this copy is {_version(arxiv)}.',
            arxiv,
            f'arXiv identifiers begin with the year and month of first posting ({arxiv.extra["id"][:4]}); '
            f'the stamp gives this copy\'s date.'))
    review = d.first("under_review")
    if review and main is None:
        out.append((f'"{t}" is marked as a preprint under review.', review, 'The cited line says "Under review".'))
    if not out:
        out.append((f'"{t}": its first pages do not state a publication date.', None, ""))
    return out


def _venue_sentences(t: str, d: Details) -> list[tuple[str, Fact | None, str]]:
    f = d.first("publication_date")
    if f and f.extra.get("venue"):
        return [(f'"{t}" was published in {f.extra["venue"]}.', f, f'The cited line names {f.extra["venue"]}.')]
    f = d.first("book_series", "conference")
    if f:
        return [(f'"{t}" was published in {f.value}.' if f.kind == "book_series" else f'"{t}" was published at {f.value}.',
                 f, f"The cited line names {f.value}.")]
    f = d.first("under_review")
    if f:
        where = f" at {f.value}" if f.value else ""
        return [(f'"{t}" is marked as under review{where}, not yet published.', f, 'The cited line says "Under review".')]
    arxiv = d.first("arxiv")
    if arxiv:
        return [(f'"{t}" names no journal or conference on its first pages; this copy is from arXiv (arXiv:{arxiv.extra["id"]}).',
                 arxiv, "Only the arXiv stamp identifies where this copy comes from.")]
    return [(f'"{t}": its first pages do not name a journal or conference.', None, "")]


def _author_sentences(t: str, d: Details) -> list[tuple[str, Fact | None, str]]:
    if d.authors:
        names = d.authors[0] if len(d.authors) == 1 else ", ".join(d.authors[:-1]) + " and " + d.authors[-1]
        fact = Fact("authors", names, 1, d.authors_evidence)
        return [(f'"{t}" is by {names}.', fact, "Each name is printed in the paper's front matter on page 1.")]
    if d.authors_error:
        return [(f'"{t}": its authors could not be read just now (the language model did not respond).', None, "")]
    return [(f'"{t}": no author names could be read from its first page.', None, "")]


BUILDERS = {"date": _date_sentences, "venue": _venue_sentences, "authors": _author_sentences}


def _chunk_on_page(conn: sqlite3.Connection, document_id: str, page: int) -> str:
    row = conn.execute(
        "SELECT id FROM chunks WHERE document_id = ? ORDER BY (page = ?) DESC, ABS(page - ?), ordinal LIMIT 1",
        (document_id, page, page),
    ).fetchone()
    return row[0] if row else db.chunk_id(document_id, 0)


def answer_details(conn: sqlite3.Connection, workspace_id: str, question: str, fields: list[str]) -> Answer | None:
    """The answer, or None when the workspace has no papers (normal search then refuses)."""
    docs = db.list_documents(conn, workspace_id)
    if not docs:
        return None
    named = detect_named_papers(conn, question, workspace_id)
    if named:
        docs = [d for d in docs if d["id"] in named]

    found = complete_all(conn, docs, authors="authors" in fields)

    sentences: list[Sentence] = []
    citations: list[Citation] = []
    claims: list[dict] = []
    for doc in docs:
        details = found[doc["id"]]
        title = doc.get("title") or doc["filename"]
        if details is None:
            sentences.append(Sentence(f'"{title}": its PDF file is missing, so its details cannot be read.', []))
            continue
        for name in fields:
            for text, fact, reason in BUILDERS[name](title, details):
                nums: list[int] = []
                if fact is not None:
                    n = len(citations) + 1
                    citations.append(Citation(n, _chunk_on_page(conn, doc["id"], fact.page), doc["id"], title,
                                              fact.page, "Paper details", 1.0, fact.evidence))
                    nums = [n]
                    claims.append({
                        "id": f"c{len(claims) + 1}", "text": text, "sentence_index": len(sentences),
                        "citations": nums, "chunk_ids": [citations[-1].chunk_id], "quote": fact.evidence,
                        "quote_found": True, "split_by_llm": False,
                        "label": "supported", "reason": reason, "source": "rule:paper_details",
                        "model_label": None, "model_reason": None,
                    })
                sentences.append(Sentence(text, nums, fact.evidence if fact else "", True if fact else None))

    if not citations and not any(d is not None and d.authors_error for d in found.values()):
        return Answer(question, refused=True, refusal_reason=REFUSAL_NO_DETAILS)
    answer = Answer(question, refused=False, refusal_reason=None, sentences=sentences, citations=citations)
    answer.claims = claims
    answer.verification = {"supported": len(claims), "unsupported": 0, "contradicted": 0,
                           "total": len(claims), "all_supported": True}
    return answer
