"""verify_mode: "batch" (one LLM call, the default) vs "per_claim" (one call per claim)."""

import re

import pytest

from papertrail import llm
from papertrail.config import Settings, get_settings
from papertrail.verify import verifier
from papertrail.verify.claims import Claim
from papertrail.verify.verifier import SYSTEM, verify_claims

PASSAGES = {
    "d:1": "In this work we employ h = 8 parallel attention layers, or heads.",
    "d:2": "We trained the base models for a total of 100,000 steps or 12 hours.",
    "d:3": "Dropout of 0.1 is applied to the output of each sub-layer.",
}


def claim(cid, text, chunk_ids):
    return Claim(cid, text, 0, [1] if chunk_ids else [], chunk_ids)


CLAIMS = [
    claim("c1", "The base model uses 8 heads.", ["d:1"]),
    claim("c2", "Base models trained for 12 hours.", ["d:2"]),
    claim("c3", "Nothing is cited here.", []),
    claim("c4", "Dropout is 0.1 and there are 8 heads.", ["d:3", "d:1"]),
]


@pytest.fixture
def fake(monkeypatch):
    """Records calls. `labels` maps claim id -> label; `fail` lists claim ids whose call raises."""
    state = {"calls": [], "labels": {}, "fail": set()}

    def complete_json(system, user, output, *, schema=None, max_retries=1):
        ids = schema["properties"]["verdicts"]["items"]["properties"]["claim_id"]["enum"]
        state["calls"].append({"system": system, "user": user, "ids": ids})
        if state["fail"] & set(ids):
            raise llm.LLMError("Model output did not match VerifyOut")
        return output.model_validate({"verdicts": [
            {"claim_id": i, "reason": f"reason {i}", "label": state["labels"].get(i, "supported")} for i in ids]})

    monkeypatch.setattr(llm, "complete_json", complete_json)
    return state


def test_default_is_batch():
    assert Settings.model_fields["verify_mode"].default == "batch"


def test_batch_makes_one_call_with_the_unchanged_message(fake):
    v = verify_claims(CLAIMS, PASSAGES)  # mode from settings: batch
    assert len(fake["calls"]) == 1
    call = fake["calls"][0]
    assert call["system"] == SYSTEM and call["ids"] == ["c1", "c2", "c4"]
    assert call["user"] == (
        "Passages:\n\n"
        f"[P1]\n{PASSAGES['d:1']}\n\n[P2]\n{PASSAGES['d:2']}\n\n[P3]\n{PASSAGES['d:3']}\n\n"
        "Claims:\n"
        "c1 (cites P1): The base model uses 8 heads.\n"
        "c2 (cites P2): Base models trained for 12 hours.\n"
        "c4 (cites P3, P1): Dropout is 0.1 and there are 8 heads."
    )
    assert [(x.claim_id, x.label, x.source) for x in v] == [
        ("c1", "supported", "llm"), ("c2", "supported", "llm"),
        ("c3", "unsupported", "rule:no_citation"), ("c4", "supported", "llm")]


def test_per_claim_makes_one_call_per_cited_claim_with_only_its_passages(fake):
    verify_claims(CLAIMS, PASSAGES, mode="per_claim")
    assert [c["ids"] for c in fake["calls"]] == [["c1"], ["c2"], ["c4"]]  # c3 cites nothing: no call
    assert all(c["system"] == SYSTEM for c in fake["calls"])
    for call, own in zip(fake["calls"], [["d:1"], ["d:2"], ["d:3", "d:1"]]):
        shown = [cid for cid, text in PASSAGES.items() if text in call["user"]]
        assert sorted(shown) == sorted(own)
        assert len(re.findall(r"^c\d+ \(cites", call["user"], flags=re.M)) == 1
    # Passages are renumbered from P1 inside each call.
    assert fake["calls"][1]["user"] == f"Passages:\n\n[P1]\n{PASSAGES['d:2']}\n\nClaims:\nc2 (cites P1): Base models trained for 12 hours."
    assert fake["calls"][2]["user"].endswith("c4 (cites P1, P2): Dropout is 0.1 and there are 8 heads.")


def test_per_claim_is_chosen_by_the_setting(fake, monkeypatch):
    monkeypatch.setattr(get_settings(), "verify_mode", "per_claim")
    verify_claims(CLAIMS, PASSAGES)
    assert len(fake["calls"]) == 3


def test_per_claim_verdicts_in_claim_order_with_same_types(fake):
    fake["labels"] = {"c1": "contradicted", "c2": "supported", "c4": "unsupported"}
    v = verify_claims(CLAIMS, PASSAGES, mode="per_claim")
    assert all(isinstance(x, verifier.Verdict) for x in v)
    assert [(x.claim_id, x.label, x.source, x.reason) for x in v] == [
        ("c1", "contradicted", "llm", "reason c1"),
        ("c2", "supported", "llm", "reason c2"),
        ("c3", "unsupported", "rule:no_citation", "The claim cites no passage."),
        ("c4", "unsupported", "llm", "reason c4"),
    ]
    assert fake["labels"] and verifier.summarize(v)["total"] == 4


def test_number_check_applies_in_both_modes(fake):
    wrong = [claim("c1", "Base models trained for 200,000 steps.", ["d:2"])]
    for mode in ("batch", "per_claim"):
        v = verify_claims(wrong, PASSAGES, mode=mode)[0]
        assert (v.label, v.source) == ("unsupported", "rule:number_missing"), mode


def test_per_claim_llm_error_leaves_only_that_claim_unsupported(fake):
    fake["fail"] = {"c2"}
    v = verify_claims(CLAIMS, PASSAGES, mode="per_claim")
    assert len(fake["calls"]) == 3  # the failure did not stop the later claim
    by_id = {x.claim_id: x for x in v}
    assert (by_id["c2"].label, by_id["c2"].source) == ("unsupported", "rule:no_verdict")
    assert "failed" in by_id["c2"].reason
    assert by_id["c1"].label == "supported" and by_id["c4"].label == "supported"


def test_per_claim_raises_when_every_call_fails_like_batch(fake):
    fake["fail"] = {"c1", "c2", "c4"}
    with pytest.raises(llm.LLMError):
        verify_claims(CLAIMS, PASSAGES, mode="batch")
    with pytest.raises(llm.LLMError):
        verify_claims(CLAIMS, PASSAGES, mode="per_claim")


def test_unknown_mode_is_rejected(fake):
    with pytest.raises(ValueError, match="verify_mode"):
        verify_claims(CLAIMS, PASSAGES, mode="parallel")
    assert fake["calls"] == []
