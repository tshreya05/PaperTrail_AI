"""Retrieval: embed the question, search the workspace, and return full chunks with scores."""

import sqlite3
import threading
from dataclasses import asdict, dataclass, field

from papertrail import db
from papertrail.config import get_settings
from papertrail.retrieval.embed import get_embedder
from papertrail.retrieval.store import get_store


# One paper is embedded at a time. Each embedding run holds its own working memory (several GB
# for bge-m3 on CPU), so simultaneous uploads queue here instead of running out of memory.
# Questions are not held up: a query is embedded separately and is tiny.
_EMBED_LOCK = threading.Lock()


def embed_chunks(chunks: list[dict]) -> list[list[float]]:
    """Vectors for chunks (needs only their `section` and `text`). The slow step: about a minute
    per paper with bge-m3 on CPU, so callers run it before opening a database write."""
    if not chunks:
        return []
    texts = [_passage_text(c) for c in chunks]
    with _EMBED_LOCK:
        return get_embedder().embed_passages(texts)


def add_vectors(workspace_id: str, chunks: list[dict], vectors: list[list[float]]) -> None:
    """Store precomputed vectors for chunks that now have IDs (from the database)."""
    if chunks:
        get_store(get_embedder().dim).upsert(workspace_id, chunks, vectors)


def index_chunks(workspace_id: str, chunks: list[dict]) -> None:
    """Embed chunks and add them to the vector store."""
    add_vectors(workspace_id, chunks, embed_chunks(chunks))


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
    calibrated meaning. With `named_paper_retrieval` on, a question that names 2-4 papers is
    searched in each named paper separately (see `retrieve_named`)."""
    if document_id is not None:  # one paper chosen by the caller: vector search, as before
        return _search(conn, get_embedder().embed_query(question), workspace_id, k, document_id)
    s = get_settings()
    if s.named_paper_retrieval or s.subquestion_retrieval or s.multi_paper_fusion:
        from papertrail.retrieval.named import detect_named_papers

        named = detect_named_papers(conn, question, workspace_id)
        if 2 <= len(named) <= MAX_NAMED_PAPERS:
            if s.multi_paper_fusion:
                queries = subqueries_for(conn, question, named)
                return retrieve_fused(conn, question, workspace_id, s.multi_paper_top_k, named, queries)
            queries = subqueries_for(conn, question, named) if s.subquestion_retrieval else None
            return retrieve_named(conn, question, workspace_id, k, named, queries)
    return _retrieve_one(conn, question, workspace_id, k)


def retrieve_fused(
    conn: sqlite3.Connection,
    question: str,
    workspace_id: str,
    k: int,
    document_ids: list[str],
    subqueries: list[str] | None = None,
    use_keyword: bool = True,
) -> list[dict]:
    """Combined multi-paper retrieval (PLAN.md, combined multi-paper retrieval pre-registration).

    Each named paper is searched with the original question and its sub-query (if it has a
    different one), by vector and BM25 (top `hybrid_candidates` each, restricted to that
    paper); the rankings are merged with RRF. k slots are shared with `split_k`, remainder to
    the papers with the best top cosine. `score` is the cosine to the original question, so
    the refusal threshold keeps its meaning; chunks are returned best-first by it."""
    from papertrail.retrieval.keyword import get_index

    s = get_settings()
    embedder = get_embedder()
    q_vec = embedder.embed_query(question)
    store = get_store(len(q_vec))
    index = get_index(conn, workspace_id) if use_keyword else None
    subqueries = subqueries or [question] * len(document_ids)
    most = split_k(k, len(document_ids))[0]

    per_paper: dict[str, list[str]] = {}
    reranked: dict[str, float] = {}
    fused_of: dict[str, float] = {}
    cosine: dict[str, float] = {}
    for doc, sub in zip(document_ids, subqueries):
        queries = [question] + ([sub] if sub and sub.strip() != question.strip() else [])
        rankings = []
        for q in queries:
            vec = q_vec if q == question else embedder.embed_query(q)
            v_hits = store.search(vec, workspace_id, s.hybrid_candidates, doc)
            if q == question:
                cosine.update({h.chunk_id: h.score for h in v_hits})
            rankings.append([h.chunk_id for h in v_hits])
            if index is not None:
                rankings.append([h.chunk_id for h in index.search(q, s.hybrid_candidates, doc)])
        fused = fuse(rankings, s.rrf_k)
        fused_of.update(fused)
        ranked = sorted(fused, key=lambda cid: (fused[cid], cosine.get(cid, 0.0)), reverse=True)
        if s.reranker_model:  # v2: the cross-encoder re-sorts this paper's top candidates
            ranked, scores = rerank_ids(conn, question, ranked[: s.hybrid_candidates])
            reranked.update(scores)
        per_paper[doc] = ranked[:most]

    missing = [cid for ids in per_paper.values() for cid in ids if cid not in cosine]
    if missing:  # found only by the sub-query or BM25: cosine to the original question from stored vectors
        for cid, vec in store.vectors(missing).items():
            cosine[cid] = sum(a * b for a, b in zip(q_vec, vec))

    order = sorted(document_ids, key=lambda d: max((cosine.get(c, 0.0) for c in per_paper[d]), default=-1.0), reverse=True)
    picked = [cid for d, n in zip(order, split_k(k, len(order))) for cid in per_paper[d][:n]]
    chunks = db.get_chunks_by_ids(conn, picked)
    out = [{**c, "score": round(cosine.get(c["id"], 0.0), 4), "rrf": round(fused_of[c["id"]], 5)} for c in chunks]
    for c in out:
        if c["id"] in reranked:
            c["rerank"] = round(reranked[c["id"]], 4)
    return sorted(out, key=lambda c: c["score"], reverse=True)


def subqueries_for(conn: sqlite3.Connection, question: str, document_ids: list[str]) -> list[str]:
    """One search query per paper, written by the model from the question and the titles."""
    from papertrail.retrieval.subquestions import write_subqueries

    titles = [(db.get_document(conn, d) or {}).get("title") or "" for d in document_ids]
    return write_subqueries(question, titles)


MAX_NAMED_PAPERS = 4


def _retrieve_one(
    conn: sqlite3.Connection, question: str, workspace_id: str, k: int, document_id: str | None = None
) -> list[dict]:
    if get_settings().retrieval_mode == "hybrid":
        return retrieve_hybrid(conn, question, workspace_id, k, document_id)
    return _search(conn, get_embedder().embed_query(question), workspace_id, k, document_id)


def split_k(k: int, n: int) -> list[int]:
    """Share k slots among n papers: k // n each, the remainder to the first papers."""
    return [k // n + (1 if i < k % n else 0) for i in range(n)]


def retrieve_named(
    conn: sqlite3.Connection,
    question: str,
    workspace_id: str,
    k: int,
    document_ids: list[str],
    queries: list[str] | None = None,
) -> list[dict]:
    """k chunks shared among the named papers, each searched on its own with the active mode;
    papers with the best top score get the remainder slots. Merged best-first by cosine
    (PLAN.md, named-paper retrieval pre-registration). With `queries` (one per paper), each
    paper is searched with its own query and `score` is the cosine to that query (PLAN.md,
    per-paper sub-questions pre-registration)."""
    most = split_k(k, len(document_ids))[0]
    queries = queries or [question] * len(document_ids)
    per_paper = {d: _retrieve_one(conn, q, workspace_id, most, d) for d, q in zip(document_ids, queries)}
    order = sorted(document_ids, key=lambda d: max((c["score"] for c in per_paper[d]), default=-1.0), reverse=True)
    merged = [c for d, n in zip(order, split_k(k, len(order))) for c in per_paper[d][:n]]
    return sorted(merged, key=lambda c: c["score"], reverse=True)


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


def retrieve_hybrid(
    conn: sqlite3.Connection, question: str, workspace_id: str, k: int, document_id: str | None = None
) -> list[dict]:
    """BM25 + vector search, fused with RRF, capped per paper (PLAN.md, Day 20 pre-registration).
    With `document_id`, both searches are restricted to that paper (and the cap does not apply)."""
    from papertrail.retrieval.keyword import get_index

    s = get_settings()
    vector = get_embedder().embed_query(question)
    store = get_store(len(vector))
    v_hits = store.search(vector, workspace_id, s.hybrid_candidates, document_id)
    k_hits = get_index(conn, workspace_id).search(question, s.hybrid_candidates, document_id)

    doc_of = {h.chunk_id: h.document_id for h in v_hits} | {h.chunk_id: h.document_id for h in k_hits}
    cosine = {h.chunk_id: h.score for h in v_hits}
    fused = fuse([[h.chunk_id for h in v_hits], [h.chunk_id for h in k_hits]], s.rrf_k)
    ordered = sorted(fused, key=lambda cid: (fused[cid], cosine.get(cid, 0.0)), reverse=True)
    reranked = {}
    if s.reranker_model:
        ordered, reranked = rerank_ids(conn, question, ordered[: s.hybrid_candidates])
    picked = ordered[:k] if document_id else cap_per_paper(ordered, doc_of, k, s.max_chunks_per_paper)

    missing = [cid for cid in picked if cid not in cosine]
    if missing:  # keyword-only hits: compute their cosine from the stored vectors
        for cid, vec in store.vectors(missing).items():
            cosine[cid] = sum(a * b for a, b in zip(vector, vec))

    chunks = db.get_chunks_by_ids(conn, picked)
    out = [{**c, "score": round(cosine.get(c["id"], 0.0), 4), "rrf": round(fused[c["id"]], 5)} for c in chunks]
    for c in out:
        if c["id"] in reranked:
            c["rerank"] = round(reranked[c["id"]], 4)
    return out


def rerank_ids(conn: sqlite3.Connection, question: str, ids: list[str]) -> tuple[list[str], dict[str, float]]:
    """Reorder chunk ids by cross-encoder score on (question, section heading + text)."""
    from papertrail.retrieval.rerank import rerank_scores

    chunks = db.get_chunks_by_ids(conn, ids)
    scores = rerank_scores(get_settings().reranker_model, question, [_passage_text(c) for c in chunks])
    by_id = {c["id"]: sc for c, sc in zip(chunks, scores)}
    return sorted(by_id, key=lambda cid: by_id[cid], reverse=True), by_id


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
