"""Diagnostic (10 Dec, not pre-registered): can the refusal threshold separate unanswerable from
answerable questions, under vector retrieval and under hybrid + reranker?

For each question, the best cosine among the retrieved passages (what `ask` compares with
min_relevance) is computed for both retrieval setups. No LLM calls. Both question sets have
already been used, so this only diagnoses; it does not choose a threshold.
    python eval/experiments/threshold_check.py
"""

import json
import os
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))
work = ROOT / "eval" / "workdir"
os.environ.update(PAPERTRAIL_DATA_DIR=str(work), PAPERTRAIL_DB_PATH=str(work / "eval.db"),
                  PAPERTRAIL_QDRANT_LOCATION=str(work / "qdrant"))

import validate_questions as vq  # noqa: E402
from papertrail import db  # noqa: E402
from papertrail.config import get_settings  # noqa: E402
from papertrail.retrieval.search import retrieve  # noqa: E402
from papertrail.retrieval.store import close_store  # noqa: E402

SETUPS = {"vector": ("vector", ""), "hybrid+reranker": ("hybrid", "BAAI/bge-reranker-base")}
sys.stdout.reconfigure(encoding="utf-8")
s = get_settings()
s.named_paper_retrieval = s.subquestion_retrieval = s.multi_paper_fusion = False


def load(sheet):
    vq.use_sheet(sheet)
    return [r for r in vq.load_rows() if r["type"].strip() in ("single", "multi", "unanswerable")]


sets = {"old (75-question set)": load(ROOT / "eval" / "questions.csv"),
        "new (questions_v2)": load(ROOT / "eval" / "questions_v2.csv")}

scores = {}
with db.session() as conn:
    ws = next(w["id"] for w in db.list_workspaces(conn) if w["name"] == "eval")
    for set_name, rows in sets.items():
        for setup, (mode, reranker) in SETUPS.items():
            s.retrieval_mode, s.reranker_model = mode, reranker
            scores[(set_name, setup)] = [
                {"id": r["id"].strip(), "unanswerable": r["type"].strip() == "unanswerable",
                 "top": max(c["score"] for c in retrieve(conn, r["question"], ws, s.top_k))} for r in rows]
close_store()
s.retrieval_mode, s.reranker_model = "vector", ""


def summary(items, threshold):
    ans = sorted(x["top"] for x in items if not x["unanswerable"])
    una = sorted(x["top"] for x in items if x["unanswerable"])
    # share of (answerable, unanswerable) pairs where the answerable one scores higher: 0.5 = no separation
    pairs = sum((a > u) + 0.5 * (a == u) for a in ans for u in una) / (len(ans) * len(una))
    return {
        "answerable": {"n": len(ans), "min": round(ans[0], 3), "median": round(ans[len(ans) // 2], 3)},
        "unanswerable": {"n": len(una), "min": round(una[0], 3), "median": round(una[len(una) // 2], 3),
                         "max": round(una[-1], 3)},
        "separation": round(pairs, 3),
        f"refused_at_{threshold}": {"unanswerable": sum(u < threshold for u in una),
                                    "answerable": sum(a < threshold for a in ans)},
        # the cut-off that would refuse every unanswerable question, and what it costs
        "to_refuse_all_unanswerable": {"threshold": round(una[-1] + 0.0001, 4),
                                       "answerable_refused": sum(a <= una[-1] for a in ans)},
    }


out = {}
for (set_name, setup), items in scores.items():
    out[f"{set_name} | {setup}"] = summary(items, s.min_relevance)
    print(f"\n{set_name} | {setup}")
    for k, v in out[f"{set_name} | {setup}"].items():
        print(f"  {k}: {v}")

folder = ROOT / "eval" / "results" / f"diagnostic-threshold-{datetime.now():%Y%m%d-%H%M%S}"
folder.mkdir(parents=True)
(folder / "results.json").write_text(json.dumps({
    "diagnostic": True, "note": "Not pre-registered; both sets already used. Describes, does not choose a threshold.",
    "min_relevance": s.min_relevance, "summary": out,
    "scores": {f"{a} | {b}": v for (a, b), v in scores.items()}}, indent=2), encoding="utf-8")
print(f"\nSaved {folder.relative_to(ROOT)}/results.json")
