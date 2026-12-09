import pymupdf
import pytest

from papertrail.config import get_settings
from tests.test_documents import upload, workspace


def one_page_pdf(path, title, lines):
    d = pymupdf.open()
    page = d.new_page()
    page.insert_text((72, 72), title, fontsize=16)
    for i, line in enumerate(lines):
        page.insert_text((72, 100 + 20 * i), line, fontsize=10)
    d.save(path)
    return path


@pytest.fixture
def three_papers(api, tiny_pdf, tmp_path):
    ws = workspace(api)
    docs = [upload(api, ws, tiny_pdf).json()]
    docs.append(upload(api, ws, one_page_pdf(tmp_path / "conv.pdf", "On Convolutions",
        ["Convolutions can replace attention.", "Dynamic convolutions match attention on translation."])).json())
    docs.append(upload(api, ws, one_page_pdf(tmp_path / "bread.pdf", "Sourdough Baking",
        ["Knead the dough for ten minutes.", "Bake the loaf at a high oven temperature."])).json())
    return ws, docs


def per_paper(api, ws, question, **kw):
    r = api.post(f"/workspaces/{ws}/search-per-paper", json={"question": question, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_every_paper_gets_its_own_results(api, three_papers):
    ws, docs = three_papers
    get_settings().min_relevance = 0.3
    papers = per_paper(api, ws, "Can convolutions replace attention for translation?", k=2)
    assert [p["document_id"] for p in papers] == [d["id"] for d in docs]  # workspace order
    for p in papers:
        assert p["chunks"] and all(c["document_id"] == p["document_id"] for c in p["chunks"])
        assert len(p["chunks"]) <= 2
    by_title = {p["title"]: p for p in papers}
    assert by_title["On Convolutions"]["above_threshold"] is True
    assert by_title["Sourdough Baking"]["above_threshold"] is False  # unrelated paper is flagged


def test_document_filter(api, three_papers):
    ws, docs = three_papers
    papers = per_paper(api, ws, "attention", document_ids=[docs[1]["id"]])
    assert [p["document_id"] for p in papers] == [docs[1]["id"]]


def test_question_is_embedded_once(api, three_papers, monkeypatch):
    from papertrail.retrieval import search

    ws, _ = three_papers
    embedder = search.get_embedder()
    calls = []
    original = embedder.embed_query
    monkeypatch.setattr(embedder.__class__, "embed_query", lambda self, t: calls.append(t) or original(t))
    monkeypatch.setattr(search, "get_embedder", lambda: embedder)
    per_paper(api, ws, "attention")
    assert len(calls) == 1


def test_empty_workspace(api):
    assert per_paper(api, workspace(api), "anything") == []
