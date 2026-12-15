"""F7 fix: a citation alone does not discard a quote the model labels as the paper's own finding."""

import pytest

from papertrail.config import get_settings
from papertrail.evidence.stance import attributes_finding_to_cited_work, is_other_work, label_paper
from papertrail.retrieval.search import PaperEvidence
from tests.test_evidence import chunk, fake_stance  # noqa: F401  (fixture)

LRA = "the slowest model is the Reformer model (Kitaev et al., 2020) that is about 80% the speed of vanilla Transformer"
# Q067: the Transformer paper's own ablation (row E) that cites "[9]".
TRANSFORMER = ("In row (E) we replace our sinusoidal positional encoding with learned positional embeddings [9], "
               "and observe nearly identical results to the base model")
KITAEV_SHOWS = "Kitaev et al. (2020) show that LSH attention reduces the cost of attention to O(L log L)"


def reply(quote, evidence_type="own_finding", answer="no"):
    return {"quote": quote, "passage": "P1", "evidence_type": evidence_type, "reason": "r", "answer": answer}


def paper_with(text):
    return PaperEvidence("d", "Paper F7", "f7.pdf", 0.8, True, [chunk(0, f"Background. {text}. More text follows.")])


# --- attributes_finding_to_cited_work -------------------------------------------------------

@pytest.mark.parametrize("quote", [
    KITAEV_SHOWS,
    "Kitaev et al. (2020) found that sharing queries and keys works as well",
    "Gehring and Auli (2017) propose a convolutional encoder-decoder",
    "Vaswani et al. [9] report that attention alone suffices",
    "(Kitaev et al., 2020) show that LSH attention is faster",
    "The work in [12] demonstrates that heads can be pruned",
    "Reformer (Kitaev et al., 2020) also introduced reversible layers",
    "according to Kitaev et al. (2020) the cost is O(L log L)",
    "as shown by (Vaswani et al., 2017) attention scales",
    "as reported in [3] the gap is small",
])
def test_attribution_detected(quote):
    assert attributes_finding_to_cited_work(quote)


@pytest.mark.parametrize("quote", [
    LRA,
    TRANSFORMER,
    "Our model reaches 28.4 BLEU (Table 2) in 2017 settings.",
    "The Transformer (Vaswani et al., 2017) is 1.5 times faster than the baseline in our runs",
    "LightConv outperforms the self-attention baseline by 0.4 BLEU",
    "Kitaev et al. (2020) is the slowest of the efficient models we measured",
    "",
])
def test_no_attribution(quote):
    assert not attributes_finding_to_cited_work(quote)


# --- is_other_work ----------------------------------------------------------------------------

def test_is_other_work_rules():
    assert is_other_work("anything at all", "other_work")
    assert not is_other_work(LRA, "own_finding")
    assert not is_other_work(TRANSFORMER, "own_finding")
    assert is_other_work(KITAEV_SHOWS, "own_finding")
    assert not is_other_work("Our model reaches 28.4 BLEU", "own_finding")
    # No usable label from the model: a citation anywhere still discards, as before.
    assert is_other_work(LRA, "none") and is_other_work(LRA, "") and is_other_work(LRA, None)
    assert not is_other_work("Our model reaches 28.4 BLEU", "none")


# --- through label_paper, LLM mocked ------------------------------------------------------------

def test_lra_own_measurement_is_kept(fake_stance):  # noqa: F811
    fake_stance["replies"] = {"Paper F7": reply(LRA)}
    s = label_paper("Is Reformer faster than the standard Transformer?", paper_with(LRA))
    assert (s.stance, s.source, s.model_stance, s.quote_found) == ("contradicting", "llm", "contradicting", True)


def test_transformer_own_finding_with_numeric_citation_is_kept(fake_stance):  # noqa: F811
    fake_stance["replies"] = {"Paper F7": reply(TRANSFORMER, answer="yes")}
    s = label_paper("Are learned positional embeddings as good as sinusoidal ones?", paper_with(TRANSFORMER))
    assert (s.stance, s.source) == ("supporting", "llm")


def test_quote_attributed_to_cited_work_is_still_discarded(fake_stance):  # noqa: F811
    fake_stance["replies"] = {"Paper F7": reply(KITAEV_SHOWS, answer="yes")}
    s = label_paper("Is LSH attention efficient?", paper_with(KITAEV_SHOWS))
    assert (s.stance, s.source, s.model_stance) == ("not_addressing", "rule:other_work", "supporting")


def test_other_work_label_is_still_discarded_even_without_citation(fake_stance):  # noqa: F811
    quote = "which is based solely on self-attention, set new records"
    fake_stance["replies"] = {"Paper F7": reply(quote, evidence_type="other_work", answer="yes")}
    s = label_paper("Is self-attention necessary?", paper_with(quote))
    assert (s.stance, s.source) == ("not_addressing", "rule:other_work")


def test_quote_without_citation_is_unaffected(fake_stance):  # noqa: F811
    quote = "Our RNMT+ model outperforms the Transformer on WMT14 En-Fr by 1.2 BLEU"
    fake_stance["replies"] = {"Paper F7": reply(quote, answer="no")}
    s = label_paper("Is the Transformer the best model?", paper_with(quote))
    assert (s.stance, s.source) == ("contradicting", "llm")


def test_prompt_v1_is_unchanged(fake_stance, monkeypatch):  # noqa: F811
    """v1 never used the other-work rule; the F7 change must not alter it."""
    monkeypatch.setattr(get_settings(), "stance_prompt_version", 1)
    for quote in (LRA, KITAEV_SHOWS):
        fake_stance["replies"] = {"Paper F7": {"quote": quote, "passage": "P1", "reason": "r", "stance": "supporting"}}
        s = label_paper("q", paper_with(quote))
        assert (s.stance, s.source) == ("supporting", "llm")
