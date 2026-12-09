import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
import metrics as mx  # noqa: E402

EV = "we mask 15% of all WordPiece tokens in each sequence at random"
ROWS = {
    "Q1": {"id": "Q1", "type": "single", "evidence": EV, "expected_answer": "15%", "expected_stances": ""},
    "Q2": {"id": "Q2", "type": "unanswerable", "evidence": "", "expected_answer": "(none)", "expected_stances": ""},
    "Q3": {"id": "Q3", "type": "single", "evidence": "pruning 38 out of 48 encoder heads results in a drop of only 0.15 BLEU",
           "expected_answer": "38", "expected_stances": ""},
    "Q4": {"id": "Q4", "type": "contradiction", "evidence": "", "expected_answer": "",
           "expected_stances": "A=supporting | B=contradicting | C=not_addressing"},
}
GOOD_CHUNK = "In all of our experiments, we mask 15% of all WordPiece tokens in each sequence at random."
OTHER_CHUNK = "Unrelated text about optimisers and learning rates."


def answer(rid, refused=False, retrieved=(), cited=(), claims=(), verified=None, all_supported=True):
    return {
        "id": rid, "type": ROWS[rid]["type"], "mode": "answer", "refused": refused, "question": f"question {rid}",
        "answer": f"draft {rid}", "answer_verified": verified or f"verified {rid}",
        "retrieved": [{"text": t} for t in retrieved],
        "citations": [{"n": i + 1, "text": t, "page": 1, "paper": "P"} for i, t in enumerate(cited)],
        "claims": [{"id": f"c{i + 1}", "text": f"claim {i + 1}", "citations": [1], "label": lab} for i, lab in enumerate(claims)],
        "verification": {"all_supported": all_supported}, "latency_ms": 60000,
    }


RECORDS = [
    answer("Q1", retrieved=[OTHER_CHUNK, GOOD_CHUNK], cited=[GOOD_CHUNK], claims=["supported", "unsupported"], all_supported=False),
    answer("Q2", refused=True),
    answer("Q3", retrieved=[OTHER_CHUNK], cited=[OTHER_CHUNK], claims=["unsupported"],
           verified="An answer was drafted, but none of its claims could be verified against the cited passages.", all_supported=False),
    {"id": "Q4", "type": "contradiction", "mode": "evidence_map", "latency_ms": 300000,
     "stances": [{"paper": "A", "stance": "supporting"}, {"paper": "B", "stance": "not_addressing"}, {"paper": "C", "stance": "contradicting"}]},
]


def test_refusal_and_retrieval():
    r = mx.refusal_metrics(RECORDS, ROWS)
    assert r["unanswerable_refused"]["rate"] == 1.0 and r["answerable_wrongly_refused"]["n"] == 0
    ret = mx.retrieval_metrics(RECORDS, ROWS)
    assert ret["evidence_phrases_retrieved"] == {"n": 1, "of": 2, "rate": 0.5}


def test_citations_and_verifier():
    c = mx.citation_metrics(RECORDS, ROWS)
    assert c["answers_citing_evidence"]["n"] == 1 and c["citations_containing_evidence"] == {"n": 1, "of": 2, "rate": 0.5}
    v = mx.verifier_metrics(RECORDS)
    assert v["claims"] == 3 and v["labels"]["unsupported"] == 2
    assert v["answers_refused_when_verification_on"]["n"] == 1


def test_stances():
    s = mx.stance_metrics(RECORDS, ROWS)
    assert s["pairs_exact"] == {"n": 1, "of": 3, "rate": 0.333}
    assert s["false_disagreement"]["n"] == 1  # C labelled contradicting, expected not_addressing
    assert s["missed_disagreement"]["n"] == 1  # B expected contradicting
    assert s["wrong_direction"]["n"] == 0


def test_blind_label_export_hides_verdicts_and_scores(tmp_path):
    mx.export_labels(tmp_path, RECORDS, ROWS)
    with open(tmp_path / "label_claims.csv", encoding="utf-8-sig") as f:
        header = next(csv.reader(f))
    assert "label" not in header and "supported" in header  # verifier verdict not shown

    # Human: Q1 c1 supported, Q1 c2 not, Q3 c1 actually supported (verifier wrongly flagged it).
    rows = list(csv.DictReader(open(tmp_path / "label_claims.csv", encoding="utf-8-sig")))
    human = {"Q1:c1": "yes", "Q1:c2": "no", "Q3:c1": "yes"}
    for r in rows:
        r["supported"] = human[r["key"]]
    with open(tmp_path / "label_claims.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)

    h = mx.hand_label_metrics(tmp_path, RECORDS)
    assert h["claims_labelled"] == 3
    assert h["unsupported_rate_verification_off"] == {"n": 1, "of": 3, "rate": 0.333}
    assert h["unsupported_rate_verification_on"] == {"n": 0, "of": 1, "rate": 0.0}  # only Q1:c1 kept
    assert h["supported_claims_wrongly_removed"] == {"n": 1, "of": 2, "rate": 0.5}  # Q3:c1
    assert h["verifier_precision_flagging_unsupported"] == {"n": 1, "of": 2, "rate": 0.5}
    assert h["verifier_recall_flagging_unsupported"] == {"n": 1, "of": 1, "rate": 1.0}


def test_markdown_marks_unfrozen():
    m = {"run": "r", "model": "m", "questions_scored": 4, "labels_sha256": None, "reportable": False,
         "refusal": mx.refusal_metrics(RECORDS, ROWS), "retrieval": mx.retrieval_metrics(RECORDS, ROWS),
         "citations": mx.citation_metrics(RECORDS, ROWS), "verifier": mx.verifier_metrics(RECORDS),
         "stances": mx.stance_metrics(RECORDS, ROWS), "latency": mx.latency_metrics(RECORDS)}
    md = mx.to_markdown(m)
    assert "UNFROZEN: not for reporting" in md and "| Stance pairs exact | 1/3 (33%) |" in md
    json.dumps(m)  # serialisable


def test_answer_label_wording_is_normalized():
    assert mx.normalize_answer_label("Correct") == "yes"
    assert mx.normalize_answer_label("partially correct ") == "partial"
    assert mx.normalize_answer_label("system answer wrong") == "no"
    assert mx.normalize_answer_label("maybe") is None


def test_markdown_marks_post_eval():
    m = {"run": "post-eval-x", "model": "m", "questions_scored": 4, "labels_sha256": "abc", "reportable": True, "post_eval": True,
         "refusal": mx.refusal_metrics(RECORDS, ROWS), "retrieval": mx.retrieval_metrics(RECORDS, ROWS),
         "citations": mx.citation_metrics(RECORDS, ROWS), "verifier": mx.verifier_metrics(RECORDS),
         "stances": mx.stance_metrics(RECORDS, ROWS), "latency": mx.latency_metrics(RECORDS)}
    assert "POST-EVALUATION run" in mx.to_markdown(m)
