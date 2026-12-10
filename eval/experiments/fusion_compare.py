"""Post-evaluation: retrieval-only comparison of the combined multi-paper design.

Frozen set (default), 55 answerable questions, vector search throughout:
  A vector (official) · C named + sub-questions (previous) · E combined design (primary) ·
  diagnostics: E without BM25 ("E-noBM25"), E with 8 passages ("E-8").
Held-out set (--heldout file.csv, same columns as eval/questions.csv): arms A and E only.
Calls the local LLM (cached) for sub-queries; nothing else. Design and criteria were
pre-registered in PLAN.md (combined multi-paper retrieval, 9 Dec 17:50).
    python eval/experiments/fusion_compare.py
    python eval/experiments/fusion_compare.py --heldout eval/heldout_multi.csv
"""

import argparse
import csv
import hashlib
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
from papertrail.answer.generate import SYSTEM, format_sources  # noqa: E402
from papertrail.answer.quotes import quote_in  # noqa: E402
from papertrail.config import get_settings  # noqa: E402
from papertrail.ingest.chunk import approx_counter  # noqa: E402
from papertrail.retrieval.named import detect_named_papers  # noqa: E402
from papertrail.retrieval.search import retrieve, retrieve_fused, subqueries_for  # noqa: E402
from papertrail.retrieval.store import close_store  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--heldout", help="CSV of held-out questions (same columns as eval/questions.csv)")
args = ap.parse_args()
sys.stdout.reconfigure(encoding="utf-8")
s = get_settings()
s.retrieval_mode = "vector"

if args.heldout:
    path = Path(args.heldout)
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    with open(path, encoding="utf-8-sig", newline="") as f:
        # the pre-registered held-out test uses the multi-paper questions only
        rows = [r for r in csv.DictReader(f) if r.get("question", "").strip() and r["type"].strip() == "multi"]
    source = {"heldout": str(path), "sha256": sha}
    arms = ["A", "E"]
else:
    lock = vq.check_lock()
    rows = [r for r in vq.load_rows() if r["type"].strip() in ("single", "multi")]
    source = {"frozen_set": "eval/questions.csv", "labels_sha256": lock["sha256"]}
    arms = ["A", "C", "E", "E-noBM25", "E-8"]
print("questions:", len(rows), source)


def score(chunks, ev, want, arxiv):
    hits = [any(quote_in(e, c["text"]) for c in chunks) for e in ev]
    got = {arxiv[c["document_id"]] for c in chunks}
    return {"phrases": sum(hits), "of": len(hits), "all": all(hits), "n_passages": len(chunks),
            "paper_coverage": len(want & got) / len(want), "top_cosine": max(c["score"] for c in chunks)}


prompt_tokens = []
with db.session() as conn:
    ws = next(w["id"] for w in db.list_workspaces(conn) if w["name"] == "eval")
    arxiv = {d["id"]: Path(d["filename"]).stem for d in db.list_documents(conn, ws)}
    results = []
    for r in rows:
        q, ev, want = r["question"].strip(), vq.split_list(r["evidence"]), set(vq.split_list(r["papers"]))
        named = detect_named_papers(conn, q, ws)
        fires = 2 <= len(named) <= 4
        rec = {"id": r["id"], "type": r["type"].strip(), "question": q, "named": [arxiv[d] for d in named]}
        subs = subqueries_for(conn, q, named) if fires else None
        if subs:
            rec["subqueries"] = subs
        for arm in arms:
            s.named_paper_retrieval = s.subquestion_retrieval = s.multi_paper_fusion = False
            if arm == "A" or not fires:
                chunks = retrieve(conn, q, ws, s.top_k)
            elif arm == "C":
                s.subquestion_retrieval = True
                chunks = retrieve(conn, q, ws, s.top_k)
            else:
                k = s.top_k if arm == "E-8" else s.multi_paper_top_k
                chunks = retrieve_fused(conn, q, ws, k, named, subs, use_keyword=arm != "E-noBM25")
            rec[arm] = score(chunks, ev, want, arxiv)
            if arm == "E" and fires:
                user = f"Sources:\n\n{format_sources(chunks)}\n\nQuestion: {q}"
                prompt_tokens.append({"id": r["id"], "approx_tokens": approx_counter(SYSTEM[s.answer_prompt_version] + user),
                                      "chunk_tokens": sum(c.get("token_count") or 0 for c in chunks)})
        s.named_paper_retrieval = s.subquestion_retrieval = s.multi_paper_fusion = False
        results.append(rec)
        print(r["id"], rec["type"], {a: rec[a]["phrases"] for a in arms}, flush=True)
close_store()


def summarize(sel, arm):
    ph, of = sum(x[arm]["phrases"] for x in sel), sum(x[arm]["of"] for x in sel)
    return {"evidence_phrases": f"{ph}/{of}", "questions_all_evidence": f"{sum(x[arm]['all'] for x in sel)}/{len(sel)}",
            "paper_coverage": round(sum(x[arm]["paper_coverage"] for x in sel) / len(sel), 3),
            "below_threshold": sum(x[arm]["top_cosine"] < s.min_relevance for x in sel)}


def n(v):
    return int(v.split("/")[0])


groups = [("all", results)] + [(t, [x for x in results if x["type"] == t]) for t in ("single", "multi")]
summary = {name: {arm: summarize(sel, arm) for arm in arms} for name, sel in groups if sel}
for name, by_arm in summary.items():
    print(f"\n{name}")
    for arm, v in by_arm.items():
        print(f"  {arm:9s}", v)

budget = s.llm_num_ctx - s.llm_max_tokens
longest = max(prompt_tokens, key=lambda x: x["approx_tokens"], default=None)
print(f"\nlongest 12-passage prompt: {longest} (budget {budget} = num_ctx - max output tokens)")
fired = f"{sum(bool(x['named']) and 2 <= len(x['named']) <= 4 for x in results)}/{len(results)}"
print("detector fires on:", fired)

if args.heldout:
    a, e = summary["all"]["A"], summary["all"]["E"]
    met = n(e["evidence_phrases"]) > n(a["evidence_phrases"]) and n(e["questions_all_evidence"]) > n(a["questions_all_evidence"])
else:
    e = summary["multi"]["E"]
    met = (n(e["evidence_phrases"]) >= 20 and n(e["questions_all_evidence"]) >= 4
           and n(summary["single"]["E"]["evidence_phrases"]) >= 19)
print("success criterion met:", met)

name = "post-eval-fusion-heldout" if args.heldout else "post-eval-fusion-retrieval"
out = ROOT / "eval" / "results" / f"{name}-{datetime.now():%Y%m%d-%H%M%S}"
out.mkdir(parents=True)
(out / "results.json").write_text(json.dumps({
    "post_eval": True, "note": "Combined multi-paper retrieval; pre-registered in PLAN.md (9 Dec 17:50).",
    **source, "settings": s.snapshot(), "summary": summary, "detector_fires": fired,
    "prompt_tokens": prompt_tokens, "prompt_budget": budget, "success_criterion_met": met, "rows": results},
    indent=2), encoding="utf-8")
print(f"Saved {out.relative_to(ROOT)}/results.json")
