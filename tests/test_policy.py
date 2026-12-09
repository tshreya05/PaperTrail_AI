from papertrail.answer.generate import REFUSAL_UNVERIFIED, Answer, Citation, Sentence
from papertrail.config import get_settings
from tests.test_answer import fake_llm  # noqa: F401  (fixture)
from tests.test_documents import upload, workspace


def verified_answer(labels: list[str]) -> Answer:
    """Two sentences; the second was split into two claims. Claim labels in order c1, c2, c3."""
    a = Answer(
        "q", refused=False, refusal_reason=None,
        sentences=[Sentence("Trained on 8 GPUs.", [1]), Sentence("Base 12 hours, big 3.5 days.", [1, 2])],
        citations=[Citation(1, "d:1", "d", "T", 7, "", 0.8, "x"), Citation(2, "d:2", "d", "T", 8, "", 0.8, "y")],
    )
    texts = [("Trained on 8 GPUs.", 0, [1]), ("Base trained 12 hours.", 1, [1, 2]), ("Big trained 3.5 days.", 1, [1, 2])]
    a.claims = [{"id": f"c{i}", "text": t, "sentence_index": si, "citations": c, "label": lab}
                for i, ((t, si, c), lab) in enumerate(zip(texts, labels), 1)]
    a.verification = {"total": 3}
    return a


def test_flag_tags_sentence_with_worst_label():
    a = verified_answer(["supported", "unsupported", "contradicted"])
    assert a.flagged_text == "Trained on 8 GPUs. [1] Base 12 hours, big 3.5 days. [1][2] [contradicted]"
    assert a.final_text("flag") == a.flagged_text


def test_remove_keeps_only_supported_claims():
    a = verified_answer(["supported", "supported", "unsupported"])
    assert a.verified_text == "Trained on 8 GPUs. [1] Base trained 12 hours. [1][2]"
    assert a.final_text("remove") == a.verified_text
    assert a.text == "Trained on 8 GPUs. [1] Base 12 hours, big 3.5 days. [1][2]"  # draft is kept


def test_remove_with_nothing_supported_refuses():
    a = verified_answer(["unsupported", "contradicted", "unsupported"])
    assert a.verified_text == REFUSAL_UNVERIFIED


def test_all_supported_flag_has_no_tags():
    a = verified_answer(["supported"] * 3)
    assert a.flagged_text == a.text


def test_no_verification_means_no_policy_output():
    a = verified_answer(["supported"] * 3)
    a.verification, a.claims = None, []
    assert a.flagged_text is None and a.verified_text is None and a.final_text("remove") == a.text
    d = a.to_dict("remove")
    assert d["policy"] is None and d["final_answer"] == d["answer"]


def test_ask_policy_parameter(api, tiny_pdf, fake_llm):  # noqa: F811
    get_settings().min_relevance = 0.0
    ws = workspace(api)
    upload(api, ws, tiny_pdf)
    fake_llm["reply"] = {"answerable": True, "sentences": [
        {"quote": "We scale dot products by the square root of the key size", "text": "Dot products are scaled.", "sources": ["S1"]},
        {"quote": "", "text": "Attention was invented in 1999.", "sources": ["S2"]},
    ]}
    fake_llm["verify"] = {"verdicts": [
        {"claim_id": "c1", "reason": "stated", "label": "supported"},
        {"claim_id": "c2", "reason": "not stated", "label": "unsupported"},
    ]}
    flag = api.post(f"/workspaces/{ws}/ask", json={"question": "Why scale?"}).json()
    assert flag["policy"] == "flag"
    # Citation numbers depend on retrieval order (the quote repair may move sentence 1), so
    # check the structure: sentence 1 untagged, sentence 2 tagged.
    first, second = flag["final_answer"].split(" Attention")
    assert first.startswith("Dot products are scaled. [") and "[unsupported]" not in first
    assert second.endswith("] [unsupported]")
    remove = api.post(f"/workspaces/{ws}/ask", json={"question": "Why scale?", "policy": "remove"}).json()
    assert remove["final_answer"].startswith("Dot products are scaled. [") and "1999" not in remove["final_answer"]
    assert api.post(f"/workspaces/{ws}/ask", json={"question": "x", "policy": "hide"}).status_code == 422
