import json

import pytest

from papertrail import db, llm
from papertrail.answer.generate import REFUSAL_MODEL, REFUSAL_NO_MATCH, AnswerOut, AnswerSentence, build_answer
from papertrail.config import get_settings
from tests.test_documents import upload, workspace


@pytest.fixture
def fake_llm(monkeypatch):
    """Replace the LLM and record every call.

    `reply` answers the answering call; `verify` answers the verification call (default:
    every claim supported). Calls are recorded under `calls` (answering) and `all_calls`."""
    state = {"reply": None, "verify": None, "calls": [], "all_calls": []}

    def complete_json(system, user, output, *, schema=None, max_retries=1):
        state["all_calls"].append({"output": output.__name__, "user": user, "schema": schema})
        if output.__name__ == "VerifyOut":
            if state["verify"] is not None:
                return output.model_validate(state["verify"])
            ids = schema["properties"]["verdicts"]["items"]["properties"]["claim_id"]["enum"]
            return output.model_validate({"verdicts": [{"claim_id": i, "reason": "stated", "label": "supported"} for i in ids]})
        state["calls"].append({"system": system, "user": user, "schema": schema})
        if isinstance(state["reply"], Exception):
            raise state["reply"]
        return output.model_validate(state["reply"])

    monkeypatch.setattr(llm, "complete_json", complete_json)
    return state


def ask(api, ws, question):
    return api.post(f"/workspaces/{ws}/ask", json={"question": question})


def test_answer_cites_pages_and_logs_run(api, tiny_pdf, fake_llm):
    get_settings().min_relevance = 0.0
    ws = workspace(api)
    upload(api, ws, tiny_pdf)
    fake_llm["reply"] = {
        "answerable": True,
        "sentences": [
            {"text": "Dot products are scaled by the square root of the key size.", "sources": ["S1"]},
            {"text": "Attention replaces recurrence.", "sources": ["S2", "S1"]},
        ],
    }
    r = ask(api, ws, "Why scale dot products by the square root of the key size?")
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["refused"] is False
    # S1 is the top hit (page 2, Method); S2 is page 1. Numbered by first use.
    assert [(c["n"], c["page"]) for c in a["citations"]] == [(1, 2), (2, 1)]
    assert a["sentences"][1]["citations"] == [1, 2]
    assert a["answer"] == (
        "Dot products are scaled by the square root of the key size. [1] Attention replaces recurrence. [1][2]"
    )
    # The model saw labelled sources with page numbers and could only cite S1/S2.
    call = fake_llm["calls"][0]
    assert "[S1] A Tiny Test Paper — page 2" in call["user"]
    assert call["schema"]["properties"]["sentences"]["items"]["properties"]["sources"]["items"]["enum"] == ["S1", "S2"]
    # The run is logged with the settings snapshot.
    with db.session() as conn:
        run = conn.execute("SELECT * FROM runs WHERE id = ?", (a["run_id"],)).fetchone()
    assert run["question"].startswith("Why scale") and json.loads(run["config_json"])["llm_model"]
    assert json.loads(run["answer_json"])["citations"][0]["page"] == 2


def test_low_relevance_refuses_without_calling_llm(api, tiny_pdf, fake_llm):
    get_settings().min_relevance = 0.99
    ws = workspace(api)
    upload(api, ws, tiny_pdf)
    a = ask(api, ws, "What is the best chocolate cake recipe?").json()
    assert a["refused"] is True and a["answer"] == REFUSAL_NO_MATCH
    assert a["citations"] == [] and fake_llm["calls"] == []


def test_empty_workspace_refuses(api, fake_llm):
    a = ask(api, workspace(api), "Anything?").json()
    assert a["refused"] is True and fake_llm["calls"] == []


def test_model_says_unanswerable(api, tiny_pdf, fake_llm):
    get_settings().min_relevance = 0.0
    ws = workspace(api)
    upload(api, ws, tiny_pdf)
    fake_llm["reply"] = {"answerable": False, "sentences": []}
    a = ask(api, ws, "How many GPUs were used?").json()
    assert a["refused"] is True and a["answer"] == REFUSAL_MODEL


def test_llm_failure_is_503(api, tiny_pdf, fake_llm):
    get_settings().min_relevance = 0.0
    ws = workspace(api)
    upload(api, ws, tiny_pdf)
    fake_llm["reply"] = llm.LLMError("Cannot reach Ollama")
    r = ask(api, ws, "attention")
    assert r.status_code == 503 and "Ollama" in r.json()["detail"]


def test_empty_question_is_422(api):
    assert ask(api, workspace(api), "   ").status_code == 422


def test_build_answer_ignores_invented_labels_and_duplicates():
    chunks = [
        {"id": f"d:{i}", "document_id": "d", "document_title": "T", "page": i, "section": "", "score": 0.9, "text": "x"}
        for i in (1, 2)
    ]
    out = AnswerOut(
        answerable=True,
        sentences=[
            AnswerSentence(text="A.", sources=["S2", "S2", "S7"]),
            AnswerSentence(text="B.", sources=[]),
            AnswerSentence(text="  ", sources=["S1"]),
        ],
    )
    a = build_answer("q", chunks, out)
    assert [(s.text, s.citations) for s in a.sentences] == [("A.", [1]), ("B.", [])]
    assert [(c.n, c.page) for c in a.citations] == [(1, 2)]
    assert a.text == "A. [1] B."
