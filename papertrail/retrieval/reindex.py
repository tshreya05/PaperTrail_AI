"""Keep the vector index in step with the embedding model.

Vectors from different embedding models cannot be mixed (bge-small gives 384 numbers per
passage, bge-m3 1,024), so the database records which model built the index. When the
configured model differs, every stored chunk is embedded again from its saved text, in a
background thread so the API stays up; searching, asking and changing papers wait until it
finishes (HTTP 503 with progress). The new vectors go into a new collection, which becomes
the active one only once every paper is done. PDFs are not parsed again: chunk boundaries
stay as they were.

An index built before this record existed holds bge-small vectors: the only model used then.
"""

import logging
import threading
from pathlib import Path

from papertrail import db
from papertrail.config import get_settings

log = logging.getLogger("papertrail.reindex")

INDEX_MODEL_KEY = "embedding_model"
LEGACY_MODEL = "BAAI/bge-small-en-v1.5"

_lock = threading.Lock()
_status: dict = {"state": "ready", "done": 0, "total": 0, "from_model": None, "to_model": None, "error": None}


def status() -> dict:
    with _lock:
        return dict(_status)


def _set(**kw) -> None:
    with _lock:
        _status.update(kw)


def index_model(conn) -> str | None:
    """The model that built the stored vectors, or None when nothing is indexed yet."""
    stored = db.get_meta(conn, INDEX_MODEL_KEY)
    if stored:
        return stored
    has_chunks = conn.execute("SELECT 1 FROM chunks LIMIT 1").fetchone() is not None
    return LEGACY_MODEL if has_chunks else None


def reindex(db_path: Path | None = None) -> None:
    """Embed every stored chunk with the configured model into a new collection, then switch
    to it and drop the old one. If it stops part way, the old index and the record of its
    model are unchanged, and the next start tries again."""
    import uuid

    from papertrail.retrieval import search, store

    s = get_settings()
    target = s.embedding_model
    embedder = search.get_embedder()
    old_collection = store.active_collection()
    new_collection = f"{s.qdrant_collection}-{uuid.uuid4().hex[:8]}"
    new_store = store.open_store(new_collection, embedder.dim)
    try:
        with db.session(db_path) as conn:
            docs = [(ws["id"], d["id"]) for ws in db.list_workspaces(conn) for d in db.list_documents(conn, ws["id"])]
            _set(state="reindexing", done=0, total=len(docs), from_model=index_model(conn), to_model=target, error=None)
            log.warning("Re-indexing %d papers for embedding model %s", len(docs), target)
            for i, (ws_id, doc_id) in enumerate(docs, 1):
                chunks = db.get_chunks(conn, doc_id)
                if chunks:
                    vectors = embedder.embed_passages([search._passage_text(c) for c in chunks])
                    new_store.upsert(ws_id, chunks, vectors)
                _set(done=i)
            db.set_meta(conn, INDEX_MODEL_KEY, target)
            db.set_meta(conn, store.ACTIVE_COLLECTION_KEY, new_collection)
    except BaseException:
        store.drop_collection(new_collection)
        raise
    store.drop_collection(old_collection)
    _set(state="ready")
    log.warning("Re-indexing finished (%d papers)", len(docs))


def _run(db_path: Path | None) -> None:
    try:
        reindex(db_path)
    except Exception as e:  # keep the API up and report it; the next start tries again
        log.exception("Re-indexing failed")
        _set(state="error", error=str(e))


def start_if_needed(db_path: Path | None = None, background: bool = True) -> bool:
    """Called at startup. Records the model for a new index; starts re-indexing when the
    stored vectors come from another model. Returns True if re-indexing was started."""
    target = get_settings().embedding_model
    with db.session(db_path) as conn:
        current = index_model(conn)
        if current is None or current == target:
            if db.get_meta(conn, INDEX_MODEL_KEY) != target:
                db.set_meta(conn, INDEX_MODEL_KEY, target)
            _set(state="ready", done=0, total=0, from_model=None, to_model=None, error=None)
            return False
    _set(state="reindexing", done=0, total=0, from_model=current, to_model=target, error=None)
    if background:
        threading.Thread(target=_run, args=(db_path,), name="reindex", daemon=True).start()
    else:
        _run(db_path)
    return True


def busy_message() -> str | None:
    """Why the index cannot be used right now, or None when it can."""
    st = status()
    if st["state"] == "reindexing":
        progress = f"{st['done']}/{st['total']} done" if st["total"] else "starting"
        return (f"Re-indexing papers for the new search model ({progress}). "
                "This happens once after the model changes; try again in a few minutes.")
    if st["state"] == "error":
        return f"Re-indexing for the new search model failed: {st['error']}. Restart the API to try again."
    return None
