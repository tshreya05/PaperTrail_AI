"""Cross-paper evidence map: for one question, label each paper's stance with its evidence.

Stances (relative to the question read as a yes/no proposition):
- supporting: the paper's own results or statements answer "yes"
- contradicting: the paper's own results or statements answer "no"
- not_addressing: the paper does not answer it, or the evidence is unclear

Labels are deliberately conservative (PLAN.md, risks): papers that differ in setup are not
treated as disagreeing, and uncertainty means "not addressing". Each paper gets its own
retrieval (Day 11) and its own LLM call, seeing only its own passages. The model copies a
quote before labelling, and code enforces these rules:
- a paper whose best passage is below the relevance threshold is "not addressing" (no LLM);
- a supporting/contradicting label whose quote is not found in the paper's passages is
  downgraded to "not addressing" and marked, so the effect can be measured.

Prompt v2 (default; fixes for eval/FAILURES.md F6):
- the model answers the question "yes / no / unclear" from the paper's evidence, and code
  maps yes -> supporting, no -> contradicting. Asking a small model whether evidence
  "supports" a negatively framed question ("Is X necessary?") flipped its polarity;
- the model also says whether its quote is the paper's own finding or a description of
  other work, and code decides when the quote cannot decide a stance (rule:other_work,
  see `is_other_work`):
    * evidence_type "other_work": always discarded;
    * evidence_type "own_finding": kept, unless the quote attributes the finding to the
      cited work, i.e. the citation is the subject of a reporting verb ("Kitaev et al.
      (2020) show that ...", "according to (Vaswani et al., 2017)"). A citation alone
      does not discard it: benchmark and comparison papers name the systems they measure
      with citations ("the Reformer model (Kitaev et al., 2020) is about 80% the speed of
      vanilla Transformer"), and those measurements are the paper's own (F7);
    * any other evidence_type (none, empty): a citation anywhere in the quote still
      discards it, as before;
- the paper's abstract is always among its passages, so headline results are in view.
Prompt v1 is kept unchanged so earlier runs can be reproduced; it never used the
other-work rule. The F7 change above applies to v2 only.
"""

import re
import sqlite3
import time
from dataclasses import asdict, dataclass, field

from pydantic import BaseModel

from papertrail import db, llm
from papertrail.answer.quotes import locate
from papertrail.config import get_settings
from papertrail.retrieval.search import PaperEvidence, retrieve_per_document

STANCES = ["supporting", "contradicting", "not_addressing"]

SYSTEM_V1 = """You decide what ONE research paper says about a question, using ONLY the passages given from that paper.

Read the question as a yes/no statement. Then choose:
- "supporting": the paper's own results or statements clearly answer YES.
- "contradicting": the paper's own results or statements clearly answer NO.
- "not_addressing": the passages do not answer the question, or the answer is unclear.

Be conservative:
- Different experimental settings, datasets, or goals are NOT a contradiction. Contradicting means the paper reports a result or claim that conflicts with the statement.
- Mentioning the topic, or citing other work about it, is not enough. The paper's own findings must answer it.
- If you are unsure, choose "not_addressing".

Steps: first set "quote" to an exact phrase of 5 to 25 words copied word for word from the passage that best decides the answer (or "" if none). Then set "passage" to that passage's label. Then write "reason": one sentence explaining the stance, in the third person ("the authors report..."). Then give "stance"."""

SYSTEM_V2 = """You read passages from ONE research paper and answer a yes/no question using ONLY that paper's own findings.

Answer:
- "yes": the paper's own results or conclusions clearly answer the question with yes.
- "no": the paper's own results or conclusions clearly answer the question with no.
- "unclear": the passages do not answer it, or the answer is mixed or unclear.

Think about the question literally. For example, if the question asks "Is X necessary?" and the paper shows that something without X works just as well, the answer is "no".

Only the paper's OWN findings count. A sentence that describes or cites other papers' work (for example "Model Y (Smith et al., 2017) achieves...") is not the paper's own finding. Different datasets or settings are not a "no". If unsure, answer "unclear".

Steps: first set "quote" to an exact phrase of 5 to 25 words copied word for word from the passage that best decides the answer (or "" if none). Set "passage" to its label. Set "evidence_type" to "own_finding" if the quote reports this paper's own result or conclusion, "other_work" if it describes other papers, or "none" if there is no relevant quote. Write "reason": one sentence in the third person ("the authors report..."). Then give "answer"."""

SYSTEM = {1: SYSTEM_V1, 2: SYSTEM_V2}
ANSWER_TO_STANCE = {"yes": "supporting", "no": "contradicting", "unclear": "not_addressing"}

# Author-year citations "(Vaswani et al., 2017)", "(Gehring and Auli, 2017)" or numeric "[12]", "[3, 7]".
CITATION = re.compile(
    r"\([A-Z][\w'-]+(?: et al\.?| and [A-Z][\w'-]+)?,? (?:19|20)\d{2}[a-z]?\)"
    r"|\[\d+(?:\s*[,–-]\s*\d+)*\]"
)


class StanceOut(BaseModel):
    quote: str
    passage: str
    reason: str
    stance: str = "not_addressing"  # v1
    answer: str = ""  # v2: yes / no / unclear
    evidence_type: str = ""  # v2: own_finding / other_work / none


def stance_schema(labels: list[str], version: int = 2) -> dict:
    """Property order is generation order: evidence first, verdict last."""
    if version == 1:
        item = {
            "quote": {"type": "string"},
            "passage": {"type": "string", "enum": labels},
            "reason": {"type": "string"},
            "stance": {"type": "string", "enum": STANCES},
        }
    else:
        item = {
            "quote": {"type": "string"},
            "passage": {"type": "string", "enum": labels},
            "evidence_type": {"type": "string", "enum": ["own_finding", "other_work", "none"]},
            "reason": {"type": "string"},
            "answer": {"type": "string", "enum": ["yes", "no", "unclear"]},
        }
    return {"type": "object", "properties": item, "required": list(item)}


def cites_other_work(quote: str) -> bool:
    return bool(CITATION.search(quote))


# A citation as the subject of a reporting verb: the quote attributes the finding to the cited work.
_AUTHOR = r"[A-Z][\w'-]+(?:\s+et\s+al\.?|\s+(?:and|&)\s+[A-Z][\w'-]+)?"
_YEAR = r"(?:19|20)\d{2}[a-z]?"
_NUMBER = r"\[\d+(?:\s*[,–-]\s*\d+)*\]"
_CITATION_MARK = rf"(?:\({_AUTHOR},?\s*{_YEAR}\)|{_AUTHOR}\s*\(\s*{_YEAR}\s*\)|{_AUTHOR}\s*{_NUMBER}|{_NUMBER})"
_REPORTING_VERB = (
    r"(?i:(?:(?:also|first|previously|recently|already)\s+)?"
    r"(?:show(?:s|ed|n)?|found|finds?|report(?:s|ed)?|propos(?:e|es|ed)|introduc(?:e|es|ed)"
    r"|demonstrat(?:e|es|ed)|observ(?:e|es|ed)|argu(?:e|es|ed)|claim(?:s|ed)?|suggest(?:s|ed)?"
    r"|note[sd]?|conclud(?:e|es|ed)|prov(?:e|es|ed|en)|present(?:s|ed)?|describ(?:e|es|ed)"
    r"|stat(?:e|es|ed))\b)"
)
_ATTRIBUTION_LEAD_IN = (
    r"(?i:according\s+to|as\s+(?:shown|reported|found|demonstrated|described|noted|proposed|observed)\s+(?:by|in))"
)
_ATTRIBUTION = re.compile(
    rf"{_CITATION_MARK}\s*,?\s*{_REPORTING_VERB}"
    rf"|{_ATTRIBUTION_LEAD_IN}\s+(?:{_AUTHOR}|[(\[])"
)


def attributes_finding_to_cited_work(quote: str) -> bool:
    """True when the quote credits a finding to the cited work: the citation is the subject
    of a reporting verb ("Kitaev et al. (2020) show that ...", "[9] reports ...") or follows
    "according to" / "as shown by". A citation that merely names a system the paper
    measured ("the Reformer model (Kitaev et al., 2020) is about 80% the speed ...") is not
    an attribution."""
    return bool(_ATTRIBUTION.search(quote))


def is_other_work(quote: str, evidence_type: str | None) -> bool:
    """Prompt v2 rule: can this quote not decide the paper's stance because it reports
    other work? The model's own_finding label is not overridden by a citation alone."""
    if evidence_type == "other_work":
        return True
    if evidence_type == "own_finding":
        return attributes_finding_to_cited_work(quote)
    return cites_other_work(quote) or attributes_finding_to_cited_work(quote)


@dataclass
class PaperStance:
    document_id: str
    title: str
    stance: str
    reason: str
    quote: str
    quote_found: bool | None
    passage: dict | None  # id, page, section, text, score of the deciding passage
    top_score: float | None
    source: str  # "llm", "rule:below_threshold", "rule:quote_not_found", "rule:other_work", "rule:no_passages"
    model_stance: str | None = None  # the model's label before any rule changed it
    evidence_type: str | None = None  # v2: own_finding / other_work / none


@dataclass
class EvidenceMap:
    question: str
    papers: list[PaperStance] = field(default_factory=list)
    latency_ms: int = 0
    run_id: str | None = None

    @property
    def counts(self) -> dict:
        return {s: sum(p.stance == s for p in self.papers) for s in STANCES}

    def to_dict(self) -> dict:
        return {**asdict(self), "counts": self.counts}


def _passage(chunk: dict) -> dict:
    return {k: chunk.get(k) for k in ("id", "page", "section", "text", "score")}


def label_paper(question: str, paper: PaperEvidence) -> PaperStance:
    base = dict(document_id=paper.document_id, title=paper.title, top_score=paper.top_score)
    if not paper.chunks:
        return PaperStance(**base, stance="not_addressing", reason="No passages from this paper were retrieved.",
                           quote="", quote_found=None, passage=None, source="rule:no_passages")
    if not paper.above_threshold:
        return PaperStance(**base, stance="not_addressing",
                           reason="No passage in this paper is relevant enough to the question.",
                           quote="", quote_found=None, passage=_passage(paper.chunks[0]), source="rule:below_threshold")

    version = get_settings().stance_prompt_version
    labels = [f"P{i}" for i in range(1, len(paper.chunks) + 1)]
    passages = "\n\n".join(
        f"[{label}] page {c['page']}" + (f" — {c['section'].split(' > ')[-1]}" if c.get("section") else "") + f"\n{c['text']}"
        for label, c in zip(labels, paper.chunks)
    )
    user = f"Paper: {paper.title}\n\nPassages:\n\n{passages}\n\nQuestion: {question}"
    out = llm.complete_json(SYSTEM[version], user, StanceOut, schema=stance_schema(labels, version))

    if version == 1:
        stance = out.stance if out.stance in STANCES else "not_addressing"
    else:
        stance = ANSWER_TO_STANCE.get(out.answer, "not_addressing")
    evidence_type = out.evidence_type or None

    chosen = paper.chunks[labels.index(out.passage)] if out.passage in labels else paper.chunks[0]
    quote = out.quote.strip()
    found_in = locate(quote, [c["text"] for c in paper.chunks]) if quote else []
    if found_in and paper.chunks.index(chosen) not in found_in:
        chosen = paper.chunks[found_in[0]]  # repair the passage label, as for answer citations
    quote_found = bool(found_in) if quote else False

    common = dict(quote=quote, quote_found=quote_found, passage=_passage(chosen), model_stance=stance, evidence_type=evidence_type)
    if stance != "not_addressing" and not quote_found:
        return PaperStance(**base, **common, stance="not_addressing", source="rule:quote_not_found",
                           reason=f"Downgraded: the model said {stance}, but its quoted evidence was not found in the paper. ({out.reason.strip()})")
    if version >= 2 and stance != "not_addressing" and is_other_work(quote, evidence_type):
        return PaperStance(**base, **common, stance="not_addressing", source="rule:other_work",
                           reason=f"Downgraded: the model said {stance}, but its evidence describes other papers' work, not this paper's findings. ({out.reason.strip()})")
    return PaperStance(**base, **common, stance=stance, reason=out.reason.strip(), source="llm")


def add_abstract(conn: sqlite3.Connection, paper: PaperEvidence) -> None:
    """Put the paper's abstract first among its passages (if retrieval did not already find
    it), so its headline result is always in view. Its retrieval score is left as None."""
    if not paper.chunks or not paper.above_threshold:
        return
    abstract = db.get_abstract_chunk(conn, paper.document_id)
    if abstract and abstract["id"] not in {c["id"] for c in paper.chunks}:
        paper.chunks.insert(0, {**abstract, "score": None})


def build_evidence_map(
    conn: sqlite3.Connection,
    workspace_id: str,
    question: str,
    *,
    k: int = 4,
    document_ids: list[str] | None = None,
) -> EvidenceMap:
    started = time.perf_counter()
    papers = retrieve_per_document(conn, question, workspace_id, k, document_ids)
    if get_settings().stance_prompt_version >= 2:
        for p in papers:
            add_abstract(conn, p)
    emap = EvidenceMap(question, [label_paper(question, p) for p in papers])
    emap.latency_ms = int((time.perf_counter() - started) * 1000)
    emap.run_id = db.log_run(
        conn,
        workspace_id=workspace_id,
        question=question,
        mode="evidence_map",
        config={**get_settings().snapshot(), "evidence_k": k},
        retrieved=[{"document_id": p.document_id, "chunks": [{"chunk_id": c["id"], "page": c["page"], "score": c["score"]} for c in p.chunks]}
                   for p in papers],
        evidence=[asdict(p) for p in emap.papers],
        latency_ms=emap.latency_ms,
    )
    return emap
