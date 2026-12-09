"""UI smoke tests with Streamlit's AppTest and a fake API (no server, no model)."""

from pathlib import Path

import httpx
import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).resolve().parent.parent / "ui" / "app.py")

WS = {"id": "ws1", "name": "Demo", "created_at": "2026-11-26"}
DOCS = [{"id": "d1", "title": "Attention Is All You Need", "n_pages": 15, "n_chunks": 37}]
ANSWER = {
    "question": "How many heads?", "refused": False, "latency_ms": 120000, "top_score": 0.8,
    "answer": "The base model uses 8 heads. [1] It was invented in 1999. [1]",
    "final_answer": "The base model uses 8 heads. [1] It was invented in 1999. [1] [unsupported]",
    "verification": {"supported": 1, "unsupported": 1, "contradicted": 0, "total": 2, "all_supported": False},
    "citations": [{"n": 1, "document_title": "Attention Is All You Need", "page": 5,
                   "section": "3 Model Architecture > 3.2.2 Multi-Head Attention", "text": "we employ h = 8 parallel attention layers"}],
    "claims": [
        {"id": "c1", "text": "The base model uses 8 heads.", "citations": [1], "label": "supported", "reason": "h = 8"},
        {"id": "c2", "text": "It was invented in 1999.", "citations": [1], "label": "unsupported", "reason": "not stated"},
    ],
}
MAP = {
    "question": "Is X true?", "latency_ms": 11000,
    "counts": {"supporting": 1, "contradicting": 0, "not_addressing": 1},
    "papers": [
        {"title": "Paper A", "stance": "supporting", "quote": "X holds", "reason": "they report X",
         "passage": {"page": 2, "text": "X holds in our experiments."}},
        {"title": "Paper B", "stance": "not_addressing", "quote": "", "reason": "not discussed", "passage": None},
    ],
}


class FakeResponse:
    def __init__(self, data, status=200):
        self._data, self.status_code, self.content, self.text = data, status, b"x", str(data)

    def json(self):
        return self._data


@pytest.fixture
def fake_api(monkeypatch):
    calls = []

    def request(method, url, timeout=None, **kw):
        path = url.split("8000", 1)[1]
        calls.append((method, path, kw.get("json")))
        if path == "/workspaces" and method == "GET":
            return FakeResponse([WS])
        if path.endswith("/documents") and method == "GET":
            return FakeResponse(DOCS)
        if path.endswith("/ask"):
            return FakeResponse(ANSWER)
        if path.endswith("/evidence-map"):
            return FakeResponse(MAP)
        return FakeResponse({"detail": "not found"}, 404)

    monkeypatch.setattr(httpx, "request", request)
    monkeypatch.setattr(httpx, "get", lambda url, timeout=None: FakeResponse({"llm_model": "qwen2.5:7b", "embedding_model": "bge"}))
    return calls


def test_sidebar_lists_workspace_and_papers(fake_api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert not at.exception
    assert at.sidebar.selectbox[0].value == "Demo"
    assert any("Attention Is All You Need" in m.value for m in at.sidebar.markdown)


def test_ask_shows_flagged_answer_sources_and_claims(fake_api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_input(key="ask_q").set_value("How many heads?").run()
    at.button(key="ask_btn").click().run()
    assert not at.exception
    body = " ".join(m.value for m in at.markdown)
    assert "[unsupported]" in body and "✅ supported" in body and "⚠️ unsupported" in body
    assert any("page 5" in e.label for e in at.expander)
    ask_call = next(c for c in fake_api if c[1].endswith("/ask"))
    assert ask_call[2] == {"question": "How many heads?", "verify": True, "policy": "flag"}


def test_evidence_map_shows_stances(fake_api):
    at = AppTest.from_file(APP, default_timeout=30).run()
    at.text_input(key="map_q").set_value("Is X true?").run()
    at.button(key="map_btn").click().run()
    assert not at.exception
    body = " ".join(m.value for m in at.markdown)
    assert "🟢 supporting" in body and "⚪ not addressing" in body and "> X holds" in body


def test_api_down_shows_start_instructions(monkeypatch):
    def down(*a, **k):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "get", down)
    at = AppTest.from_file(APP, default_timeout=30).run()
    assert any("not running" in e.value for e in at.error)
