"""v2 configuration: reranker, answer prompt v3, evaluation plumbing (PLAN.md, 10 Dec)."""

import csv
import json
import sys
from pathlib import Path

import pymupdf

from papertrail.answer.generate import SYSTEM, SYSTEM_V2, SYSTEM_V3
from papertrail.config import get_settings
from papertrail.retrieval import rerank
from tests.test_documents import upload, workspace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))


class FakeCrossEncoder:
    """Scores a passage by whether it contains the word 'zebra' (the 'truly relevant' one)."""

    def __init__(self):
        self.calls = []

    def predict(self, pairs, show_progress_bar=False):
        self.calls.append(pairs)
        return [1.0 if "zebra" in p else 0.0 for _, p in pairs]


def _pdf(path, title, pages):
    d = pymupdf.open()
    for i, body in enumerate(pages):
        page = d.new_page()
        if i == 0:
            page.insert_text((72, 72), title, fontsize=16)
        page.insert_text((72, 100), body, fontsize=10)
    d.save(path)
    return path


def test_prompt_v3_changes_one_rule_only():
    assert SYSTEM[3] is SYSTEM_V3
    assert "Write 1 to 5 short sentences" in SYSTEM_V2 and "Write 1 to 5" not in SYSTEM_V3
    assert "Answer every part of the question, and include the numbers (sizes, scores, counts)" in SYSTEM_V3
    assert SYSTEM_V3.count("\n") == SYSTEM_V2.count("\n")


def test_reranker_reorders_hybrid_candidates_but_score_stays_cosine(api, tmp_path, monkeypatch):
    s = get_settings()
    fake = FakeCrossEncoder()
    monkeypatch.setattr(rerank, "get_reranker", lambda name: fake)
    ws = workspace(api)
    upload(api, ws, _pdf(tmp_path / "a.pdf", "Paper A",
                         ["memory cost of attention memory cost", "zebra note on memory", "unrelated words here"]))
    q = {"question": "What is the memory cost of attention?", "k": 1}

    s.retrieval_mode = "hybrid"
    try:
        plain = api.post(f"/workspaces/{ws}/search", json=q).json()
        s.reranker_model = "fake-reranker"
        reranked = api.post(f"/workspaces/{ws}/search", json=q).json()
    finally:
        s.retrieval_mode, s.reranker_model = "vector", ""
    assert "zebra" not in plain[0]["text"]
    assert "zebra" in reranked[0]["text"] and reranked[0]["rerank"] == 1.0
    assert 0 <= reranked[0]["score"] <= 1  # still cosine, for the refusal threshold
    assert fake.calls and {q for q, _ in fake.calls[0]} == {q["question"]}  # scored against the question


def test_reranker_is_not_used_in_vector_mode(api, tmp_path, monkeypatch):
    def boom(name):
        raise AssertionError("reranker should not load in vector mode")

    monkeypatch.setattr(rerank, "get_reranker", boom)
    s = get_settings()
    ws = workspace(api)
    upload(api, ws, _pdf(tmp_path / "a.pdf", "Paper A", ["memory cost"]))
    s.reranker_model = "fake-reranker"
    try:
        assert api.post(f"/workspaces/{ws}/search", json={"question": "memory cost"}).status_code == 200
    finally:
        s.reranker_model = ""


def test_reranker_in_fused_retrieval_picks_within_each_paper(api, tmp_path, monkeypatch):
    from papertrail import llm

    s = get_settings()
    fake = FakeCrossEncoder()
    monkeypatch.setattr(rerank, "get_reranker", lambda name: fake)
    monkeypatch.setattr(llm, "complete_json", lambda *a, **kw: (_ for _ in ()).throw(llm.LLMError("off")))
    ws = workspace(api)
    upload(api, ws, _pdf(tmp_path / "a.pdf", "Alphaformer: Windows", ["save memory windows", "zebra alpha"]))
    upload(api, ws, _pdf(tmp_path / "b.pdf", "Betaformer: Hashing", ["save memory hashing", "zebra beta"]))
    s.multi_paper_fusion, s.multi_paper_top_k, s.reranker_model = True, 2, "fake-reranker"
    try:
        hits = api.post(f"/workspaces/{ws}/search",
                        json={"question": "How do Alphaformer and Betaformer save memory?"}).json()
    finally:
        s.multi_paper_fusion, s.multi_paper_top_k, s.reranker_model = False, 12, ""
    assert sorted(h["text"] for h in hits) == ["zebra alpha", "zebra beta"]


def test_settings_files_cover_the_pre_registered_changes():
    def read(name):
        return dict(line.split("=", 1) for line in (ROOT / "eval" / "configs" / name).read_text().splitlines()
                    if line and not line.startswith("#"))

    v1, v2 = read("v1.env"), read("v2.env")
    assert v1["PAPERTRAIL_RETRIEVAL_MODE"] == "vector" and v1["PAPERTRAIL_RERANKER_MODEL"] == ""
    assert v1["PAPERTRAIL_ANSWER_PROMPT_VERSION"] == "2"
    changed = {k for k in v1 if v2.get(k) != v1[k]}
    assert changed == {"PAPERTRAIL_RETRIEVAL_MODE", "PAPERTRAIL_RERANKER_MODEL", "PAPERTRAIL_ANSWER_PROMPT_VERSION",
                       "PAPERTRAIL_MULTI_PAPER_FUSION"}  # fusion: passed its held-out test (10 Dec)
    assert v2["PAPERTRAIL_RERANKER_MODEL"] == "BAAI/bge-reranker-base"
    assert v2["PAPERTRAIL_MULTI_PAPER_FUSION"] == "true"


def test_load_config_file_sets_environment(tmp_path, monkeypatch):
    import run_eval

    f = tmp_path / "x.env"
    f.write_text("# comment\nPAPERTRAIL_TOP_K=5\n\nPAPERTRAIL_RERANKER_MODEL=\n")
    monkeypatch.delenv("PAPERTRAIL_TOP_K", raising=False)
    info = run_eval.load_config_file(f)
    import os

    assert os.environ["PAPERTRAIL_TOP_K"] == "5" and info["values"]["PAPERTRAIL_RERANKER_MODEL"] == ""
    assert len(info["sha256"]) == 64
    monkeypatch.delenv("PAPERTRAIL_TOP_K")
    monkeypatch.delenv("PAPERTRAIL_RERANKER_MODEL")


def test_use_sheet_moves_the_lock_next_to_it(tmp_path):
    import validate_questions as vq

    old = vq.SHEET, vq.LOCK
    try:
        vq.use_sheet(tmp_path / "questions_v2.csv")
        assert vq.LOCK == (tmp_path / "questions_v2.lock").resolve()
    finally:
        vq.SHEET, vq.LOCK = old


def _fake_run(folder: Path, answers: dict, sheet: str) -> Path:
    folder.mkdir(parents=True)
    (folder / "config.json").write_text(json.dumps({"sheet": sheet}))
    recs = []
    for qid, text in answers.items():
        recs.append({"id": qid, "type": "single", "mode": "answer", "question": f"q {qid}", "refused": text is None,
                     "answer": text or "", "citations": [{"n": 1, "page": 2, "paper": "p", "text": "passage"}],
                     "claims": [{"id": "c1", "text": f"claim of {text}", "citations": [1]}] if text else []})
    (folder / "outputs.jsonl").write_text("\n".join(json.dumps(r) for r in recs))
    return folder


def test_blind_pair_round_trip(tmp_path, monkeypatch):
    import blind_pair

    sheet = tmp_path / "qs.csv"
    with open(sheet, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "type", "question", "papers", "expected_answer", "evidence", "evidence_paper",
                    "expected_stances", "notes"])
        for qid in ("Q1", "Q2"):
            w.writerow([qid, "single", f"q {qid}", "1706.03762", f"exp {qid}", "", "", "", ""])
    a = _fake_run(tmp_path / "run_a", {"Q1": "A says one", "Q2": None}, str(sheet))
    b = _fake_run(tmp_path / "run_b", {"Q1": "B says one", "Q2": "B says two"}, str(sheet))
    monkeypatch.setattr(blind_pair, "ROOT", tmp_path)
    (tmp_path / "eval" / "results").mkdir(parents=True)
    blind_pair.export(a, b)
    out = next((tmp_path / "eval" / "results").iterdir())

    with open(out / "label_answers.csv", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 4 and all(r["code"].startswith("a") for r in rows)
    assert "run" not in rows[0] and all("run_a" not in json.dumps(r) for r in rows)  # run hidden
    for r in rows:
        r["correct"] = "yes" if "says one" in r["system_answer"] else "no"
    with open(out / "label_answers.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

    blind_pair.split(out)
    with open(a / "label_answers.csv", encoding="utf-8-sig", newline="") as f:
        got_a = {r["id"]: r["correct"] for r in csv.DictReader(f)}
    with open(b / "label_claims.csv", encoding="utf-8-sig", newline="") as f:
        claims_b = {r["key"] for r in csv.DictReader(f)}
    assert got_a == {"Q1": "yes", "Q2": "no"}
    assert claims_b == {"Q1:c1", "Q2:c1"}
