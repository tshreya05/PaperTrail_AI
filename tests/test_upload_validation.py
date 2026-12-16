"""Upload validation: 413 for oversized files, 415 for non-PDF bytes; nothing stored for either."""

import io

import pymupdf
import pytest

from papertrail import db
from papertrail.api import main
from papertrail.config import get_settings
from papertrail.ingest import service
from tests.test_documents import workspace


def generated_pdf() -> bytes:
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((72, 72), "Upload Validation Paper", fontsize=16)
    page.insert_text((72, 100), "Attention layers replace recurrence in the encoder.", fontsize=10)
    return doc.tobytes()


def post(api, ws, data: bytes, name="paper.pdf", content_type="application/pdf"):
    return api.post(f"/workspaces/{ws}/documents", files={"file": (name, data, content_type)})


@pytest.fixture
def no_index(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("a rejected upload must not reach ingestion")

    monkeypatch.setattr(main, "ingest_pdf", boom)
    monkeypatch.setattr(service, "embed_chunks", boom)
    monkeypatch.setattr(service, "add_vectors", boom)


def nothing_stored(api, ws):
    assert api.get(f"/workspaces/{ws}/documents").json() == []
    with db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 0
    files = get_settings().data_dir / "files"
    assert not files.exists() or list(files.iterdir()) == []


def test_oversize_pdf_is_413_and_nothing_stored(api, monkeypatch, no_index):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    ws = workspace(api)
    big = b"%PDF-1.7\n" + b"0" * (1024 * 1024)  # just over 1 MB
    r = post(api, ws, big)
    assert r.status_code == 413
    assert r.json()["detail"] == "This file is larger than the 1 MB upload limit."
    nothing_stored(api, ws)


def test_file_exactly_at_the_limit_is_not_413(api, monkeypatch):
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    ws = workspace(api)
    exact = b"%PDF-1.7\n" + b"0" * (1024 * 1024 - 9)
    r = post(api, ws, exact)
    assert r.status_code != 413  # not a real PDF, so ingestion rejects it with 422 instead


def test_oversize_upload_is_read_in_chunks_and_stops_early(monkeypatch):
    """The reader stops one chunk past the limit instead of reading the whole file."""
    monkeypatch.setattr(get_settings(), "max_upload_mb", 1)
    reads = []

    class Tracked(io.BytesIO):
        def read(self, n=-1):
            reads.append(n)
            return super().read(n)

    upload = type("U", (), {"file": Tracked(b"%PDF-" + b"0" * (20 * 1024 * 1024))})()
    with pytest.raises(main.HTTPException) as e:
        main._read_upload(upload)
    assert e.value.status_code == 413
    assert all(n == main.UPLOAD_CHUNK for n in reads)  # never one unbounded read()
    assert len(reads) <= 3  # 1 MB limit: two 1 MiB chunks are enough to know, not all 20


@pytest.mark.parametrize("data", [
    b"PK\x03\x04 a zip file pretending to be a PDF",
    b"<html><body>not a pdf</body></html>",
    b"%PDX-1.7 almost",
    b"  %PDF-1.7 leading spaces",
])
def test_non_pdf_bytes_named_pdf_are_415(api, data, no_index):
    ws = workspace(api)
    r = post(api, ws, data, name="paper.pdf", content_type="application/pdf")
    assert r.status_code == 415
    assert r.json()["detail"] == "Only PDF files are supported."
    nothing_stored(api, ws)


def test_type_is_judged_by_content_not_name_or_content_type(api):
    ws = workspace(api)
    r = post(api, ws, generated_pdf(), name="paper.bin", content_type="application/octet-stream")
    assert r.status_code == 201
    assert post(api, ws, b"hello", name="x.pdf", content_type="application/pdf").status_code == 415


def test_valid_generated_pdf_still_uploads(api):
    ws = workspace(api)
    r = post(api, ws, generated_pdf())
    assert r.status_code == 201, r.text
    doc = r.json()
    assert doc["duplicate"] is False and doc["n_pages"] == 1 and doc["n_chunks"] >= 1
    assert [d["id"] for d in api.get(f"/workspaces/{ws}/documents").json()] == [doc["id"]]


def test_empty_file_keeps_its_message(api):
    ws = workspace(api)
    r = post(api, ws, b"")
    assert r.status_code == 422 and r.json()["detail"] == "The file is empty."


def test_default_limit_is_50_mb():
    from papertrail.config import Settings

    assert Settings.model_fields["max_upload_mb"].default == 50
