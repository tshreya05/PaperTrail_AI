import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))

import compare_runs  # noqa: E402
import pytest  # noqa: E402
import validate_questions as vq  # noqa: E402


@pytest.fixture(autouse=True)
def restore_sheet():
    """compare() points the validator at the runs' sheet; put the default back afterwards."""
    old = vq.SHEET, vq.LOCK
    yield
    vq.SHEET, vq.LOCK = old

SHEET_ROWS = [
    ("Q1", "single", "the answer is alpha"),
    ("Q2", "single", "the answer is beta"),
    ("Q3", "multi", "gamma here | delta here"),
    ("U1", "unanswerable", ""),
]


def write_sheet(path: Path) -> Path:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "type", "question", "papers", "expected_answer", "evidence", "evidence_paper",
                    "expected_stances", "notes"])
        for qid, kind, ev in SHEET_ROWS:
            w.writerow([qid, kind, f"q {qid}", "1706.03762", "exp", ev, "1706.03762" if ev else "", "", ""])
    return path


def fake_run(folder: Path, sheet: Path, refused: dict, labels: dict, latency: int) -> Path:
    folder.mkdir(parents=True)
    (folder / "config.json").write_text(json.dumps({
        "sheet": str(sheet), "lock": {"sha256": "abc123def456"}, "settings": {"llm_model": "m"}}))
    recs = []
    for qid, kind, ev in SHEET_ROWS:
        recs.append({"id": qid, "type": kind, "mode": "answer", "question": f"q {qid}", "refused": refused[qid],
                     "answer": "" if refused[qid] else "an answer", "citations": [], "claims": [],
                     "retrieved": [{"text": ev.split(" | ")[0]}], "latency_ms": latency})
    (folder / "outputs.jsonl").write_text("\n".join(json.dumps(r) for r in recs))
    with open(folder / "label_answers.csv", "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f)
        w.writerow(["id", "question", "expected_answer", "system_answer", "correct", "notes"])
        for qid, lab in labels.items():
            w.writerow([qid, "", "", "", lab, ""])
    return folder


def test_compare_counts_criterion_and_pairs(tmp_path):
    sheet = write_sheet(tmp_path / "qs.csv")
    v1 = fake_run(tmp_path / "v1", sheet, {"Q1": False, "Q2": True, "Q3": False, "U1": True},
                  {"Q1": "yes", "Q2": "no", "Q3": "partial"}, 100_000)
    v2 = fake_run(tmp_path / "v2", sheet, {"Q1": False, "Q2": False, "Q3": False, "U1": True},
                  {"Q1": "yes", "Q2": "yes", "Q3": "no"}, 160_000)
    res = compare_runs.compare(v1, v2)

    c1, c2 = res["counts"]["v1"], res["counts"]["v2"]
    assert (c1["correct"], c1["false_refusals"], c1["wrong_not_refused"]) == (1, 1, 0)  # Q2's refusal: wrong, not "given"
    assert (c2["correct"], c2["false_refusals"], c2["wrong_not_refused"]) == (2, 0, 1)
    assert c2["unanswerable_answered"] == 0 and c2["median_seconds_per_question"] == 160
    assert res["criterion"] == {"a_more_correct": True, "b_wrong_given_at_most_plus_2": True,
                                "c_no_more_unanswerable_answered": True, "met": True}
    p = res["paired"]
    assert (p["better"], p["same"], p["worse"]) == (1, 1, 1)
    assert res["complete"] is True
    md = compare_runs.to_markdown(res)
    assert "**2/3**" in md and "Met: yes" in md and "| Q2 | single | no (refused) | yes | better |" in md


def test_criterion_fails_when_unanswerable_answered_more():
    c1 = {"correct": 5, "wrong_not_refused": 1, "unanswerable_answered": 0}
    c2 = {"correct": 9, "wrong_not_refused": 2, "unanswerable_answered": 1}
    assert compare_runs.criterion(c1, c2)["met"] is False


def test_incomplete_labels_are_flagged(tmp_path):
    sheet = write_sheet(tmp_path / "qs.csv")
    refused = {"Q1": False, "Q2": False, "Q3": False, "U1": True}
    v1 = fake_run(tmp_path / "v1", sheet, refused, {"Q1": "yes"}, 1000)
    v2 = fake_run(tmp_path / "v2", sheet, refused, {"Q1": "yes", "Q2": "yes", "Q3": "yes"}, 1000)
    res = compare_runs.compare(v1, v2)
    assert res["complete"] is False and res["paired"]["unlabelled"] == 2
    assert "Labels incomplete" in compare_runs.to_markdown(res)
