"""Post-evaluation: retrieval-only comparison of per-paper sub-questions.

Arms on the 55 answerable frozen questions (vector search throughout):
  A vector · B vector+named · C vector+named+sub-questions (primary) ·
  D sub-questions with the expected papers from the label sheet (multi only; diagnostic ceiling).
Also: within-paper rank of each multi-paper evidence passage for D's queries vs the question
as asked. Calls the local LLM (cached) to write the sub-queries; nothing else.
Design, prompt and success criterion were pre-registered in PLAN.md (9 Dec 17:41).
    python eval/experiments/subq_compare.py
"""

import json
import os
import sys
import time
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
from papertrail.retrieval.embed import get_embedder  # noqa: E402
from papertrail.retrieval.named import detect_named_papers  # noqa: E402
from papertrail.retrieval.search import _search, retrieve, retrieve_named  # noqa: E402
from papertrail.retrieval.store import close_store  # noqa: E402
from papertrail.retrieval.subquestions import write_subqueries  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
lock = vq.check_lock()
rows = [r for r in vq.load_rows() if r["type"].strip() in ("single", "multi")]
s = get_settings()
s.retrieval_mode = "vector"


def score(chunks, ev, want, arxiv):
    hits = [any(quote_in(e, c["text"]) for c in chunks) for e in ev]
    got = {arxiv[c["document_id"]] for c in chunks}
    return {"phrases": sum(hits), "of": len(hits), "all": all(hits),
            "paper_coverage": len(want & got) / len(want), "top_cosine": max(c["score"] for c in chunks)}


def rank_in_paper(conn, ws, query, phrase, doc_id):
    chunks = _search(conn, get_embedder().embed_query(query), ws, 200, doc_id)
    return next((i + 1 for i, c in enumerate(chunks) if quote_in(phrase, c["text"])), None)


timings = []
with db.session() as conn:
    ws = next(w["id"] for w in db.list_workspaces(conn) if w["name"] == "eval")
    docs = db.list_documents(conn, ws)
    arxiv = {d["id"]: Path(d["filename"]).stem for d in docs}
    docmap = {v: k for k, v in arxiv.items()}
    title = {d["id"]: d["title"] for d in docs}
    results = []
    for r in rows:
        q, ev, want = r["question"], vq.split_list(r["evidence"]), set(vq.split_list(r["papers"]))
        named = detect_named_papers(conn, q, ws)
        rec = {"id": r["id"], "type": r["type"], "question": q, "named": [arxiv[d] for d in named]}
        for arm, (use_named, use_subq) in {"A": (False, False), "B": (True, False), "C": (True, True)}.items():
            s.named_paper_retrieval, s.subquestion_retrieval = use_named, use_subq
            started = time.perf_counter()
            chunks = retrieve(conn, q, ws, s.top_k)
            if arm == "C" and 2 <= len(named) <= 4:
                timings.append(time.perf_counter() - started)
            rec[arm] = score(chunks, ev, want, arxiv)
        s.named_paper_retrieval = s.subquestion_retrieval = False
        if 2 <= len(named) <= 4:
            rec["C_queries"] = write_subqueries(q, [title[d] for d in named])  # cached by now
        if r["type"] == "multi":
            expected = [docmap[p] for p in vq.split_list(r["papers"])]
            queries = write_subqueries(q, [title[d] for d in expected])
            rec["D_queries"] = dict(zip(vq.split_list(r["papers"]), queries))
            rec["D"] = score(retrieve_named(conn, q, ws, s.top_k, expected, queries), ev, want, arxiv)
            sub_of = dict(zip(expected, queries))
            rec["ranks"] = [{"paper": p, "as_asked": rank_in_paper(conn, ws, q, e, docmap[p]),
                             "subquery": rank_in_paper(conn, ws, sub_of[docmap[p]], e, docmap[p])}
                            for e, p in zip(ev, vq.split_list(r["evidence_paper"]))]
        results.append(rec)
        print(r["id"], r["type"], {a: rec[a]["phrases"] for a in "ABCD" if a in rec}, flush=True)
close_store()


def summarize(sel, arm):
    sel = [x for x in sel if arm in x]
    ph, of = sum(x[arm]["phrases"] for x in sel), sum(x[arm]["of"] for x in sel)
    return {"evidence_phrases": f"{ph}/{of}", "questions_all_evidence": f"{sum(x[arm]['all'] for x in sel)}/{len(sel)}",
            "paper_coverage": round(sum(x[arm]["paper_coverage"] for x in sel) / len(sel), 3),
            "below_threshold": sum(x[arm]["top_cosine"] < s.min_relevance for x in sel)}


multi = [x for x in results if x["type"] == "multi"]
summary = {name: {arm: summarize(sel, arm) for arm in "ABCD" if any(arm in x for x in sel)}
           for name, sel in [("all answerable", results), ("single", [x for x in results if x["type"] == "single"]),
                             ("multi", multi)]}
ranks = [rk for x in multi for rk in x["ranks"]]
top4 = {k: f"{sum(1 for rk in ranks if rk[k] and rk[k] <= 4)}/{len(ranks)}" for k in ("as_asked", "subquery")}
both4 = {k: f"{sum(all(rk[k] and rk[k] <= 4 for rk in x['ranks']) for x in multi)}/{len(multi)}"
         for k in ("as_asked", "subquery")}
c = summary["multi"]["C"]
met = (int(c["evidence_phrases"].split("/")[0]) >= 20 and int(c["questions_all_evidence"].split("/")[0]) >= 4
       and int(summary["single"]["C"]["evidence_phrases"].split("/")[0]) >= 19)
for name, arms in summary.items():
    print(f"\n{name}")
    for arm, v in arms.items():
        print(f"  {arm}", v)
print(f"\nwithin-paper top 4: {top4}; questions with both in top 4: {both4}")
print(f"decomposition time (s, arm C, incl. cache hits on reruns): {[round(t, 1) for t in timings]}")
print(f"success criterion met: {met}")

out = ROOT / "eval" / "results" / f"post-eval-subq-retrieval-{datetime.now():%Y%m%d-%H%M%S}"
out.mkdir(parents=True)
(out / "results.json").write_text(json.dumps({
    "post_eval": True, "note": "Post-evaluation retrieval comparison; per-paper sub-questions pre-registered in PLAN.md (9 Dec 17:41).",
    "labels_sha256": lock["sha256"], "settings": s.snapshot(), "summary": summary,
    "within_paper_top4": top4, "both_in_top4": both4, "decomposition_seconds": timings,
    "success_criterion_met": met, "rows": results}, indent=2), encoding="utf-8")
print(f"Saved {out.relative_to(ROOT)}/results.json")
