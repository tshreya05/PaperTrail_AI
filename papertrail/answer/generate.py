"""Grounded answering: retrieve, refuse if nothing relevant, answer from sources only, cite.

The model sees retrieved chunks labelled S1..Sk and must answer in JSON: a list of
sentences, each with the labels of the sources that support it. Labels are short because
small local models copy short IDs far more reliably than long ones. The labels are then
mapped back to chunk IDs, pages, and papers, and renumbered [1], [2], ... in order of use.
Sentence-level citations are what the Week 2 claim verifier checks.

Prompt v2 (default) adds quote-then-cite: for each sentence the model first copies a short
exact phrase from the source it relies on. Small models often write a correct sentence
but attach the wrong label (eval/FAILURES.md, F1). The quote is located in the sources by
code, and when the model's label does not contain it, the citation is repaired to the
source that does. Prompt v1 is kept unchanged so earlier runs can be reproduced.
"""

import sqlite3
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field

from pydantic import BaseModel

from papertrail import db, llm
from papertrail.answer.quotes import locate
from papertrail.config import get_settings
from papertrail.retrieval.search import retrieve
from papertrail.verify.claims import split_claims
from papertrail.verify.verifier import summarize, verdict_dicts, verify_claims

SYSTEM_V1 = """You answer questions about research papers using ONLY the numbered sources provided.

Rules:
- Use only facts stated in the sources. Do not use outside knowledge.
- Write 1 to 5 short sentences. Each sentence makes one point.
- Every sentence must list the source labels (e.g. "S2") that directly support it.
- Copy numbers, names, and terms exactly as the sources state them.
- If the sources do not contain the answer, set "answerable" to false and leave "sentences" empty.
- Do not mention the sources or labels inside the sentence text itself."""

SYSTEM_V2 = """You answer questions about research papers using ONLY the numbered sources provided.

Rules:
- Use only facts stated in the sources. Do not use outside knowledge.
- Write 1 to 5 short sentences. Each sentence makes one point.
- For each sentence, first set "quote" to an exact phrase of 5 to 20 words copied word for word from ONE source that supports the sentence. Then write the sentence. Then list in "sources" the label of the source the quote was copied from.
- Copy numbers, names, and terms exactly as the sources state them.
- Write in the third person ("the authors", "the model", "the paper"). Never write "we" or "our".
- If the sources do not contain the answer, set "answerable" to false and leave "sentences" empty.
- Do not mention the sources or labels inside the sentence text itself."""

# v3 (v2 configuration, PLAN.md pre-registration of 10 Dec): one rule replaced, verbatim, to
# stop answers dropping figures and parts of the question (FAILURES.md F10).
SYSTEM_V3 = SYSTEM_V2.replace(
    "- Write 1 to 5 short sentences. Each sentence makes one point.",
    "- Write 1 to 6 short sentences. Each sentence makes one point. Answer every part of the question, "
    "and include the numbers (sizes, scores, counts) the sources give for it.",
)
assert SYSTEM_V3 != SYSTEM_V2

SYSTEM = {1: SYSTEM_V1, 2: SYSTEM_V2, 3: SYSTEM_V3}

REFUSAL_NO_MATCH = "I couldn't find anything relevant to this question in the papers in this workspace."
REFUSAL_MODEL = "The retrieved passages don't contain an answer to this question."
REFUSAL_UNVERIFIED = "An answer was drafted, but none of its claims could be verified against the cited passages."
SEVERITY = {"supported": 0, "unsupported": 1, "contradicted": 2}


class AnswerSentence(BaseModel):
    text: str
    sources: list[str]
    quote: str = ""  # prompt v2 only


class AnswerOut(BaseModel):
    answerable: bool
    sentences: list[AnswerSentence]


def answer_schema(labels: list[str], version: int = 2) -> dict:
    """AnswerOut's schema with `sources` restricted to the labels actually shown.
    Property order is generation order: in v2 the quote comes before the sentence."""
    sources = {"type": "array", "items": {"type": "string", "enum": labels}}
    if version == 1:
        item = {"text": {"type": "string"}, "sources": sources}
    else:
        item = {"quote": {"type": "string"}, "text": {"type": "string"}, "sources": sources}
    return {
        "type": "object",
        "properties": {
            "answerable": {"type": "boolean"},
            "sentences": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": item,
                    "required": list(item),
                },
            },
        },
        "required": ["answerable", "sentences"],
    }


@dataclass
class Citation:
    n: int  # display number, [1], [2], ...
    chunk_id: str
    document_id: str
    document_title: str
    page: int
    section: str
    score: float
    text: str


@dataclass
class Sentence:
    text: str
    citations: list[int]  # display numbers
    quote: str = ""
    quote_found: bool | None = None  # None when the prompt asked for no quote
    citation_repaired: bool = False  # True when the model's label did not contain its quote


@dataclass
class Answer:
    question: str
    refused: bool
    refusal_reason: str | None
    sentences: list[Sentence] = field(default_factory=list)
    citations: list[Citation] = field(default_factory=list)
    retrieved: list[dict] = field(default_factory=list)  # chunk_id, page, score for every retrieved chunk
    top_score: float | None = None
    latency_ms: int = 0
    run_id: str | None = None
    claims: list[dict] = field(default_factory=list)  # claim fields + label, reason, source
    verification: dict | None = None  # label counts; None when verification was off
    # Refused answers only: the best retrieved passages, so the user can check for themselves.
    closest_passages: list[dict] = field(default_factory=list)
    # Set only when force=True answered past the relevance threshold.
    low_confidence: bool = False
    low_confidence_reason: str | None = None
    # Set only for a follow-up rewritten into a complete question: what the user typed. `question`
    # is then the rewritten question, which is what was searched and answered.
    typed_question: str | None = None

    @property
    def text(self) -> str:
        """The answer as drafted, before verification."""
        if self.refused:
            return self.refusal_reason or ""
        return " ".join(_cite(s.text, s.citations) for s in self.sentences)

    @property
    def flagged_text(self) -> str | None:
        """Drafted answer with each sentence tagged by its worst claim label (if not supported)."""
        if self.verification is None or self.refused:
            return None
        parts = []
        for i, s in enumerate(self.sentences):
            labels = [c["label"] for c in self.claims if c["sentence_index"] == i]
            worst = max(labels, key=SEVERITY.get, default="supported")
            parts.append(_cite(s.text, s.citations) + ("" if worst == "supported" else f" [{worst}]"))
        return " ".join(parts)

    @property
    def verified_text(self) -> str | None:
        """Only the supported claims; a refusal if none survive."""
        if self.verification is None or self.refused:
            return None
        kept = [_cite(c["text"], c["citations"]) for c in self.claims if c["label"] == "supported"]
        return " ".join(kept) if kept else REFUSAL_UNVERIFIED

    def final_text(self, policy: str) -> str:
        """What the user is shown: "flag" keeps everything and tags it; "remove" keeps supported claims only."""
        if self.verification is None or self.refused:
            return self.text
        return self.verified_text if policy == "remove" else self.flagged_text

    def to_dict(self, policy: str = "flag") -> dict:
        d = asdict(self)
        if not self.refused:
            del d["closest_passages"]  # answered responses keep exactly their previous fields
        if not self.low_confidence:  # responses without a forced answer keep exactly their old fields
            del d["low_confidence"], d["low_confidence_reason"]
        if self.typed_question is None:  # nor do questions that were not rewritten
            del d["typed_question"]
        return {
            **d,
            "answer": self.text,
            "answer_flagged": self.flagged_text,
            "answer_verified": self.verified_text,
            "final_answer": self.final_text(policy),
            "policy": policy if self.verification is not None else None,
        }


def _cite(text: str, nums: list[int]) -> str:
    return text + ("" if not nums else " " + "".join(f"[{n}]" for n in nums))


CLOSEST_PASSAGES = 3


def closest_passages(chunks: list[dict], n: int = CLOSEST_PASSAGES) -> list[dict]:
    """The n best of the already-retrieved chunks, highest score first (hybrid retrieval is
    not ordered by cosine score, so sort). No new search or model call."""
    best = sorted(chunks, key=lambda c: c["score"], reverse=True)[:n]
    return [
        {"chunk_id": c["id"], "document_id": c["document_id"], "document_title": c["document_title"],
         "page": c["page"], "section": c.get("section") or "", "text": c["text"], "score": c["score"]}
        for c in best
    ]


def format_sources(chunks: list[dict]) -> str:
    parts = []
    for i, c in enumerate(chunks, 1):
        section = (c.get("section") or "").split(" > ")[-1]
        head = f"[S{i}] {c['document_title']} — page {c['page']}" + (f" — {section}" if section else "")
        parts.append(f"{head}\n{c['text']}")
    return "\n\n".join(parts)


def resolve_labels(model_labels: list[str], quote: str, chunks: list[dict]) -> tuple[list[str], bool | None, bool]:
    """Decide which sources a sentence cites. Returns (labels, quote_found, repaired).

    Without a quote, keep the model's valid labels. With a quote, keep the model's labels
    that contain it; if none do, cite the best-ranked source that does. If the quote is
    not found anywhere, keep the model's labels and flag it for verification."""
    valid = [f"S{i}" for i in range(1, len(chunks) + 1)]
    labels = list(dict.fromkeys(label for label in model_labels if label in valid))
    if not quote.strip():
        return labels, None, False
    found = [valid[i] for i in locate(quote, [c["text"] for c in chunks])]
    if not found:
        return labels, False, False
    kept = [label for label in labels if label in found]
    if kept:
        return kept, True, kept != labels
    return [found[0]], True, True


def build_answer(question: str, chunks: list[dict], out: AnswerOut) -> Answer:
    """Map S-labels back to chunks and renumber citations in order of first use."""
    by_label = {f"S{i}": c for i, c in enumerate(chunks, 1)}
    order: dict[str, int] = {}
    sentences = []
    for s in out.sentences:
        text = s.text.strip()
        if not text:
            continue
        labels, quote_found, repaired = resolve_labels(s.sources, s.quote, chunks)
        nums: list[int] = []
        for label in labels:
            n = order.setdefault(label, len(order) + 1)
            if n not in nums:
                nums.append(n)
        sentences.append(Sentence(text, sorted(nums), s.quote.strip(), quote_found, repaired))

    citations = []
    for label, n in sorted(order.items(), key=lambda kv: kv[1]):
        c = by_label[label]
        citations.append(
            Citation(n, c["id"], c["document_id"], c["document_title"], c["page"], c["section"] or "", c["score"], c["text"])
        )

    if not out.answerable or not sentences:
        return Answer(question, refused=True, refusal_reason=REFUSAL_MODEL)
    return Answer(question, refused=False, refusal_reason=None, sentences=sentences, citations=citations)


def verify_answer(answer: Answer) -> None:
    """Split the answer into claims and label each against its cited passages (in place)."""
    claims = split_claims(answer.question, answer)
    verdicts = verify_claims(claims, {c.chunk_id: c.text for c in answer.citations})
    answer.claims = [{**c.to_dict(), **{k: v for k, v in vd.items() if k != "claim_id"}}
                     for c, vd in zip(claims, verdict_dicts(verdicts))]
    answer.verification = summarize(verdicts)


def ask(
    conn: sqlite3.Connection,
    workspace_id: str,
    question: str,
    *,
    k: int | None = None,
    verify: bool | None = None,
    force: bool = False,
    progress: Callable[[str], None] | None = None,
    history: list | None = None,
) -> Answer:
    """force=True skips only the relevance threshold: the model is called even when the best
    passage scores below settings.min_relevance (it may still decline). Such an answer is marked
    low_confidence. Nothing retrieved is still refused: there is nothing to answer from.

    `progress`, if given, is called with each stage as it starts: "searching", "writing",
    "checking" (only when claims are verified), then "done", or "refused" when retrieval
    finds nothing relevant enough. It does not change the answer.

    `history`, the conversation's earlier turns (papertrail.answer.followup.Turn), lets a
    follow-up such as "Who wrote it?" be rewritten into a complete question first. Without it
    the question is answered exactly as typed."""
    report = progress or (lambda stage: None)
    s = get_settings()
    verify = s.verify_claims if verify is None else verify
    started = time.perf_counter()
    report("searching")
    typed = question
    if history and s.follow_ups:
        from papertrail.answer.followup import standalone

        question = standalone(question, history) or question
    details_answer = None
    if s.paper_details:  # "When was it published?", "Who wrote it?": read from the papers' first pages
        from papertrail.answer.details import answer_details, detail_fields

        titles = [d.get("title") or "" for d in db.list_documents(conn, workspace_id)]
        fields = detail_fields(question, titles)
        details_answer = answer_details(conn, workspace_id, question, fields) if fields else None
    chunks = [] if details_answer is not None else retrieve(conn, question, workspace_id, k or s.top_k)
    top = max(c["score"] for c in chunks) if chunks else None  # best cosine (hybrid order is not by cosine)
    below = bool(chunks) and top < s.min_relevance

    if details_answer is not None:
        answer = details_answer
    elif not chunks or (below and not force):
        answer = Answer(question, refused=True, refusal_reason=REFUSAL_NO_MATCH)
    else:
        labels = [f"S{i}" for i in range(1, len(chunks) + 1)]
        user = f"Sources:\n\n{format_sources(chunks)}\n\nQuestion: {question}"
        v = s.answer_prompt_version
        report("writing")
        out = llm.complete_json(SYSTEM[v], user, AnswerOut, schema=answer_schema(labels, v))
        answer = build_answer(question, chunks, out)
        if verify and not answer.refused:
            report("checking")
            verify_answer(answer)
        if below and not answer.refused:  # only reachable with force=True
            answer.low_confidence = True
            answer.low_confidence_reason = f"best passage scored {top:.3f}, below the threshold {s.min_relevance:g}"

    if question != typed:
        answer.typed_question = typed
    if answer.refused:
        answer.closest_passages = closest_passages(chunks)
    answer.retrieved = [{"chunk_id": c["id"], "page": c["page"], "score": c["score"]} for c in chunks]
    answer.top_score = top
    answer.latency_ms = int((time.perf_counter() - started) * 1000)
    answer.run_id = db.log_run(
        conn,
        workspace_id=workspace_id,
        question=question,
        mode="details" if details_answer is not None else "answer+verify" if answer.verification is not None else "answer",
        config=s.snapshot(),
        retrieved=answer.retrieved,
        answer={
            "refused": answer.refused,
            "refusal_reason": answer.refusal_reason,
            "text": answer.text,
            "flagged": answer.flagged_text,
            "verified": answer.verified_text,
            "sentences": [asdict(x) for x in answer.sentences],
            "citations": [{"n": c.n, "chunk_id": c.chunk_id, "page": c.page} for c in answer.citations],
            # Only when force=True bypassed the threshold, so default runs are logged as before.
            **({"forced": True, "low_confidence": answer.low_confidence,
                "low_confidence_reason": answer.low_confidence_reason} if force and below else {}),
            **({"typed_question": typed} if question != typed else {}),
        },
        claims=answer.claims or None,
        latency_ms=answer.latency_ms,
    )
    report("refused" if answer.refusal_reason == REFUSAL_NO_MATCH else "done")
    return answer
