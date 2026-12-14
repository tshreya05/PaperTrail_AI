"""Refused answers include the closest retrieved passages; answered ones are unchanged."""

import pytest

from papertrail.answer import generate
from papertrail.config import get_settings
from tests.test_answer import fake_llm  # noqa: F401  (fixture)
from tests.test_documents import workspace


def chunk(i, score, section="Results"):
    return {"id": f"d{i}:000{i}", "document_id": f"d{i}", "document_title": f"Paper {i}", "page": i + 1,
            "section": section, "score": score, "text": f"Passage {i} about attention heads."}


# Retrieval order is not score order (as with hybrid retrieval); one chunk has no section.
CHUNKS = [chunk(1, 0.71), chunk(2, 0.93, section=None), chunk(3, 0.55), chunk(4, 0.88), chunk(5, 0.62)]
# What /ask answered with before this change: closest_passages must not join this set.
ANSWER_KEYS = {
    "question", "refused", "refusal_reason", "sentences", "citations", "retrieved", "top_score", "latency_ms",
    "run_id", "claims", "verification", "answer", "answer_flagged", "answer_verified", "final_answer", "policy",
}


@pytest.fixture
def retrieved(monkeypatch):
    state = {"chunks": CHUNKS, "calls": 0}

    def fake_retrieve(conn, question, ws, k, *a, **kw):
        state["calls"] += 1
        return [dict(c) for c in state["chunks"]]

    monkeypatch.setattr(generate, "retrieve", fake_retrieve)
    return state


def ask(api, ws, **body):
    return api.post(f"/workspaces/{ws}/ask", json={"question": "How many heads?", **body}).json()


def assert_top3(passages):
    assert [p["chunk_id"] for p in passages] == ["d2:0002", "d4:0004", "d1:0001"]  # by score, best first
    assert [p["score"] for p in passages] == [0.93, 0.88, 0.71]
    assert passages[0] == {"chunk_id": "d2:0002", "document_id": "d2", "document_title": "Paper 2", "page": 3,
                           "section": "", "text": "Passage 2 about attention heads.", "score": 0.93}
    assert passages[1]["section"] == "Results"


def test_retrieval_refusal_includes_top_3_without_a_model_call(api, retrieved, fake_llm, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "min_relevance", 0.95)  # best score 0.93: refuse before the model
    a = ask(api, workspace(api))
    assert a["refused"] is True and a["refusal_reason"] == generate.REFUSAL_NO_MATCH
    assert_top3(a["closest_passages"])
    assert fake_llm["all_calls"] == [] and retrieved["calls"] == 1  # no extra search, no model call


def test_model_refusal_includes_top_3(api, retrieved, fake_llm, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "min_relevance", 0.5)
    fake_llm["reply"] = {"answerable": False, "sentences": []}
    a = ask(api, workspace(api))
    assert a["refused"] is True and a["refusal_reason"] == generate.REFUSAL_MODEL
    assert_top3(a["closest_passages"])
    assert len(fake_llm["calls"]) == 1 and retrieved["calls"] == 1  # only the answering call


def test_fewer_than_3_retrieved(api, retrieved, fake_llm, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "min_relevance", 0.99)
    retrieved["chunks"] = [chunk(3, 0.4), chunk(1, 0.5)]
    assert [p["chunk_id"] for p in ask(api, workspace(api))["closest_passages"]] == ["d1:0001", "d3:0003"]


def test_nothing_retrieved_gives_an_empty_list(api, retrieved, fake_llm):  # noqa: F811
    retrieved["chunks"] = []
    a = ask(api, workspace(api))
    assert a["refused"] is True and a["closest_passages"] == []


def test_answered_response_is_unchanged(api, retrieved, fake_llm, monkeypatch):  # noqa: F811
    monkeypatch.setattr(get_settings(), "min_relevance", 0.5)
    fake_llm["reply"] = {"answerable": True, "sentences": [
        {"quote": "Passage 2 about attention heads", "text": "Attention heads are discussed.", "sources": ["S2"]}]}
    a = ask(api, workspace(api))
    assert a["refused"] is False
    assert set(a) == ANSWER_KEYS and "closest_passages" not in a
    for policy in ("flag", "remove"):
        assert "closest_passages" not in ask(api, workspace(api), policy=policy)


def test_closest_passages_function_does_not_mutate_or_search():
    chunks = [dict(c) for c in CHUNKS]
    out = generate.closest_passages(chunks)
    assert len(out) == 3 and chunks == CHUNKS  # input order kept
    assert generate.closest_passages([]) == []
