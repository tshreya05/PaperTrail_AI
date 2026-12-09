"""Retrieval: embed the question, search the workspace, and return full chunks with scores."""

import sqlite3
from dataclasses import asdict, dataclass, field

from papertrail import db
from papertrail.config import get_settings
from papertrail.retrieval.embed import get_embedder
from papertrail.retrieval.store import get_store


def index_chunks(workspace_id: str, chunks: list[dict]) -> None:
    """Embed chunks and add them to the vector store."""
    if not chunks:
        return
    embedder = get_embedder()
    vectors = embedder.embed_passages([_passage_text(c) for c in chunks])
    get_store(embedder.dim).upsert(workspace_id, chunks, vectors)


def remove_document(document_id: str) -> None:
    get_store(get_embedder().dim).delete_document(document_id)


def _search(
    conn: sqlite3.Connection, vector: list[float], workspace_id: str, k: int, document_id: str | None = None
) -> list[dict]:
    store = get_store(len(vector))
    hits = store.search(vector, workspace_id, k, document_id)
    chunks = db.get_chunks_by_ids(conn, [h.chunk_id for h in hits])
    scores = {h.chunk_id: h.score for h in hits}
    return [{**c, "score": round(scores[c["id"]], 4)} for c in chunks]


def retrieve(
    conn: sqlite3.Connection,
    question: str,
    workspace_id: str,
    k: int,
    document_id: str | None = None,
) -> list[dict]:
    """Top-k chunks for the question, best first. Each chunk dict gains a `score` (cosine, 0-1).

    With `retrieval_mode = "hybrid"` (and no document filter), keyword and vector results are
    fused; `score` is still each chunk's cosine similarity, so the refusal threshold keeps its
    calibrated meaning."""
    if get_settings().retrieval_mode == "hybrid" and document_id is None:
        return retrieve_hybrid(conn, question, workspace_id, k)
    return _search(conn, get_embedder().embed_query(question), workspace_id, k, document_id)


def fuse(rankings: list[list[str]], rrf_k: int) -> dict[str, float]:
    """Reciprocal rank fusion: each list contributes 1 / (rrf_k + rank) per item (rank from 1)."""
    fused: dict[str, float] = {}
    for ranking in rankings:
        for rank, item in enumerate(ranking, 1):
            fused[item] = fused.get(item, 0.0) + 1.0 / (rrf_k + rank)
    return fused


def cap_per_paper(ordered: list[str], doc_of: dict[str, str], k: int, max_per_paper: int) -> list[str]:
    """First k items in order, taking at most `max_per_paper` from any one paper."""
    picked, per_doc = [], {}
    for cid in ordered:
        d = doc_of[cid]
        if per_doc.get(d, 0) >= max_per_paper:
            continue
        picked.append(cid)
        per_doc[d] = per_doc.get(d, 0) + 1
        if len(picked) == k:
            break
    return picked


def retrieve_hybrid(conn: sqlite3.Connection, question: str, workspace_id: str, k: int) -> list[dict]:
    """BM25 + vector search, fused with RRF, capped per paper (PLAN.md, Day 20 pre-registration)."""
    from papertrail.retrieval.keyword import get_index

    s = get_settings()
    vector = get_embedder().embed_query(question)
    store = get_store(len(vector))
    v_hits = store.search(vector, workspace_id, s.hybrid_candidates)
    k_hits = get_index(conn, workspace_id).search(question, s.hybrid_candidates)

    doc_of = {h.chunk_id: h.document_id for h in v_hits} | {h.chunk_id: h.document_id for h in k_hits}
    cosine = {h.chunk_id: h.score for h in v_hits}
    fused = fuse([[h.chunk_id for h in v_hits], [h.chunk_id for h in k_hits]], s.rrf_k)
    ordered = sorted(fused, key=lambda cid: (fused[cid], cosine.get(cid, 0.0)), reverse=True)
    picked = cap_per_paper(ordered, doc_of, k, s.max_chunks_per_paper)

    missing = [cid for cid in picked if cid not in cosine]
    if missing:  # keyword-only hits: compute their cosine from the stored vectors
        for cid, vec in store.vectors(missing).items():
            cosine[cid] = sum(a * b for a, b in zip(vector, vec))

    chunks = db.get_chunks_by_ids(conn, picked)
    return [{**c, "score": round(cosine.get(c["id"], 0.0), 4), "rrf": round(fused[c["id"]], 5)} for c in chunks]


@dataclass
class PaperEvidence:
    document_id: str
    title: str
    filename: str
    top_score: float | None
    above_threshold: bool  # best match >= min_relevance; below it the paper likely does not address the question
    chunks: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def retrieve_per_document(
    conn: sqlite3.Connection,
    question: str,
    workspace_id: str,
    k: int,
    document_ids: list[str] | None = None,
) -> list[PaperEvidence]:
    """Top-k chunks from each paper separately, for cross-paper questions.

    A whole-workspace search can return chunks from only the one or two papers that match
    best, hiding papers that take a different position. Searching each paper on its own
    guarantees every paper gets a hearing. The question is embedded once. Papers are
    returned in workspace order, so the evidence map has a stable layout."""
    vector = get_embedder().embed_query(question)
    threshold = get_settings().min_relevance
    out = []
    for d in db.list_documents(conn, workspace_id):
        if document_ids is not None and d["id"] not in document_ids:
            continue
        chunks = _search(conn, vector, workspace_id, k, document_id=d["id"])
        top = chunks[0]["score"] if chunks else None
        out.append(PaperEvidence(d["id"], d["title"], d["filename"], top, top is not None and top >= threshold, chunks))
    return out


def _passage_text(chunk: dict) -> str:
    """Prefix the section heading so a chunk is findable by its topic, not only its words."""
    section = (chunk.get("section") or "").split(" > ")[-1]
    return f"{section}\n{chunk['text']}" if section else chunk["text"]
