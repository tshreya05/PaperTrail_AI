"""Post-evaluation: retrieval-only comparison with and without named-paper retrieval.

Four arms on the 55 answerable frozen questions: vector, vector+named, hybrid, hybrid+named.
Also reports what the paper detector finds for each question. No LLM calls. Design and
parameters were pre-registered in PLAN.md (named-paper retrieval, 9 Dec) before this ran.
    python eval/experiments/named_compare.py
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
from papertrail.answer.quotes import quote_in  # noqa: E402
from papertrail.config import get_settings  # noqa: E402
from papertrail.retrieval.named import detect_named_papers  # noqa: E402
from papertrail.retrieval.search import retrieve  # noqa: E402
from papertrail.retrieval.store import close_store  # noqa: E402

ARMS = {"vector": ("vector", False), "vector+named": ("vector", True),
        "hybrid": ("hybrid", False), "hybrid+named": ("hybrid", True)}

sys.stdout.reconfigure(encoding="utf-8")
lock = vq.check_lock()
rows = [r for r in vq.load_rows() if r["type"].strip() in ("single", "multi")]
s = get_settings()

with db.session() as conn:
    ws = next(w["id"] for w in db.list_workspaces(conn) if w["name"] == "eval")
    arxiv = {d["id"]: Path(d["filename"]).stem for d in db.list_documents(conn, ws)}
    results = []
    for r in rows:
        ev, want = vq.split_list(r["evidence"]), set(vq.split_list(r["papers"]))
        named = [arxiv[d] for d in detect_named_papers(conn, r["question"], ws)]
        rec = {"id": r["id"], "type": r["type"], "question": r["question"], "expected_papers": sorted(want),
               "named": named, "fires": 2 <= len(named) <= 4, "named_exact": set(named) == want}
        for arm, (mode, use_named) in ARMS.items():
            s.retrieval_mode, s.named_paper_retrieval = mode, use_named
            chunks = retrieve(conn, r["question"], ws, s.top_k)
            hits = [any(quote_in(e, c["text"]) for c in chunks) for e in ev]
            got = {arxiv[c["document_id"]] for c in chunks}
            rec[arm] = {"phrases": sum(hits), "of": len(hits), "all": all(hits),
                        "paper_coverage": len(want & got) / len(want), "top_cosine": max(c["score"] for c in chunks)}
        results.append(rec)
close_store()
s.retrieval_mode, s.named_paper_retrieval = "vector", False


def summarize(sel, arm):
    ph = sum(x[arm]["phrases"] for x in sel)
    of = sum(x[arm]["of"] for x in sel)
    return {"evidence_phrases": f"{ph}/{of}", "questions_all_evidence": f"{sum(x[arm]['all'] for x in sel)}/{len(sel)}",
            "paper_coverage": round(sum(x[arm]["paper_coverage"] for x in sel) / len(sel), 3),
            "below_threshold": sum(x[arm]["top_cosine"] < s.min_relevance for x in sel)}


groups = [("all answerable", results), ("single", [x for x in results if x["type"] == "single"]),
          ("multi", [x for x in results if x["type"] == "multi"])]
summary, detector = {}, {}
for name, sel in groups:
    summary[name] = {arm: summarize(sel, arm) for arm in ARMS}
    detector[name] = {"fires": f"{sum(x['fires'] for x in sel)}/{len(sel)}",
                      "names_exactly_expected": f"{sum(x['named_exact'] for x in sel)}/{len(sel)}"}
    print(f"\n{name} ({len(sel)} questions) detector: {detector[name]}")
    for arm in ARMS:
        print(f"  {arm:13s}", summary[name][arm])

print("\nDetector per multi-paper question (expected -> named):")
for x in results:
    if x["type"] == "multi" or x["fires"]:
        print(f"  {x['id']} {x['type']:6s} {x['expected_papers']} -> {x['named']}"
              f"  vector {x['vector']['phrases']}/{x['vector']['of']} -> {x['vector+named']['phrases']}"
              f"  hybrid {x['hybrid']['phrases']} -> {x['hybrid+named']['phrases']}")

out = ROOT / "eval" / "results" / f"post-eval-named-retrieval-{datetime.now():%Y%m%d-%H%M%S}"
out.mkdir(parents=True)
(out / "results.json").write_text(json.dumps({
    "post_eval": True,
    "note": "Post-evaluation retrieval comparison; named-paper retrieval pre-registered in PLAN.md (9 Dec).",
    "labels_sha256": lock["sha256"], "settings": s.snapshot(), "summary": summary, "detector": detector,
    "rows": results}, indent=2), encoding="utf-8")
print(f"Saved {out.relative_to(ROOT)}/results.json")
