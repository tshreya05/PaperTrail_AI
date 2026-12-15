"""POST /ask with force=true: answer past the relevance threshold, marked low_confidence."""

import json

import pytest

from papertrail import db
from papertrail.answer import generate
from papertrail.config import get_settings
from tests.test_answer import fake_llm  # noqa: F401  (fixture)
from tests.test_documents import workspace

LOW = [  # best score 0.55, below the threshold set in the fixture (0.61)
    {"id": "d1:0001", "document_id": "d1", "document_title": "Paper One", "page": 3, "section": "Results",
     "score": 0.55, "text": "We trained the base models for a total of 100,000 steps or 12 hours."},
    {"id": "d1:0002", "document_id": "d1", "document_title": "Paper One", "page": 4, "section": "Results",
     "score": 0.41, "text": "The big model took 3.5 days on 8 GPUs."},
]
HIGH = [{**LOW[0], "score": 0.8}, LOW[1]]
REPLY = {"answerable": True, "sentences": [
    {"quote": "We trained the base models for a total of 100,000 steps or 12 hours",
     "text": "The base models trained for 12 hours.", "sources": ["S1"]}]}
# /ask's response fields before this change: an unforced response must have exactly these.
OLD_KEYS = {
    "question", "refused", "refusal_reason", "sentences", "citations", "retrieved", "top_score", "latency_ms",
    "run_id", "claims", "verification", "answer", "answer_flagged", "answer_verified", "final_answer", "policy",
}
OLD_RUN_ANSWER_KEYS = {"refused", "refusal_reason", "text", "flagged", "verified", "sentences", "citations"}


@pytest.fixture
def mocked(monkeypatch, fake_llm):  # noqa: F811
    state = {"chunks": LOW}
    monkeypatch.setattr(generate, "retrieve", lambda conn, q, ws, k, *a, **kw: [dict(c) for c in state["chunks"]])
    monkeypatch.setattr(generate.time, "perf_counter", lambda: 7.0)  # equal latency_ms across calls
    monkeypatch.setattr(get_settings(), "min_relevance", 0.61)
    fake_llm["reply"] = REPLY
    return state


def ask(api, ws, **extra):
    return api.post(f"/workspaces/{ws}/ask", json={"question": "How long did training take?", **extra}).json()


def run_answer(run_id: str) -> dict:
    with db.session() as conn:
        return json.loads(conn.execute("SELECT answer_json FROM runs WHERE id = ?", (run_id,)).fetchone()[0])


def no_run_id(d):
    return {k: v for k, v in d.items() if k != "run_id"}


def test_below_threshold_without_force_refuses_without_the_model(api, mocked, fake_llm):  # noqa: F811
    a = ask(api, workspace(api))
    assert a["refused"] is True and a["refusal_reason"] == generate.REFUSAL_NO_MATCH
    assert fake_llm["all_calls"] == []
    # no low_confidence fields on the default path (refusals also carry closest_passages)
    assert set(a) == OLD_KEYS | {"closest_passages"}
    assert set(run_answer(a["run_id"])) == OLD_RUN_ANSWER_KEYS


def test_force_false_is_identical_to_omitting_force(api, mocked, fake_llm):  # noqa: F811
    ws = workspace(api)
    for chunks in (LOW, HIGH):
        mocked["chunks"] = chunks
        omitted, explicit = ask(api, ws), ask(api, ws, force=False)
        assert no_run_id(omitted) == no_run_id(explicit) and set(omitted) - {"closest_passages"} == OLD_KEYS
        assert run_answer(omitted["run_id"]) == run_answer(explicit["run_id"])


def test_force_calls_the_model_and_marks_low_confidence(api, mocked, fake_llm):  # noqa: F811
    a = ask(api, workspace(api), force=True)
    assert a["refused"] is False and a["final_answer"].startswith("The base models trained for 12 hours.")
    assert [c["output"] for c in fake_llm["all_calls"]] == ["AnswerOut", "VerifyOut"]  # verification runs as normal
    assert a["verification"]["total"] == 1 and a["claims"][0]["label"] == "supported"
    assert a["low_confidence"] is True
    assert a["low_confidence_reason"] == "best passage scored 0.550, below the threshold 0.61"
    assert set(a) == OLD_KEYS | {"low_confidence", "low_confidence_reason"}
    assert run_answer(a["run_id"])["forced"] is True and run_answer(a["run_id"])["low_confidence"] is True


def test_forced_but_the_model_declines_is_still_a_refusal(api, mocked, fake_llm):  # noqa: F811
    fake_llm["reply"] = {"answerable": False, "sentences": []}
    a = ask(api, workspace(api), force=True)
    assert a["refused"] is True and a["refusal_reason"] == generate.REFUSAL_MODEL
    assert len(fake_llm["calls"]) == 1  # the model was asked
    assert "low_confidence" not in a  # not an answer, so not a low-confidence one
    assert run_answer(a["run_id"])["forced"] is True  # the run still records the bypass


def test_force_above_threshold_makes_no_difference(api, mocked, fake_llm):  # noqa: F811
    mocked["chunks"] = HIGH
    ws = workspace(api)
    normal, forced = ask(api, ws), ask(api, ws, force=True)
    assert no_run_id(normal) == no_run_id(forced) and set(forced) == OLD_KEYS
    assert run_answer(normal["run_id"]) == run_answer(forced["run_id"])
    calls = fake_llm["calls"]
    assert len(calls) == 2 and calls[0]["user"] == calls[1]["user"]  # same prompt both times


def test_force_with_nothing_retrieved_still_refuses(api, mocked, fake_llm):  # noqa: F811
    mocked["chunks"] = []
    a = ask(api, workspace(api), force=True)
    assert a["refused"] is True and a["refusal_reason"] == generate.REFUSAL_NO_MATCH
    assert fake_llm["all_calls"] == []
