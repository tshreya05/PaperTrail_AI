"""Scanned (image-only) PDFs are rejected with a clear message and nothing is stored."""

import pymupdf
import pytest

from papertrail import db
from papertrail.ingest import service
from papertrail.ingest.parse import ParsedDoc, has_text_layer
from tests.test_documents import upload, workspace

MESSAGE = "This PDF has no text layer (it looks scanned). PaperTrail needs text-based PDFs; OCR is not supported."


def make_scanned_pdf(path, pages=2, text_on_page=None, text=""):
    """A PDF whose pages are pictures only, like a scan. `text` is optionally written on page `text_on_page` (0-based)."""
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, 300, 400), False)
    pix.set_rect(pix.irect, (235, 235, 225))
    doc = pymupdf.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_image(page.rect, pixmap=pix)
        if text and i == text_on_page:
            page.insert_text((72, 72), text, fontsize=10, fontname="helv")
    doc.save(path)
    return path


@pytest.fixture
def no_index(monkeypatch):
    """Fail the test if a rejected file reaches embedding or indexing."""
    def boom(*a, **k):
        raise AssertionError("a rejected PDF must not be indexed")
    monkeypatch.setattr(service, "embed_chunks", boom)
    monkeypatch.setattr(service, "add_vectors", boom)


def nothing_stored(api, ws, tmp_path):
    assert api.get(f"/workspaces/{ws}/documents").json() == []
    with db.session() as conn:
        assert conn.execute("SELECT COUNT(*) FROM documents").fetchone()[0] == 0
        assert conn.execute("SELECT COUNT(*) FROM chunks").fetchone()[0] == 0
    files = tmp_path / "data" / "files"
    assert not files.exists() or list(files.iterdir()) == []


def test_image_only_pdf_is_rejected_with_clear_message(api, tmp_path, no_index):
    ws = workspace(api)
    r = upload(api, ws, make_scanned_pdf(tmp_path / "scan.pdf"))
    assert r.status_code == 422
    assert r.json()["detail"] == MESSAGE
    nothing_stored(api, ws, tmp_path)


def test_scan_with_only_a_stray_stamp_is_rejected(api, tmp_path, no_index):
    ws = workspace(api)  # 24 characters of text on an otherwise image-only page
    r = upload(api, ws, make_scanned_pdf(tmp_path / "stamp.pdf", text_on_page=0, text="Scanned by CamScanner"))
    assert r.status_code == 422 and r.json()["detail"] == MESSAGE
    nothing_stored(api, ws, tmp_path)


def test_mostly_scanned_pdf_is_rejected(api, tmp_path, no_index):
    ws = workspace(api)  # one real text page out of five
    text = "This cover page has a normal paragraph of text that is long enough to count on its own."
    r = upload(api, ws, make_scanned_pdf(tmp_path / "mixed.pdf", pages=5, text_on_page=0, text=text))
    assert r.status_code == 422 and r.json()["detail"] == MESSAGE
    nothing_stored(api, ws, tmp_path)


def test_text_pdf_still_uploads(api, tiny_pdf):
    ws = workspace(api)
    r = upload(api, ws, tiny_pdf)
    assert r.status_code == 201 and r.json()["n_pages"] == 2


def test_short_text_only_pdf_still_uploads(api, tmp_path):
    """A very short PDF with a real text layer and no images is not a scan."""
    d = pymupdf.open()
    page = d.new_page()
    page.insert_text((72, 72), "Paper A", fontsize=16)  # the title line is not indexed
    page.insert_text((72, 100), "memory cost", fontsize=10)
    d.save(tmp_path / "short.pdf")
    ws = workspace(api)
    assert upload(api, ws, tmp_path / "short.pdf").status_code == 201


def test_has_text_layer_thresholds():
    def doc(chars, covers):
        return ParsedDoc(title="", n_pages=len(chars), sha256="x", chars_per_page=chars, image_cover_per_page=covers)

    assert not has_text_layer(doc([0, 0], [0.0, 0.0]))  # blank pages
    assert not has_text_layer(doc([0, 0], [1.0, 1.0]))  # pictures only
    assert not has_text_layer(doc([19, 19], [1.0, 1.0]))  # a stamp on each scanned page
    assert has_text_layer(doc([19], [0.0]))  # little text but no image: a real (short) text PDF
    assert has_text_layer(doc([250, 250], [1.0, 1.0]))  # text over full-page images, e.g. a PDF that was OCR'd
    assert not has_text_layer(doc([199], [0.5]))  # image covers half the page, under 200 characters
    assert has_text_layer(doc([199], [0.49]))
    assert has_text_layer(doc([900, 0], [0.0, 1.0]))  # one of two pages scanned: not most
    assert not has_text_layer(doc([900, 0, 0], [0.0, 1.0, 1.0]))  # most pages scanned
    assert not has_text_layer(doc([0], [1.0]))  # a one-page scan
    assert not has_text_layer(ParsedDoc(title="", n_pages=0, sha256="x"))
