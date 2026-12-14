import json

import pytest

from papertrail import db, llm
from papertrail.config import get_settings
from papertrail.evidence.stance import label_paper
from papertrail.retrieval.search import PaperEvidence
from tests.test_per_paper import three_papers  # noqa: F401  (fixture)


@pytest.fixture
def fake_stance(monkeypatch):
    """Replies keyed by a word in the paper title; records which papers reached the LLM."""
    state = {"replies": {}, "papers": []}

    def complete_json(system, user, output, *, schema=None, max_retries=1):
        title = user.split("\n", 1)[0]
        state["papers"].append(title)
        reply = next(v for k, v in state["replies"].items() if k in title)
        return output.model_validate(reply)

    monkeypatch.setattr(llm, "complete_json", complete_json)
    return state


def test_evidence_map_end_to_end(api, three_papers, fake_stance):  # noqa: F811
    ws, docs = three_papers
    get_settings().min_relevance = 0.18  # fake embedder scores: tiny 0.22, bread 0.13 (hash collisions)
    fake_stance["replies"] = {
        "Convolutions": {"quote": "Dynamic convolutions match attention on translation", "passage": "P1",
                         "reason": "The authors report convolutions match attention.", "evidence_type": "own_finding", "answer": "no"},
        "Tiny": {"quote": "attention is the only thing that ever works anywhere", "passage": "P1",
                 "reason": "Claims attention is needed.", "evidence_type": "own_finding", "answer": "yes"},
    }
    r = api.post(f"/workspaces/{ws}/evidence-map", json={"question": "Is attention necessary for translation?"})
    assert r.status_code == 200, r.text
    m = r.json()
    by_title = {p["title"]: p for p in m["papers"]}
    assert [p["document_id"] for p in m["papers"]] == [d["id"] for d in docs]

    conv = by_title["On Convolutions"]
    assert (conv["stance"], conv["source"], conv["quote_found"]) == ("contradicting", "llm", True)
    assert "Dynamic convolutions" in conv["passage"]["text"] and conv["passage"]["page"] == 1

    tiny = by_title["A Tiny Test Paper"]  # quote not in the paper -> conservative downgrade
    assert (tiny["stance"], tiny["source"], tiny["model_stance"]) == ("not_addressing", "rule:quote_not_found", "supporting")

    bread = by_title["Sourdough Baking"]  # below threshold -> no LLM call
    assert (bread["stance"], bread["source"]) == ("not_addressing", "rule:below_threshold")
    assert not any("Sourdough" in t for t in fake_stance["papers"])

    assert m["counts"] == {"supporting": 0, "contradicting": 1, "not_addressing": 2}
    with db.session() as conn:
        run = conn.execute("SELECT mode, evidence_json FROM runs WHERE id = ?", (m["run_id"],)).fetchone()
    assert run["mode"] == "evidence_map" and len(json.loads(run["evidence_json"])) == 3


def chunk(i, text):
    return {"id": f"d:{i}", "page": i + 1, "section": "S", "text": text, "score": 0.8, "document_id": "d"}


def test_passage_label_repaired_to_where_quote_is(fake_stance):
    paper = PaperEvidence("d", "Paper X", "x.pdf", 0.8, True, [
        chunk(0, "Unrelated background about recurrent networks and their history."),
        chunk(1, "Our results show that removing most attention heads barely changes BLEU."),
    ])
    fake_stance["replies"] = {"Paper X": {"quote": "removing most attention heads barely changes BLEU", "passage": "P1",
                                          "reason": "Heads can be removed.", "evidence_type": "own_finding", "answer": "yes"}}
    s = label_paper("Can heads be removed?", paper)
    assert (s.stance, s.passage["id"], s.passage["page"]) == ("supporting", "d:1", 2)


def test_not_addressing_without_quote_is_kept(fake_stance):
    paper = PaperEvidence("d", "Paper Y", "y.pdf", 0.8, True, [chunk(0, "Something about convolutions.")])
    fake_stance["replies"] = {"Paper Y": {"quote": "", "passage": "P1", "reason": "Not discussed.", "evidence_type": "none", "answer": "unclear"}}
    s = label_paper("Can heads be removed?", paper)
    assert (s.stance, s.source, s.quote_found) == ("not_addressing", "llm", False)


def test_empty_question_is_422(api, three_papers):  # noqa: F811
    ws, _ = three_papers
    assert api.post(f"/workspaces/{ws}/evidence-map", json={"question": " "}).status_code == 422


def test_v2_maps_answers_to_stances(fake_stance):
    paper = PaperEvidence("d", "Paper Z", "z.pdf", 0.8, True, [
        chunk(0, "LightConv outperforms the self-attention baseline by 0.4 BLEU on WMT."),
    ])
    for answer, stance in (("yes", "supporting"), ("no", "contradicting"), ("unclear", "not_addressing")):
        fake_stance["replies"] = {"Paper Z": {"quote": "LightConv outperforms the self-attention baseline", "passage": "P1",
                                              "evidence_type": "own_finding", "reason": "r", "answer": answer}}
        s = label_paper("Is self-attention necessary?", paper)
        assert (s.stance, s.model_stance, s.source) == (stance, stance, "llm")


def test_v2_other_work_cannot_decide(fake_stance):
    paper = PaperEvidence("d", "Paper W", "w.pdf", 0.8, True, [
        chunk(0, "The Transformer model (Vaswani et al., 2017), which is based solely on self-attention, set records."),
        chunk(1, "Our RNMT+ model outperforms the Transformer on WMT14 En-Fr by 1.2 BLEU."),
    ])
    # Model flags its own quote as other work.
    fake_stance["replies"] = {"Paper W": {"quote": "which is based solely on self-attention, set records", "passage": "P1",
                                          "evidence_type": "other_work", "reason": "r", "answer": "yes"}}
    s = label_paper("Is self-attention necessary?", paper)
    assert (s.stance, s.source, s.model_stance) == ("not_addressing", "rule:other_work", "supporting")
    # No evidence_type from the model and the quote carries a citation: the code rule catches it.
    fake_stance["replies"]["Paper W"] = {"quote": "The Transformer model (Vaswani et al., 2017), which is based solely on self-attention",
                                         "passage": "P1", "evidence_type": "none", "reason": "r", "answer": "yes"}
    assert label_paper("q", paper).source == "rule:other_work"
    # (A citation alone no longer overrides own_finding: see tests/test_stance_citation_rule.py.)
    # The paper's own result decides normally.
    fake_stance["replies"]["Paper W"] = {"quote": "Our RNMT+ model outperforms the Transformer on WMT14 En-Fr", "passage": "P2",
                                         "evidence_type": "own_finding", "reason": "r", "answer": "no"}
    assert label_paper("q", paper).stance == "contradicting"


def test_citation_pattern():
    from papertrail.evidence.stance import cites_other_work

    assert cites_other_work("as shown by (Vaswani et al., 2017) the model")
    assert cites_other_work("following (Gehring and Auli, 2017)")
    assert cites_other_work("prior work [12] reports") and cites_other_work("see [3, 7]")
    assert not cites_other_work("Our model reaches 28.4 BLEU (Table 2) in 2017 settings.")


def test_v1_still_available(fake_stance):
    get_settings().stance_prompt_version = 1
    paper = PaperEvidence("d", "Paper V", "v.pdf", 0.8, True, [chunk(0, "Only 8 of 96 heads matter when removed from the model.")])
    fake_stance["replies"] = {"Paper V": {"quote": "Only 8 of 96 heads matter when removed", "passage": "P1",
                                          "reason": "r", "stance": "supporting"}}
    assert label_paper("Can heads be removed?", paper).stance == "supporting"
    get_settings().stance_prompt_version = 2


def test_abstract_is_added_first(api, three_papers, fake_stance):  # noqa: F811
    ws, docs = three_papers
    get_settings().min_relevance = 0.18
    seen = {}

    def reply_for(title):
        return {"quote": "", "passage": "P1", "evidence_type": "none", "reason": "r", "answer": "unclear"}

    fake_stance["replies"] = {"Convolutions": reply_for("c"), "Tiny": reply_for("t")}
    r = api.post(f"/workspaces/{ws}/evidence-map", json={"question": "Is attention necessary for translation?", "k": 1})
    assert r.status_code == 200
    with db.session() as conn:
        run = conn.execute("SELECT retrieved_json FROM runs WHERE id = ?", (r.json()["run_id"],)).fetchone()
    retrieved = {x["document_id"]: x["chunks"] for x in json.loads(run["retrieved_json"])}
    tiny = retrieved[docs[0]["id"]]
    # k=1 retrieval plus the abstract (first chunk) placed first, with no retrieval score.
    assert len(tiny) == 2 and tiny[0]["score"] is None and tiny[0]["chunk_id"].endswith(":0000")
