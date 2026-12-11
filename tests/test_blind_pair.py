import csv
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))

import blind_pair  # noqa: E402
import validate_questions as vq  # noqa: E402

COLS = ["id", "type", "question", "papers", "expected_answer", "evidence", "evidence_paper", "expected_stances", "notes"]
PASSAGE_A = {"n": 1, "paper": "1706.03762", "page": 3, "text": "passage A"}
PASSAGE_B = {"n": 1, "paper": "1706.03762", "page": 4, "text": "passage B"}


@pytest.fixture(autouse=True)
def isolate(tmp_path, monkeypatch):
    """carry() points the validator at the run's sheet and writes under ROOT/eval/results."""
    old = vq.SHEET, vq.LOCK
    monkeypatch.setattr(blind_pair, "ROOT", tmp_path)
    yield
    vq.SHEET, vq.LOCK = old


def write_sheet(path: Path) -> Path:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLS)
        for qid, kind in [("Q1", "single"), ("Q2", "single"), ("Q3", "multi"), ("U1", "unanswerable")]:
            w.writerow([qid, kind, f"q {qid}", "1706.03762", f"exp {qid}", "", "", "", ""])
    return path


def record(qid: str, kind: str, answer: str | None, claim: str | None = None, passage: dict | None = None) -> dict:
    claims = [{"id": "c1", "text": claim, "citations": [1]}] if claim else []
    return {"id": qid, "type": kind, "mode": "answer", "question": f"q {qid}", "refused": answer is None,
            "answer": answer or "", "citations": [passage] if passage else [], "claims": claims}


def write_run(folder: Path, sheet: Path, records: list[dict]) -> Path:
    folder.mkdir(parents=True)
    (folder / "config.json").write_text(json.dumps({"sheet": str(sheet)}))
    (folder / "outputs.jsonl").write_text("\n".join(json.dumps(r) for r in records), encoding="utf-8")
    return folder


def read(path: Path, key: str) -> dict:
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {r[key]: r for r in csv.DictReader(f)}


def test_carry_reuses_only_exact_matches_and_split_merges(tmp_path):
    sheet = write_sheet(tmp_path / "qs.csv")
    old = write_run(tmp_path / "old", sheet, [
        record("Q1", "single", "Alpha.", "Alpha holds.", PASSAGE_A),
        record("Q2", "single", "Beta.", "Beta holds.", PASSAGE_A),
        record("Q3", "multi", None),
        record("U1", "unanswerable", None),
    ])
    # the old run's labels, in the format split() writes and metrics.py reads
    refused = "(refused: the system said the papers do not answer this)"
    with open(old / "label_answers.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "question", "expected_answer", "system_answer", "correct", "notes"])
        w.writerows([["Q1", "", "", "Alpha.", "yes", ""], ["Q2", "", "", "Beta.", "partial", ""],
                     ["Q3", "", "", refused, "no", ""]])
    passages_a = "[p3 1706.03762] passage A"
    with open(old / "label_claims.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["key", "question", "claim", "cited_passages", "supported", "notes"])
        w.writerows([["Q1:c1", "", "Alpha holds.", passages_a, "yes", ""],
                     ["Q2:c1", "", "Beta holds.", passages_a, "no", ""]])

    new = write_run(tmp_path / "new", sheet, [
        record("Q1", "single", "Alpha.", "Alpha holds.", PASSAGE_A),   # identical answer and claim -> carried
        record("Q2", "single", "Beta!", "Beta holds.", PASSAGE_B),     # answer differs; same claim, other passage -> fresh
        record("Q3", "multi", None),                                   # identical refusal -> carried
        record("U1", "unanswerable", "Made up."),                      # unanswerable: scored automatically, not on the sheet
    ])

    blind_pair.carry(new, [old])
    folder = next((tmp_path / "eval" / "results").glob("blind-labels-*"))
    key = json.loads((folder / "KEY-do-not-open-before-labelling.json").read_text(encoding="utf-8"))
    assert sorted(a["id"] for a in key["carried_answers"]) == ["Q1", "Q3"]
    assert [c["key"] for c in key["carried_claims"]] == ["Q1:c1"]

    answers = read(folder / "label_answers.csv", "code")
    claims = read(folder / "label_claims.csv", "code")
    assert [a["system_answer"] for a in answers.values()] == ["Beta!"]
    assert [c["cited_passages"] for c in claims.values()] == ["[p4 1706.03762] passage B"]
    assert "id" not in next(iter(answers.values())) and "key" not in next(iter(claims.values()))  # rows are coded

    # label the remaining rows, then split: carried and new labels land together in the run
    for name, col, value in [("label_answers", "correct", "no"), ("label_claims", "supported", "yes")]:
        rows = list(read(folder / f"{name}.csv", "code").values())
        for r in rows:
            r[col] = value
        with open(folder / f"{name}_labelled.csv", "w", newline="", encoding="utf-8-sig") as f:
            w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
            w.writeheader()
            w.writerows(rows)
    blind_pair.split(folder)

    run_answers = read(new / "label_answers.csv", "id")
    run_claims = read(new / "label_claims.csv", "key")
    assert {k: v["correct"] for k, v in run_answers.items()} == {"Q1": "yes", "Q2": "no", "Q3": "no"}
    assert {k: v["supported"] for k, v in run_claims.items()} == {"Q1:c1": "yes", "Q2:c1": "yes"}
    assert run_answers["Q1"]["notes"].startswith("carried")
