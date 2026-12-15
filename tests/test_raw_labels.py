"""Rule decisions stay traceable: the model's own label is kept next to the final one,
in evaluation records, in the stored runs, and in /runs."""

import sys
from dataclasses import asdict, fields
from pathlib import Path

from papertrail.config import get_settings
from papertrail.evidence import stance as stance_mod
from papertrail.evidence.stance import EvidenceMap, PaperStance
from papertrail.verify.claims import Claim
from papertrail.verify.verifier import Verdict, verify_claims
from tests.test_answer import fake_llm  # noqa: F401  (fixture)
from tests.test_documents import upload, workspace
from tests.test_evidence import fake_stance  # noqa: F401  (fixture)
from tests.test_per_paper import three_papers  # noqa: F401  (fixture)

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
import run_eval  # noqa: E402

OTHER_WORK = PaperStance(
    document_id="doc-a", title="Paper A", stance="not_addressing",
    reason="Downgraded: the model said supporting, but its evidence describes other papers' work.",
    quote="Model Y (Smith et al., 2017) achieves 30 BLEU", quote_found=True,
    passage={"id": "doc-a:0003", "page": 4, "section": "Related Work", "text": "...", "score": 0.7},
    top_score=0.7, source="rule:other_work", model_stance="supporting", evidence_type="other_work",
)
BELOW = PaperStance(
    document_id="doc-b", title="Paper B", stance="not_addressing",
    reason="No passage in this paper is relevant enough to the question.", quote="", quote_found=None,
    passage=None, top_score=0.3, source="rule:below_threshold",
)


# --- 1. eval/run_eval.py evidence-map records -----------------------------------------------

def test_eval_record_keeps_every_paper_stance_field(monkeypatch):
    def fake_map(conn, ws, question, *, k, document_ids):
        assert document_ids == ["doc-a", "doc-b"]
        return EvidenceMap(question, [OTHER_WORK, BELOW], latency_ms=5, run_id="run-1")

    monkeypatch.setattr(stance_mod, "build_evidence_map", fake_map)
    row = {"id": "Q900", "type": "contradiction", "question": "Is X needed?",
           "expected_stances": "2001.00001=contradicting | 2001.00002=not_addressing"}
    rec = run_eval.run_question(None, "ws", row, {"2001.00001": "doc-a", "2001.00002": "doc-b"})

    assert rec["mode"] == "evidence_map" and rec["run_id"] == "run-1"
    a, b = rec["stances"]
    every = {f.name for f in fields(PaperStance)}
    assert every <= a.keys() and every <= b.keys()  # nothing hand-picked away
    assert a == {"paper": "2001.00001", **asdict(OTHER_WORK)}
    assert (a["evidence_type"], a["model_stance"], a["source"], a["stance"]) == (
        "other_work", "supporting", "rule:other_work", "not_addressing")
    assert (b["paper"], b["source"], b["model_stance"], b["evidence_type"]) == ("2001.00002", "rule:below_threshold", None, None)


# --- 2. stances: rule overrides keep the model's label, stored and returned by /runs ----------

def test_rule_overridden_stances_keep_the_model_label_in_runs(api, three_papers, fake_stance):  # noqa: F811
    ws, docs = three_papers
    get_settings().min_relevance = 0.18  # fake embedder: tiny 0.22, conv above, bread 0.13 (below)
    fake_stance["replies"] = {
        # The model answers "no", but tags its evidence as other papers' work -> rule:other_work.
        "Convolutions": {"quote": "Dynamic convolutions match attention on translation", "passage": "P1",
                         "reason": "Convolutions match attention.", "evidence_type": "other_work", "answer": "no"},
        # The quote is not in the paper -> rule:quote_not_found.
        "Tiny": {"quote": "attention is the only thing that ever works anywhere", "passage": "P1",
                 "reason": "Claims attention is needed.", "evidence_type": "own_finding", "answer": "yes"},
    }
    m = api.post(f"/workspaces/{ws}/evidence-map", json={"question": "Is attention necessary for translation?"}).json()

    runs = api.get(f"/workspaces/{ws}/runs").json()
    run = next(r for r in runs if r["id"] == m["run_id"])
    assert run["mode"] == "evidence_map" and run["claim_verdicts"] == []
    by_title = {s["title"]: s for s in run["stances"]}
    assert set(by_title["On Convolutions"]) == set(
        ["document_id", "title", "stance", "model_stance", "evidence_type", "source", "quote", "quote_found", "reason"])

    conv = by_title["On Convolutions"]
    assert (conv["stance"], conv["model_stance"], conv["evidence_type"], conv["source"], conv["quote_found"]) == (
        "not_addressing", "contradicting", "other_work", "rule:other_work", True)
    assert conv["quote"] == "Dynamic convolutions match attention on translation"

    tiny = by_title["A Tiny Test Paper"]
    assert (tiny["stance"], tiny["model_stance"], tiny["evidence_type"], tiny["source"], tiny["quote_found"]) == (
        "not_addressing", "supporting", "own_finding", "rule:quote_not_found", False)

    bread = by_title["Sourdough Baking"]  # no model call: no model label
    assert (bread["source"], bread["model_stance"], bread["evidence_type"]) == ("rule:below_threshold", None, None)


# --- 3. claims: the model's verdict is kept when a rule overrides it --------------------------

def test_number_rule_keeps_the_model_verdict(monkeypatch):
    from papertrail import llm

    def complete_json(system, user, output, *, schema=None, max_retries=1):
        return output.model_validate({"verdicts": [{"claim_id": "c1", "reason": "looks right", "label": "supported"}]})

    monkeypatch.setattr(llm, "complete_json", complete_json)
    passages = {"d:2": "We trained the base models for a total of 100,000 steps or 12 hours."}
    v = verify_claims([Claim("c1", "Base models trained for 200,000 steps.", 0, [1], ["d:2"])], passages)[0]
    assert (v.label, v.source) == ("unsupported", "rule:number_missing")
    assert (v.model_label, v.model_reason) == ("supported", "looks right")


def test_verdicts_without_a_model_call_have_no_model_label():
    v = verify_claims([Claim("c1", "Uncited.", 0, [], [])], {})[0]
    assert (v.source, v.model_label, v.model_reason) == ("rule:no_citation", None, None)
    assert Verdict("c", "supported", "r", "llm").model_label is None  # new fields are optional


def test_ask_and_runs_return_the_model_verdict(api, tiny_pdf, fake_llm):  # noqa: F811
    get_settings().min_relevance = 0.0
    ws = workspace(api)
    upload(api, ws, tiny_pdf)
    fake_llm["reply"] = {"answerable": True, "sentences": [
        {"quote": "We scale dot products by the square root of the key size",
         "text": "Dot products are scaled 3 times.", "sources": ["S1"]},
    ]}
    # The fake verifier calls every claim "supported"; the number rule overrides it ("3" is not in the passage).
    a = api.post(f"/workspaces/{ws}/ask", json={"question": "Why scale?"}).json()
    c = a["claims"][0]
    assert (c["label"], c["source"], c["model_label"], c["model_reason"]) == (
        "unsupported", "rule:number_missing", "supported", "stated")

    run = next(r for r in api.get(f"/workspaces/{ws}/runs").json() if r["id"] == a["run_id"])
    assert run["claims"] == 1 and run["claims_unsupported"] == 1  # existing fields unchanged
    assert run["stances"] == []
    assert run["claim_verdicts"] == [{
        "id": "c1", "text": "Dot products are scaled 3 times.", "label": "unsupported",
        "source": "rule:number_missing", "reason": c["reason"], "model_label": "supported", "model_reason": "stated",
    }]


def test_runs_from_before_the_change_return_none_for_new_fields(api):
    from papertrail import db

    ws = workspace(api)
    with db.session() as conn:  # rows shaped like those stored before model_label / evidence_type existed
        db.log_run(conn, workspace_id=ws, question="old answer", mode="answer+verify", config={},
                   claims=[{"id": "c1", "text": "t", "label": "supported", "source": "llm", "reason": "r"}])
        db.log_run(conn, workspace_id=ws, question="old map", mode="evidence_map", config={},
                   evidence=[{"document_id": "d", "title": "T", "stance": "supporting", "source": "llm", "reason": "r"}])
    runs = {r["question"]: r for r in api.get(f"/workspaces/{ws}/runs").json()}
    assert runs["old answer"]["claim_verdicts"][0]["model_label"] is None
    old = runs["old map"]["stances"][0]
    assert old["stance"] == "supporting" and old["model_stance"] is None and old["evidence_type"] is None
