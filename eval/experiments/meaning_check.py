"""Diagnostic (11 Dec, not pre-registered): would a meaning-based answer check catch wrong answers?

After an answer is drafted, the model is asked once more whether the cited passages answer
*this* question and whether the answer states what they say. A "does_not_answer" verdict would
turn the answer into a refusal.

Fixed before running:
- Input: the question, the drafted answer, and the full text of the passages it cites.
- Answers: every answer actually given (not refused) in the three runs on eval/questions_v2.csv,
  scored against their blind labels; answers to unanswerable questions count as wrong.
  Identical (question, answer) pairs are checked once.
- Worth pre-registering if it flags at least half of the wrong answers while flagging at most
  20% of the fully correct ones.
These answers were already used, so this only says whether the idea is worth a proper test.
    python eval/experiments/meaning_check.py [--limit N]
"""

import argparse
import csv
import json
import os
import sys
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
work = ROOT / "eval" / "workdir"
os.environ.update(PAPERTRAIL_DATA_DIR=str(work), PAPERTRAIL_DB_PATH=str(work / "eval.db"),
                  PAPERTRAIL_QDRANT_LOCATION=str(work / "qdrant"))

from papertrail import llm  # noqa: E402

SYSTEM = """You check answers about research papers before they are shown to a reader.
You get a question, a draft answer, and the source passages the answer cites.
Reply "answers" only if BOTH hold:
1. The passages contain information that answers this exact question.
2. The draft answer states that information, without adding claims the passages do not make.
Reply "does_not_answer" if the passages are about a related but different point (a different
quantity, metric, model, method or setting than the one asked about), or if the draft answer
says something the passages do not support."""


class Verdict(BaseModel):
    verdict: Literal["answers", "does_not_answer"]


def user_prompt(question: str, answer: str, passages: list[dict]) -> str:
    src = "\n\n".join(f"[{c['n']}] ({c['paper']}, p. {c['page']})\n{c['text']}" for c in passages)
    return f"Question: {question}\n\nDraft answer: {answer}\n\nCited passages:\n{src}"


RUNS = {"v1": "v1-on-v2set-20261210-121543", "hybrid+reranker": "diag-hybrid-rerank-on-v2set-20261211-092031",
        "v2": "v2-on-v2set-20261210-135914"}
TARGET_WRONG, MAX_CORRECT = 0.5, 0.2


def load_answers() -> list[dict]:
    items = {}
    for run, folder in RUNS.items():
        d = ROOT / "eval" / "results" / folder
        with open(d / "label_answers.csv", encoding="utf-8-sig", newline="") as f:
            labels = {r["id"]: r["correct"].strip().lower() for r in csv.DictReader(f)}
        for line in (d / "outputs.jsonl").read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            if r["mode"] != "answer" or r["refused"]:
                continue
            label = "no" if r["type"] == "unanswerable" else labels.get(r["id"])
            cited = sorted({n for s in r["sentences"] for n in s["citations"]})
            passages = [c for c in r["citations"] if c["n"] in cited] or r["citations"]
            k = (r["id"], r["answer"])
            if k in items:
                items[k]["runs"].append(run)
                continue
            items[k] = {"id": r["id"], "runs": [run], "label": label, "question": r["question"],
                        "answer": r["answer"], "passages": passages}
    return list(items.values())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, help="check only the first N answers (smoke test)")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    items = load_answers()[: args.limit]
    print(f"{len(items)} distinct answers to check", flush=True)
    for i, x in enumerate(items, 1):
        t = time.time()
        try:
            x["verdict"] = llm.complete_json(SYSTEM, user_prompt(x["question"], x["answer"], x["passages"]),
                                             Verdict).verdict
        except llm.LLMError as e:
            x["verdict"] = f"error: {e}"
        x["seconds"] = round(time.time() - t, 1)
        print(f"[{i}/{len(items)}] {x['id']} {'/'.join(x['runs']):28s} label={x['label']:8s} "
              f"{x['verdict']}  {x['seconds']}s", flush=True)

    flagged = lambda lab: sum(x["verdict"] == "does_not_answer" for x in items if x["label"] == lab)
    count = lambda lab: sum(x["label"] == lab for x in items)
    summary = {lab: {"flagged": flagged(lab), "of": count(lab)} for lab in ("no", "partial", "yes")}
    w, c = summary["no"], summary["yes"]
    worth = w["of"] and c["of"] and w["flagged"] / w["of"] >= TARGET_WRONG and c["flagged"] / c["of"] <= MAX_CORRECT
    print(f"\nWrong answers flagged:   {w['flagged']}/{w['of']}")
    print(f"Partly correct flagged:  {summary['partial']['flagged']}/{summary['partial']['of']}")
    print(f"Correct answers flagged: {c['flagged']}/{c['of']}")
    print(f"Worth pre-registering (>= {TARGET_WRONG:.0%} wrong caught, <= {MAX_CORRECT:.0%} correct flagged): "
          f"{'yes' if worth else 'no'}")
    if args.limit:
        return
    folder = ROOT / "eval" / "results" / "diagnostic-meaning-check-20261211"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "results.json").write_text(json.dumps({
        "diagnostic": True, "rule": __doc__, "system_prompt": SYSTEM, "summary": summary, "worth": bool(worth),
        "rows": [{k: v for k, v in x.items() if k != "passages"} for x in items]}, indent=2), encoding="utf-8")
    print(f"Saved {folder.relative_to(ROOT)}/results.json")


if __name__ == "__main__":
    main()
