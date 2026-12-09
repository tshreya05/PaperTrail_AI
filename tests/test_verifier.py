import pytest

from papertrail import llm
from papertrail.config import get_settings
from papertrail.verify.claims import Claim
from papertrail.verify.verifier import missing_numbers, summarize, verify_claims
from tests.test_answer import ask, fake_llm  # noqa: F401  (fixture)
from tests.test_documents import upload, workspace

PASSAGES = {
    "d:1": "In this work we employ h = 8 parallel attention layers, or heads.",
    "d:2": "We trained the base models for a total of 100,000 steps or 12 hours.",
}


def claim(cid, text, chunk_ids):
    return Claim(cid, text, 0, [1] if chunk_ids else [], chunk_ids)


@pytest.fixture
def fake_verify(monkeypatch):
    state = {"verdicts": [], "calls": []}

    def complete_json(system, user, output, *, schema=None, max_retries=1):
        state["calls"].append({"user": user, "schema": schema})
        return output.model_validate({"verdicts": state["verdicts"]})

    monkeypatch.setattr(llm, "complete_json", complete_json)
    return state


def test_labels_from_model_and_passages_numbered_once(fake_verify):
    claims = [claim("c1", "The base model uses 8 heads.", ["d:1"]),
              claim("c2", "The base model uses 16 heads.", ["d:1"]),
              claim("c3", "Base models trained for 12 hours.", ["d:2"])]
    fake_verify["verdicts"] = [
        {"claim_id": "c1", "reason": "h = 8 heads", "label": "supported"},
        {"claim_id": "c2", "reason": "passage says 8", "label": "contradicted"},
        {"claim_id": "c3", "reason": "12 hours", "label": "supported"},
    ]
    v = verify_claims(claims, PASSAGES)
    assert [(x.claim_id, x.label, x.source) for x in v] == [
        ("c1", "supported", "llm"), ("c2", "contradicted", "llm"), ("c3", "supported", "llm")]
    user = fake_verify["calls"][0]["user"]
    assert user.count("[P1]") == 1 and "c2 (cites P1): The base model uses 16 heads." in user
    assert fake_verify["calls"][0]["schema"]["properties"]["verdicts"]["items"]["properties"]["claim_id"]["enum"] == ["c1", "c2", "c3"]
    assert summarize(v) == {"supported": 2, "unsupported": 0, "contradicted": 1, "total": 3, "all_supported": False}


def test_number_guard_downgrades_wrong_figure(fake_verify):
    fake_verify["verdicts"] = [{"claim_id": "c1", "reason": "looks right", "label": "supported"}]
    v = verify_claims([claim("c1", "Base models trained for 200,000 steps.", ["d:2"])], PASSAGES)[0]
    assert (v.label, v.source) == ("unsupported", "rule:number_missing") and "200000" in v.reason


def test_number_guard_handles_separators_and_model_names():
    assert missing_numbers("Trained for 100000 steps on 8 P100 GPUs.", ["100,000 steps", "8 NVIDIA P100 GPUs"]) == set()
    assert missing_numbers("Uses 16 heads.", [PASSAGES["d:1"]]) == {"16"}


def test_uncited_claim_is_unsupported_without_llm(fake_verify):
    v = verify_claims([claim("c1", "Attention is all you need.", [])], PASSAGES)[0]
    assert (v.label, v.source) == ("unsupported", "rule:no_citation") and fake_verify["calls"] == []


def test_missing_verdict_defaults_to_unsupported(fake_verify):
    fake_verify["verdicts"] = []
    v = verify_claims([claim("c1", "The model uses 8 heads.", ["d:1"])], PASSAGES)[0]
    assert (v.label, v.source) == ("unsupported", "rule:no_verdict")


def test_ask_returns_claims_with_labels(api, tiny_pdf, fake_llm):  # noqa: F811
    get_settings().min_relevance = 0.0
    ws = workspace(api)
    upload(api, ws, tiny_pdf)
    fake_llm["reply"] = {"answerable": True, "sentences": [
        {"quote": "We scale dot products by the square root of the key size", "text": "Dot products are scaled by the square root of the key size.", "sources": ["S1"]},
    ]}
    a = ask(api, ws, "Why scale dot products?").json()
    assert a["verification"] == {"supported": 1, "unsupported": 0, "contradicted": 0, "total": 1, "all_supported": True}
    c = a["claims"][0]
    assert (c["id"], c["label"], c["citations"], c["quote_found"]) == ("c1", "supported", [1], True)
    assert [x["output"] for x in fake_llm["all_calls"]] == ["AnswerOut", "VerifyOut"]


def test_ask_with_verify_off_skips_verification(api, tiny_pdf, fake_llm):  # noqa: F811
    get_settings().min_relevance = 0.0
    ws = workspace(api)
    upload(api, ws, tiny_pdf)
    fake_llm["reply"] = {"answerable": True, "sentences": [{"quote": "", "text": "Dot products are scaled.", "sources": ["S1"]}]}
    a = api.post(f"/workspaces/{ws}/ask", json={"question": "Why scale?", "verify": False}).json()
    assert a["claims"] == [] and a["verification"] is None
    assert [x["output"] for x in fake_llm["all_calls"]] == ["AnswerOut"]
