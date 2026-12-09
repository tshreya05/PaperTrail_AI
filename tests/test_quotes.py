from papertrail.answer.generate import SYSTEM_V1, AnswerOut, AnswerSentence, answer_schema, build_answer, resolve_labels
from papertrail.answer.quotes import locate, quote_in

PASSAGES = [
    "Recurrent neural networks have been firmly established as state of the art approaches.",
    "We apply dropout to the output of each sub-layer. For the base model, we use a rate of Pdrop = 0.1.",
    "In this work, we use sine and cosine functions of different frequencies.",
]


def chunks():
    return [
        {"id": f"d:{i}", "document_id": "d", "document_title": "T", "page": p, "section": "", "score": 0.8, "text": t}
        for i, (p, t) in enumerate(zip((2, 8, 6), PASSAGES))
    ]


def test_quote_matching_ignores_pdf_noise():
    assert quote_in("we use a rate of P drop = 0.1", PASSAGES[1])  # spacing differs
    assert quote_in("sine and cosine func- tions of different frequencies", PASSAGES[2])  # hyphenation
    assert not quote_in("sine and cosine functions", PASSAGES[1])
    assert not quote_in("0.1", PASSAGES[1])  # too short to be meaningful
    assert locate("sine and cosine functions of different frequencies", PASSAGES) == [2]


def test_quote_matching_tolerates_small_differences():
    # A slip near the end, or one changed word mid-quote, still matches (Day 12: the model
    # wrote "Dynamic convolutions" for "DynamicConv" and lost real evidence).
    assert quote_in("we use sine and cosine functions of different frequency", PASSAGES[2])
    assert quote_in("In this work, we use sine and cosine functions of differing frequencies", PASSAGES[2])
    paper = ("dot-products with all context elements at every time-step. DynamicConv outperforms the best known "
             "result on WMT En-De by 0.4 BLEU and achieves a new state of the art, whereas on WMT En-Fr it matches.")
    assert quote_in("Dynamic convolutions outperform the best known result on WMT En-De by 0.4 BLEU and achieves a new state of the", paper)
    # Different content does not match.
    assert not quote_in("the model uses learned positional embeddings throughout", PASSAGES[2])


def test_scattered_common_words_do_not_match():
    text = ("The model is trained on the data. In the end, the results of the work are shown in the table, "
            "and the method of the paper is used for the task in the experiments of the section.")
    assert not quote_in("the results of the model are the best in the task of the paper", text)
    assert not quote_in("removing most attention heads barely changes BLEU on the test set", text)


def test_wrong_label_is_repaired_to_source_with_quote():
    # The F1 failure: the sentence came from S3 but the model cited S1 and S2.
    labels, found, repaired = resolve_labels(["S1", "S2"], "sine and cosine functions of different frequencies", chunks())
    assert (labels, found, repaired) == (["S3"], True, True)


def test_correct_label_is_kept_and_extra_wrong_label_dropped():
    assert resolve_labels(["S2"], "we use a rate of Pdrop = 0.1", chunks()) == (["S2"], True, False)
    assert resolve_labels(["S2", "S1"], "we use a rate of Pdrop = 0.1", chunks()) == (["S2"], True, True)


def test_quote_not_found_keeps_labels_and_flags():
    assert resolve_labels(["S1"], "a phrase that appears in no passage at all", chunks()) == (["S1"], False, False)


def test_no_quote_keeps_valid_labels_only():
    assert resolve_labels(["S9", "S2", "S2"], "", chunks()) == (["S2"], None, False)


def test_build_answer_renumbers_after_repair():
    out = AnswerOut(answerable=True, sentences=[
        AnswerSentence(text="Positions use sinusoids.", sources=["S1"], quote="sine and cosine functions of different frequencies"),
        AnswerSentence(text="Dropout is 0.1.", sources=["S2"], quote="we use a rate of Pdrop = 0.1"),
    ])
    a = build_answer("q", chunks(), out)
    assert [(c.n, c.page) for c in a.citations] == [(1, 6), (2, 8)]
    assert a.sentences[0].citation_repaired and not a.sentences[1].citation_repaired
    assert a.text == "Positions use sinusoids. [1] Dropout is 0.1. [2]"


def test_schema_versions():
    v2 = answer_schema(["S1"], 2)["properties"]["sentences"]["items"]
    assert list(v2["properties"]) == ["quote", "text", "sources"] and v2["required"] == ["quote", "text", "sources"]
    v1 = answer_schema(["S1"], 1)["properties"]["sentences"]["items"]
    assert list(v1["properties"]) == ["text", "sources"]
    assert "third person" not in SYSTEM_V1  # v1 stays byte-identical so old runs reproduce


def test_ligatures_match_plain_text():
    assert quote_in("Efficiently modeling long sequences with structured state spaces", "Eﬃciently Modeling Long Sequences with Structured State Spaces")
