"""Uploading a paper must not hold the database's write lock while it computes embeddings:
with bge-m3 that takes about a minute on CPU, and other writes (a second upload, a question
being logged) would fail with "database is locked"."""

import sqlite3

from tests.conftest import FakeEmbedder


class WritesWhileEmbedding(FakeEmbedder):
    """Stands in for a slow embedder: while 'embedding', another connection writes to the database."""

    writes: list[str] = []

    def embed_passages(self, texts):
        from papertrail.config import get_settings

        other = sqlite3.connect(get_settings().db_path, timeout=0.2)
        try:
            other.execute("INSERT INTO meta (key, value) VALUES ('probe', 'x') ON CONFLICT(key) DO UPDATE SET value = 'x'")
            other.commit()
            self.writes.append("ok")
        except sqlite3.OperationalError as e:
            self.writes.append(str(e))
        finally:
            other.close()
        return super().embed_passages(texts)


def test_other_writes_succeed_while_a_paper_is_embedded(api, tiny_pdf, monkeypatch):
    from papertrail.retrieval import search

    WritesWhileEmbedding.writes = []
    monkeypatch.setattr(search, "get_embedder", lambda: WritesWhileEmbedding())
    ws = api.post("/workspaces", json={"name": "w"}).json()["id"]
    r = api.post(f"/workspaces/{ws}/documents", files={"file": ("tiny.pdf", tiny_pdf.read_bytes(), "application/pdf")})
    assert r.status_code == 201, r.text
    assert WritesWhileEmbedding.writes == ["ok"]
    hits = api.post(f"/workspaces/{ws}/search", json={"question": "scale dot products key size", "k": 3}).json()
    assert hits and hits[0]["document_id"] == r.json()["id"]


def test_a_failed_embedding_stores_nothing(api, tiny_pdf, monkeypatch):
    from papertrail.retrieval import search

    class Broken(FakeEmbedder):
        def embed_passages(self, texts):
            raise RuntimeError("model crashed")

    monkeypatch.setattr(search, "get_embedder", lambda: Broken())
    ws = api.post("/workspaces", json={"name": "w"}).json()["id"]
    try:
        api.post(f"/workspaces/{ws}/documents", files={"file": ("tiny.pdf", tiny_pdf.read_bytes(), "application/pdf")})
    except RuntimeError:
        pass
    assert api.get(f"/workspaces/{ws}/documents").json() == []


def test_simultaneous_uploads_embed_one_at_a_time(monkeypatch):
    """Each embedding run needs several GB with bge-m3; parallel uploads must queue, not overlap."""
    import threading
    import time

    from papertrail.retrieval import search

    state = {"now": 0, "peak": 0}
    guard = threading.Lock()

    class Counting(FakeEmbedder):
        def embed_passages(self, texts):
            with guard:
                state["now"] += 1
                state["peak"] = max(state["peak"], state["now"])
            time.sleep(0.05)
            with guard:
                state["now"] -= 1
            return super().embed_passages(texts)

    monkeypatch.setattr(search, "get_embedder", lambda: Counting())
    chunks = [{"section": "", "text": f"passage {i}"} for i in range(3)]
    threads = [threading.Thread(target=search.embed_chunks, args=(chunks,)) for _ in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert state["peak"] == 1
