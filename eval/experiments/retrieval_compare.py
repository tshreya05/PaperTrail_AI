"""Day 20 (post-evaluation): retrieval-only comparison, vector vs hybrid, on the frozen set.

Uses the evaluation work folder (eval/workdir, all 25 papers indexed). No LLM calls.
Design and parameters were pre-registered in PLAN.md before this script was run.
    python eval/experiments/retrieval_compare.py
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
from papertrail.retrieval.search import retrieve  # noqa: E402
from papertrail.retrieval.store import close_store  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
lock = vq.check_lock()
rows = [r for r in vq.load_rows() if r["type"].strip() in ("single", "multi")]
official = {json.loads(x)["id"]: json.loads(x) for x in
            (ROOT / "eval/results/eval-20261127-090733/outputs.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()}
s = get_settings()

with db.session() as conn:
    ws = next(w["id"] for w in db.list_workspaces(conn) if w["name"] == "eval")
    arxiv = {d["id"]: Path(d["filename"]).stem for d in db.list_documents(conn, ws)}
    results = []
    for r in rows:
        ev, want = vq.split_list(r["evidence"]), set(vq.split_list(r["papers"]))
        rec = {"id": r["id"], "type": r["type"], "refused_in_official": official[r["id"]]["refused"]}
        for mode in ("vector", "hybrid"):
            s.retrieval_mode = mode
            chunks = retrieve(conn, r["question"], ws, s.top_k)
            hits = [any(quote_in(e, c["text"]) for c in chunks) for e in ev]
            got = {arxiv[c["document_id"]] for c in chunks}
            rec[mode] = {"phrases": sum(hits), "of": len(hits), "all": all(hits),
                         "paper_coverage": len(want & got) / len(want),
                         "top_cosine": max(c["score"] for c in chunks)}
        results.append(rec)
close_store()
s.retrieval_mode = "vector"


def summarize(sel, mode):
    ph = sum(x[mode]["phrases"] for x in sel)
    of = sum(x[mode]["of"] for x in sel)
    return {"evidence_phrases": f"{ph}/{of}", "questions_all_evidence": f"{sum(x[mode]['all'] for x in sel)}/{len(sel)}",
            "paper_coverage": round(sum(x[mode]["paper_coverage"] for x in sel) / len(sel), 3),
            "below_threshold": sum(x[mode]["top_cosine"] < s.min_relevance for x in sel)}


summary = {}
for name, sel in [("all answerable", results), ("single", [x for x in results if x["type"] == "single"]),
                  ("multi", [x for x in results if x["type"] == "multi"]),
                  ("refused in official run", [x for x in results if x["refused_in_official"]])]:
    summary[name] = {"vector": summarize(sel, "vector"), "hybrid": summarize(sel, "hybrid")}
    print(f"\n{name} ({len(sel)} questions)")
    for mode in ("vector", "hybrid"):
        print(f"  {mode:7s}", summary[name][mode])

lost = [x["id"] for x in results if x["vector"]["phrases"] > x["hybrid"]["phrases"]]
gained = [x["id"] for x in results if x["hybrid"]["phrases"] > x["vector"]["phrases"]]
print(f"\nquestions with more evidence under hybrid: {gained}\nquestions with less evidence under hybrid: {lost}")

out = ROOT / "eval" / "results" / f"post-eval-retrieval-{datetime.now():%Y%m%d-%H%M%S}"
out.mkdir(parents=True)
(out / "results.json").write_text(json.dumps({
    "post_eval": True, "note": "Post-evaluation retrieval comparison; design pre-registered in PLAN.md (Day 20).",
    "labels_sha256": lock["sha256"], "settings": s.snapshot(), "summary": summary, "gained": gained, "lost": lost,
    "rows": results}, indent=2), encoding="utf-8")
print(f"Saved {out.relative_to(ROOT)}/results.json")
