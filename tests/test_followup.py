"""Follow-up questions are rewritten into complete questions using the previous turn."""

import pytest

from papertrail import llm
from papertrail.answer import followup as F
from tests.test_details import paper, workspace  # noqa: F401  (fixture)

HISTORY = [F.Turn(question="When were both papers published?",
                  answer='"Alpha Networks" was published at ICLR 2019. "Beta Models" was first posted on arXiv in April 2021.',
                  papers=["Alpha Networks", "Beta Models"])]


@pytest.mark.parametrize("q", ["Who wrote it?", "And the second paper?", "Why?", "What about Beta Models?",
                               "How do they compare?", "Explain that further", "Who are the authors?"])
def test_follow_ups_are_recognised(q):
    assert F.looks_like_follow_up(q)


@pytest.mark.parametrize("q", ["How does multi-head attention work in Transformer models?",
                               "What datasets were used to evaluate Beta Models on translation?"])
def test_complete_questions_are_left_alone(q, monkeypatch):
    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: pytest.fail("no model call"))
    assert not F.looks_like_follow_up(q)
    assert F.standalone(q, HISTORY) is None


def test_no_conversation_means_no_rewrite(monkeypatch):
    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: pytest.fail("no model call"))
    assert F.standalone("Who wrote it?", None) is None
    assert F.standalone("Who wrote it?", []) is None


def test_rewrite_sees_the_conversation_and_its_papers(monkeypatch):
    seen = {}

    def fake(system, user, output, **k):
        seen["user"] = user
        return F.RewriteOut(question="Who wrote Beta Models?")

    monkeypatch.setattr(llm, "complete_json", fake)
    assert F.standalone("And who wrote the second one?", HISTORY) == "Who wrote Beta Models?"
    assert 'Papers cited: "Alpha Networks"; "Beta Models"' in seen["user"]
    assert seen["user"].endswith("New question: And who wrote the second one?")


@pytest.mark.parametrize("out", ["Why?", "  why ", "", "x" * 500])
def test_unchanged_empty_or_runaway_rewrites_are_ignored(out, monkeypatch):
    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: F.RewriteOut(question=out))
    assert F.standalone("Why?", HISTORY) is None


def test_model_failure_answers_the_question_as_typed(monkeypatch):
    def down(*a, **k):
        raise llm.LLMError("down")

    monkeypatch.setattr(llm, "complete_json", down)
    assert F.standalone("Who wrote it?", HISTORY) is None


def test_api_answers_the_rewritten_question_and_says_so(api, workspace, monkeypatch):  # noqa: F811
    def fake(system, user, output, **k):
        assert output is F.RewriteOut, "only the rewrite needs the model here"
        return F.RewriteOut(question="Who wrote Alpha Networks?")

    monkeypatch.setattr(llm, "complete_json", fake)
    history = [{"question": "When was Alpha Networks published?", "answer": "At ICLR 2019.", "papers": ["Alpha Networks"]}]
    r = api.post(f"/workspaces/{workspace}/ask", json={"question": "Who wrote it?", "history": history}).json()
    assert r["typed_question"] == "Who wrote it?"
    assert r["question"] == "Who wrote Alpha Networks?"
    assert '"Alpha Networks" is by Ada Lovelace and Alan Turing.' in r["final_answer"]  # PDF property: no model call
    assert "Beta Models" not in r["final_answer"]

    from papertrail import db

    with db.session() as conn:
        run = conn.execute("SELECT question, answer_json FROM runs ORDER BY created_at DESC LIMIT 1").fetchone()
    assert run[0] == "Who wrote Alpha Networks?" and '"typed_question": "Who wrote it?"' in run[1]


def test_api_without_history_is_unchanged(api, workspace, monkeypatch):  # noqa: F811
    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: pytest.fail("no model call for dates"))
    r = api.post(f"/workspaces/{workspace}/ask", json={"question": "When was Alpha Networks published?"}).json()
    assert "typed_question" not in r and r["question"] == "When was Alpha Networks published?"


def test_setting_off_answers_as_typed(api, workspace, monkeypatch):  # noqa: F811
    from papertrail.config import get_settings

    monkeypatch.setattr(get_settings(), "follow_ups", False)
    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: pytest.fail("no rewrite"))
    history = [{"question": "q", "answer": "a", "papers": []}]
    r = api.post(f"/workspaces/{workspace}/ask", json={"question": "When was it published?", "history": history}).json()
    assert "typed_question" not in r
