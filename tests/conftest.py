import hashlib
import math
import re
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient


def make_pdf(path: Path) -> Path:
    """Two-page PDF with a title, numbered bold headings, body text, and page numbers."""
    doc = pymupdf.open()
    p1 = doc.new_page()
    p1.insert_text((72, 72), "A Tiny Test Paper", fontsize=18, fontname="hebo")
    p1.insert_text((72, 110), "1 Introduction", fontsize=12, fontname="hebo")
    p1.insert_text((72, 130), "Transformers replace recurrence with attention.", fontsize=10, fontname="helv")
    p1.insert_text((300, 800), "1", fontsize=10, fontname="helv")
    p2 = doc.new_page()
    p2.insert_text((72, 72), "2 Method", fontsize=12, fontname="hebo")
    p2.insert_text((72, 92), "2.1 Scaled Attention", fontsize=10, fontname="hebo")
    p2.insert_text((72, 112), "We scale dot products by the square root of the key size.", fontsize=10, fontname="helv")
    p2.insert_text((72, 140), "References", fontsize=12, fontname="hebo")
    p2.insert_text((72, 160), "[1] Someone. Some paper. 2017.", fontsize=10, fontname="helv")
    doc.save(path)
    return path


def make_blank_pdf(path: Path) -> Path:
    """A PDF with pages but no text, like a scanned document."""
    doc = pymupdf.open()
    doc.new_page()
    doc.save(path)
    return path


@pytest.fixture
def tiny_pdf(tmp_path) -> Path:
    return make_pdf(tmp_path / "tiny.pdf")


class FakeEmbedder:
    """Bag-of-words hashing embedder: texts sharing words get similar vectors."""

    dim = 64

    def _vec(self, text: str) -> list[float]:
        v = [0.0] * self.dim
        for w in re.findall(r"[a-z]{3,}", text.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % self.dim] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def embed_passages(self, texts):
        return [self._vec(t) for t in texts]

    def embed_query(self, text):
        return self._vec(text)


@pytest.fixture
def api(tmp_path, monkeypatch):
    """API client with an isolated database and data folder, and no model downloads."""
    monkeypatch.setenv("PAPERTRAIL_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("PAPERTRAIL_DB_PATH", str(tmp_path / "data" / "test.db"))
    monkeypatch.setenv("PAPERTRAIL_QDRANT_LOCATION", ":memory:")
    monkeypatch.setenv("PAPERTRAIL_BACKGROUND_DETAILS", "false")  # tests that want it turn it on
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
