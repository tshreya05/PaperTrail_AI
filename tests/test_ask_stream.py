"""POST /ask-stream: stage events in order, then a result identical to /ask's response."""

import json

import pytest

from papertrail import llm
from papertrail.answer import generate
from papertrail.config import get_settings
from tests.test_answer import fake_llm  # noqa: F401  (fixture)
from tests.test_documents import workspace

CHUNKS = [
    {"id": "d1:0001", "document_id": "d1", "document_title": "Paper One", "page": 3, "section": "Method",
     "score": 0.9, "text": "We scale dot products by the square root of the key size."},
    {"id": "d1:0002", "document_id": "d1", "document_title": "Paper One", "page": 5, "section": "Results",
     "score": 0.8, "text": "The big model reaches 28.4 BLEU on English to German."},
]
REPLY = {"answerable": True, "sentences": [
    {"quote": "We scale dot products by the square root of the key size", "text": "Dot products are scaled.", "sources": ["S1"]},
    {"quote": "The big model reaches 28.4 BLEU on English to German", "text": "The big model reaches 28.4 BLEU.", "sources": ["S2"]},
]}


@pytest.fixture
def mocked(monkeypatch, fake_llm):  # noqa: F811
    """Retrieval and the LLM are mocked; the clock is frozen so latency_ms is identical across calls."""
    state = {"chunks": CHUNKS}
    monkeypatch.setattr(generate, "retrieve", lambda conn, q, ws, k, *a, **kw: [dict(c) for c in state["chunks"]])
    monkeypatch.setattr(generate.time, "perf_counter", lambda: 100.0)
    fake_llm["reply"] = REPLY
    return state


def events(resp) -> list[tuple[str, dict]]:
    out = []
    for block in resp.text.strip().split("\n\n"):
        lines = dict(line.split(": ", 1) for line in block.splitlines())
        out.append((lines["event"], json.loads(lines["data"])))
    return out


def stream(api, ws, **body):
    return api.post(f"/workspaces/{ws}/ask-stream", json={"question": "Why scale?", **body})


def without_run_id(d: dict) -> dict:
    return {k: v for k, v in d.items() if k != "run_id"}


def test_stream_emits_stages_in_order_then_the_ask_result(api, mocked):
    ws = workspace(api)
    r = stream(api, ws, verify=True, policy="flag")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream")
    ev = events(r)
    assert [e for e, _ in ev] == ["stage"] * 4 + ["result"]
    assert [d["stage"] for e, d in ev if e == "stage"] == ["searching", "writing", "checking", "done"]

    result = ev[-1][1]
    plain = api.post(f"/workspaces/{ws}/ask", json={"question": "Why scale?", "verify": True, "policy": "flag"}).json()
    # Identical except run_id: each call logs its own run.
    assert result.keys() == plain.keys()
    assert without_run_id(result) == without_run_id(plain)
    assert result["run_id"] and plain["run_id"] and result["run_id"] != plain["run_id"]
    assert result["refused"] is False and len(result["citations"]) == 2


def test_policy_remove_result_matches_ask(api, mocked, fake_llm):  # noqa: F811
    fake_llm["verify"] = {"verdicts": [{"claim_id": "c1", "reason": "ok", "label": "supported"},
                                       {"claim_id": "c2", "reason": "no", "label": "unsupported"}]}
    ws = workspace(api)
    result = events(stream(api, ws, policy="remove"))[-1][1]
    plain = api.post(f"/workspaces/{ws}/ask", json={"question": "Why scale?", "policy": "remove"}).json()
    assert without_run_id(result) == without_run_id(plain)
    assert "28.4" not in result["final_answer"]


def test_no_checking_stage_without_verification(api, mocked):
    ws = workspace(api)
    ev = events(stream(api, ws, verify=False))
    assert [d["stage"] for e, d in ev if e == "stage"] == ["searching", "writing", "done"]
    assert ev[-1][1]["verification"] is None


def test_retrieval_refusal_stage(api, mocked, fake_llm):  # noqa: F811
    mocked["chunks"] = [{**CHUNKS[0], "score": get_settings().min_relevance - 0.1}]
    ws = workspace(api)
    ev = events(stream(api, ws))
    assert [d["stage"] for e, d in ev if e == "stage"] == ["searching", "refused"]
    assert ev[-1][0] == "result" and ev[-1][1]["refused"] is True
    assert fake_llm["calls"] == []  # the model was never called


def test_model_refusal_ends_with_done(api, mocked, fake_llm):  # noqa: F811
    fake_llm["reply"] = {"answerable": False, "sentences": []}
    ws = workspace(api)
    ev = events(stream(api, ws))
    assert [d["stage"] for e, d in ev if e == "stage"] == ["searching", "writing", "done"]
    assert ev[-1][1]["refused"] is True


def test_llm_failure_is_an_error_event(api, mocked, fake_llm):  # noqa: F811
    fake_llm["reply"] = llm.LLMError("Ollama is not running")
    ws = workspace(api)
    ev = events(stream(api, ws))
    assert ev[-1] == ("error", {"status": 503, "detail": "Ollama is not running"})
    assert "result" not in [e for e, _ in ev]


def test_bad_input_is_rejected_before_streaming(api, mocked):
    ws = workspace(api)
    assert api.post(f"/workspaces/{ws}/ask-stream", json={"question": "  "}).status_code == 422
    assert stream(api, ws, policy="hide").status_code == 422
    assert stream(api, "missing").status_code == 404


def test_pipeline_without_callback_is_unchanged(api, mocked):
    """Existing callers pass no progress callback and get the same answer."""
    from papertrail import db

    ws = workspace(api)
    seen = []
    with db.session() as conn:
        a = generate.ask(conn, ws, "Why scale?")
        b = generate.ask(conn, ws, "Why scale?", progress=seen.append)
    assert without_run_id(a.to_dict()) == without_run_id(b.to_dict())
    assert seen == ["searching", "writing", "checking", "done"]
