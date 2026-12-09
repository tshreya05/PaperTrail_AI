import pymupdf
import pytest

from papertrail.ingest.highlight import locate_on_page
from tests.test_documents import upload, workspace

WRAPPED = ("The encoder maps an input sequence of symbol representations to a sequence of continuous "
           "representations. Given these, the decoder then generates an output sequence of symbols one "
           "element at a time. At each step the model is auto-regressive, consuming the previously "
           "generated symbols as additional input when generating the next.")


@pytest.fixture
def wrapped_pdf(tmp_path):
    doc = pymupdf.open()
    page = doc.new_page(width=612, height=792)
    page.insert_text((72, 60), "Some Title", fontsize=16)
    page.insert_textbox(pymupdf.Rect(72, 100, 300, 400), WRAPPED, fontsize=10)  # narrow box: many lines
    page.insert_text((72, 700), "An unrelated footer sentence about convolutions.", fontsize=10)
    path = tmp_path / "wrapped.pdf"
    doc.save(path)
    return path


def test_quote_across_line_breaks_gets_one_box_per_line(wrapped_pdf):
    quote = "the decoder then generates an output sequence of symbols one element at a time"
    [found] = locate_on_page(wrapped_pdf, 1, [("quote", quote)])
    assert found["match"] >= 0.95
    assert len(found["rects"]) >= 2  # the phrase wraps in the narrow box
    for x0, y0, x1, y1 in found["rects"]:
        assert 0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1
        assert x0 >= 72 / 612 - 0.01 and x1 <= 300 / 612 + 0.01  # inside the text box
        assert y0 >= 100 / 792 - 0.01 and y1 <= 400 / 792 + 0.01


def test_passage_is_located_and_footer_is_not_included(wrapped_pdf):
    [found] = locate_on_page(wrapped_pdf, 1, [("passage", WRAPPED)])
    assert found["match"] == 1.0
    assert all(r[3] < 0.6 for r in found["rects"])  # footer at y=700 is not part of it


def test_text_not_on_page_gets_no_boxes(wrapped_pdf):
    [found] = locate_on_page(wrapped_pdf, 1, [("quote", "multi-head attention allows the model to attend to different subspaces")])
    assert found["rects"] == [] and found["match"] < 0.8


def test_quote_needs_a_stricter_match_than_a_passage(wrapped_pdf):
    loose = "The encoder maps an input sequence of words to a list of continuous vectors quickly"
    passage, quote = locate_on_page(wrapped_pdf, 1, [("passage", loose), ("quote", loose)])
    assert passage["rects"] and not quote["rects"]  # ~70% of words match: enough to shade, not to highlight


def test_highlights_route(api, tiny_pdf):
    ws = workspace(api)
    doc = upload(api, ws, tiny_pdf).json()
    body = {"texts": [{"kind": "quote", "text": "We scale dot products by the square root of the key size."},
                      {"kind": "passage", "text": "Nothing like this appears on the page at all, anywhere."}]}
    r = api.post(f"/documents/{doc['id']}/pages/2/highlights", json=body)
    assert r.status_code == 200, r.text
    quote, missing = r.json()["spans"]
    assert quote["kind"] == "quote" and len(quote["rects"]) == 1
    assert missing["rects"] == []
    assert api.post(f"/documents/{doc['id']}/pages/9/highlights", json=body).status_code == 404
    assert api.post("/documents/nope/pages/1/highlights", json=body).status_code == 404
    assert api.post(f"/documents/{doc['id']}/pages/2/highlights", json={"texts": []}).status_code == 422
    bad = {"texts": [{"kind": "shout", "text": "x"}]}
    assert api.post(f"/documents/{doc['id']}/pages/2/highlights", json=bad).status_code == 422
