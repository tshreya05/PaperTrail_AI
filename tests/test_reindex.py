import pytest

from papertrail.config import MIN_RELEVANCE_BY_MODEL, Settings
from tests.conftest import FakeEmbedder


class SmallerFakeEmbedder(FakeEmbedder):
    """Stands in for a different embedding model: other vector size."""

    dim = 32


# --- Threshold tied to the embedding model -----------------------------------------------


def test_default_model_is_bge_m3_with_its_calibrated_threshold():
    s = Settings(_env_file=None)
    assert s.embedding_model == "BAAI/bge-m3" and s.min_relevance == 0.42


def test_each_known_model_gets_its_own_threshold():
    for model, threshold in MIN_RELEVANCE_BY_MODEL.items():
        assert Settings(_env_file=None, embedding_model=model).min_relevance == threshold
    assert MIN_RELEVANCE_BY_MODEL["BAAI/bge-small-en-v1.5"] == 0.61


def test_an_explicit_threshold_wins():
    assert Settings(_env_file=None, embedding_model="BAAI/bge-m3", min_relevance=0.5).min_relevance == 0.5


def test_an_unknown_model_needs_an_explicit_threshold():
    with pytest.raises(ValueError, match="No calibrated refusal threshold"):
        Settings(_env_file=None, embedding_model="someone/other-model")
    assert Settings(_env_file=None, embedding_model="someone/other-model", min_relevance=0.3).min_relevance == 0.3


# --- Re-indexing when the model changes --------------------------------------------------


def upload(api, tiny_pdf):
    ws = api.post("/workspaces", json={"name": "w"}).json()["id"]
    r = api.post(f"/workspaces/{ws}/documents", files={"file": ("tiny.pdf", tiny_pdf.read_bytes(), "application/pdf")})
    assert r.status_code == 201, r.text
    return ws, r.json()


def test_a_new_index_records_the_current_model(api):
    from papertrail import db
    from papertrail.retrieval import reindex

    with db.session() as conn:
        assert db.get_meta(conn, reindex.INDEX_MODEL_KEY) == "BAAI/bge-m3"
    assert api.get("/health").json()["index"]["state"] == "ready"


def test_an_index_from_before_the_record_counts_as_bge_small(api, tiny_pdf):
    from papertrail import db
    from papertrail.retrieval import reindex

    upload(api, tiny_pdf)
    with db.session() as conn:
        conn.execute("DELETE FROM meta")
        assert reindex.index_model(conn) == reindex.LEGACY_MODEL


def test_a_model_change_re_embeds_every_chunk(api, tiny_pdf, monkeypatch):
    from papertrail import db
    from papertrail.retrieval import reindex, search, store

    ws, doc = upload(api, tiny_pdf)
    with db.session() as conn:
        db.set_meta(conn, reindex.INDEX_MODEL_KEY, reindex.LEGACY_MODEL)  # as if bge-small built it
        n_chunks = len(db.get_chunks(conn, doc["id"]))
    monkeypatch.setattr(search, "get_embedder", lambda: SmallerFakeEmbedder())

    assert reindex.start_if_needed(background=False) is True
    st = reindex.status()
    assert st["state"] == "ready" and st["done"] == st["total"] == 1
    with db.session() as conn:
        assert db.get_meta(conn, reindex.INDEX_MODEL_KEY) == "BAAI/bge-m3"
        ids = [c["id"] for c in db.get_chunks(conn, doc["id"])]
    s = store.get_store(SmallerFakeEmbedder.dim)
    assert s.count(ws) == n_chunks
    assert all(len(v) == SmallerFakeEmbedder.dim for v in s.vectors(ids).values())
    hits = api.post(f"/workspaces/{ws}/search", json={"question": "scale dot products key size", "k": 3}).json()
    assert hits and hits[0]["document_id"] == doc["id"]

    assert reindex.start_if_needed(background=False) is False  # nothing to do the second time


def test_index_endpoints_wait_while_re_indexing(api):
    from papertrail.retrieval import reindex

    ws = api.post("/workspaces", json={"name": "w"}).json()["id"]
    reindex._set(state="reindexing", done=1, total=3)
    try:
        r = api.post(f"/workspaces/{ws}/ask", json={"question": "Anything?"})
        assert r.status_code == 503 and "1/3 done" in r.json()["detail"]
        assert api.post(f"/workspaces/{ws}/search", json={"question": "x"}).status_code == 503
        assert api.delete(f"/workspaces/{ws}").status_code == 503
        h = api.get("/health").json()["index"]
        assert h["state"] == "reindexing" and (h["done"], h["total"]) == (1, 3)
        assert api.get("/workspaces").status_code == 200  # reading the library still works
    finally:
        reindex._set(state="ready", done=0, total=0)


def test_a_failed_re_index_is_reported_and_blocks_the_index(api):
    from papertrail.retrieval import reindex

    ws = api.post("/workspaces", json={"name": "w"}).json()["id"]
    reindex._set(state="error", error="disk full")
    try:
        r = api.post(f"/workspaces/{ws}/search", json={"question": "x"})
        assert r.status_code == 503 and "disk full" in r.json()["detail"]
        assert api.get("/health").json()["index"]["error"] == "disk full"
    finally:
        reindex._set(state="ready", error=None)


def test_the_first_paper_in_an_empty_index_records_the_model(tmp_path, monkeypatch, tiny_pdf):
    """Papers added without the API (e.g. the ingest command) still record the model."""
    from papertrail import db
    from papertrail.config import get_settings
    from papertrail.ingest import chunk, service
    from papertrail.retrieval import search, store

    monkeypatch.setenv("PAPERTRAIL_DATA_DIR", str(tmp_path / "d"))
    monkeypatch.setenv("PAPERTRAIL_DB_PATH", str(tmp_path / "d" / "t.db"))
    monkeypatch.setenv("PAPERTRAIL_QDRANT_LOCATION", ":memory:")
    get_settings.cache_clear()
    store.close_store()
    monkeypatch.setattr(service, "get_counter", lambda: chunk.approx_counter)
    monkeypatch.setattr(search, "get_embedder", lambda: FakeEmbedder())
    try:
        db.init_db()
        with db.session() as conn:
            ws = db.create_workspace(conn, "w")["id"]
            service.ingest_pdf(conn, ws, "tiny.pdf", tiny_pdf.read_bytes())
            assert db.get_meta(conn, "embedding_model") == "BAAI/bge-m3"
    finally:
        get_settings.cache_clear()
        store.close_store()


@pytest.fixture
def disk_api(tmp_path, monkeypatch):
    """Like `api`, but with Qdrant on disk as in the real app (deleting a collection there
    behaves differently from in memory)."""
    monkeypatch.setenv("PAPERTRAIL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PAPERTRAIL_DB_PATH", str(tmp_path / "data" / "t.db"))
    monkeypatch.setenv("PAPERTRAIL_QDRANT_LOCATION", str(tmp_path / "data" / "qdrant"))
    from fastapi.testclient import TestClient

    from papertrail.config import get_settings
    from papertrail.ingest import chunk, service
    from papertrail.retrieval import search, store

    get_settings.cache_clear()
    store.close_store()
    monkeypatch.setattr(service, "get_counter", lambda: chunk.approx_counter)
    monkeypatch.setattr(search, "get_embedder", lambda: FakeEmbedder())
    from papertrail.api.main import app

    with TestClient(app) as c:
        yield c
    get_settings.cache_clear()
    store.close_store()


def test_re_indexing_to_another_vector_size_works_on_disk(disk_api, tiny_pdf, monkeypatch):
    from papertrail import db
    from papertrail.retrieval import reindex, search, store

    ws, doc = upload(disk_api, tiny_pdf)
    old = store.active_collection()
    with db.session() as conn:
        db.set_meta(conn, reindex.INDEX_MODEL_KEY, reindex.LEGACY_MODEL)
    monkeypatch.setattr(search, "get_embedder", lambda: SmallerFakeEmbedder())

    assert reindex.start_if_needed(background=False) is True
    assert reindex.status()["state"] == "ready", reindex.status()
    new = store.active_collection()
    assert new != old
    assert not store._client(str(store.get_settings().qdrant_location)).collection_exists(old)
    hits = disk_api.post(f"/workspaces/{ws}/search", json={"question": "scale dot products key size", "k": 3}).json()
    assert hits and hits[0]["document_id"] == doc["id"]

    # A paper added afterwards goes into the new collection with the new size.
    other = tiny_pdf.with_name("other.pdf")
    from tests.conftest import make_pdf

    make_pdf(other)
    r = disk_api.post(f"/workspaces/{ws}/documents", files={"file": ("other.pdf", other.read_bytes() + b"%x", "application/pdf")})
    assert r.status_code == 201, r.text
    assert store.get_store(SmallerFakeEmbedder.dim).collection == new


def test_a_failed_re_index_keeps_the_old_index(disk_api, tiny_pdf, monkeypatch):
    from papertrail import db
    from papertrail.retrieval import reindex, search, store

    ws, doc = upload(disk_api, tiny_pdf)
    old = store.active_collection()
    with db.session() as conn:
        db.set_meta(conn, reindex.INDEX_MODEL_KEY, reindex.LEGACY_MODEL)

    class Broken(SmallerFakeEmbedder):
        def embed_passages(self, texts):
            raise RuntimeError("model crashed")

    monkeypatch.setattr(search, "get_embedder", lambda: Broken())
    reindex.start_if_needed(background=False)
    try:
        st = reindex.status()
        assert st["state"] == "error" and "model crashed" in st["error"]
        assert store.active_collection() == old
        with db.session() as conn:
            assert db.get_meta(conn, reindex.INDEX_MODEL_KEY) == reindex.LEGACY_MODEL  # retried next start
        assert store.get_store(FakeEmbedder.dim).count(ws) > 0
    finally:
        reindex._set(state="ready", error=None)


def test_leftover_collection_folders_are_removed_on_open(tmp_path):
    """Only folders Qdrant no longer lists go; listed ones and unreadable lists are left alone."""
    import json

    from papertrail.retrieval.store import _remove_unlisted_collections

    q = tmp_path / "qdrant"
    for name in ("chunks", "chunks-new"):
        (q / "collection" / name).mkdir(parents=True)
    (q / "meta.json").write_text(json.dumps({"collections": {"chunks-new": {}}, "aliases": {}}))
    _remove_unlisted_collections(q)
    assert sorted(p.name for p in (q / "collection").iterdir()) == ["chunks-new"]

    (q / "meta.json").write_text("not json")
    (q / "collection" / "chunks").mkdir()
    _remove_unlisted_collections(q)
    assert (q / "collection" / "chunks").exists()
