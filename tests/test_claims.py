import pytest

from papertrail import llm
from papertrail.answer.generate import Answer, Citation, Sentence
from papertrail.verify.claims import needs_split, split_claims


def make_answer(sentences: list[Sentence], refused: bool = False) -> Answer:
    cites = [
        Citation(n, f"doc:{n:04d}", "doc", "Paper", page, "", 0.8, "text")
        for n, page in ((1, 7), (2, 8))
    ]
    return Answer("q", refused=refused, refusal_reason=None, sentences=sentences, citations=cites)


@pytest.fixture
def fake_split(monkeypatch):
    state = {"reply": None, "calls": []}

    def complete_json(system, user, output, *, schema=None, max_retries=1):
        state["calls"].append(user)
        return output.model_validate(state["reply"])

    monkeypatch.setattr(llm, "complete_json", complete_json)
    return state


def test_needs_split():
    assert not needs_split("The base model uses 8 attention heads.")
    assert needs_split("Base models were trained for 12 hours, while big models were trained for 3.5 days.")
    assert needs_split("These sine and cosine functions are used to encode the positions.")
    assert needs_split("The encoder has six layers; the decoder also has six layers.")


def test_simple_answer_makes_no_llm_call(fake_split):
    a = make_answer([
        Sentence("The model was trained on 8 NVIDIA P100 GPUs.", [1], "8 NVIDIA P100 GPUs", True),
        Sentence("Dropout is 0.1.", [2]),
    ])
    claims = split_claims("q", a)
    assert fake_split["calls"] == []
    assert [(c.id, c.text, c.citations, c.chunk_ids) for c in claims] == [
        ("c1", "The model was trained on 8 NVIDIA P100 GPUs.", [1], ["doc:0001"]),
        ("c2", "Dropout is 0.1.", [2], ["doc:0002"]),
    ]
    assert claims[0].quote_found is True and claims[0].split_by_llm is False


def test_compound_sentence_is_split_and_inherits_citations(fake_split):
    a = make_answer([
        Sentence("The model was trained on 8 GPUs.", [1]),
        Sentence("Base models trained for 12 hours, while big models trained for 3.5 days.", [1, 2], "q", False),
    ])
    fake_split["reply"] = {"sentences": [{"index": 1, "claims": [
        "Base models trained for 12 hours.", "Big models trained for 3.5 days."]}]}
    claims = split_claims("How long was training?", a)
    # Only the compound sentence was sent, with the question and full answer as context.
    assert "1. Base models" in fake_split["calls"][0] and "0. The model" not in fake_split["calls"][0]
    assert "Question: How long was training?" in fake_split["calls"][0]
    assert [(c.id, c.text, c.sentence_index, c.citations) for c in claims] == [
        ("c1", "The model was trained on 8 GPUs.", 0, [1]),
        ("c2", "Base models trained for 12 hours.", 1, [1, 2]),
        ("c3", "Big models trained for 3.5 days.", 1, [1, 2]),
    ]
    assert claims[2].split_by_llm and claims[2].quote_found is False


def test_split_that_drops_a_number_is_rejected(fake_split):
    sentence = "Base models trained for 12 hours, while big models trained for 3.5 days."
    a = make_answer([Sentence(sentence, [1])])
    fake_split["reply"] = {"sentences": [{"index": 0, "claims": ["Base models trained for 12 hours."]}]}
    assert [c.text for c in split_claims("q", a)] == [sentence]


def test_missing_or_invented_index_falls_back(fake_split):
    sentence = "It uses 8 heads."
    a = make_answer([Sentence(sentence, [1])])
    fake_split["reply"] = {"sentences": [{"index": 5, "claims": ["Something else."]}]}
    assert [c.text for c in split_claims("q", a)] == [sentence]


def test_refused_answer_has_no_claims(fake_split):
    assert split_claims("q", make_answer([], refused=True)) == []
