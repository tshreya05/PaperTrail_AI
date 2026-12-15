"""Diagnostic (15 Dec): where do v1's misses on questions_v3 come from? No LLM calls.

Re-runs v1's vector retrieval for the answerable questions, checks it reproduces the saved run's
passages, finds each evidence phrase's rank (top 8, down to 30), and puts every v1 miss in one
group: A1/A2 not retrieved, B below the threshold, C the model. Reading rule: PLAN.md, 15 Dec.
    python eval/experiments/miss_sources.py
"""

import csv
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))
RUN = ROOT / "eval/results/v1-on-v3set-20261214-102316"
work = ROOT / "eval" / "workdir"
for line in (ROOT / "eval/configs/v1.env").read_text(encoding="utf-8").splitlines():
    if line.strip() and not line.startswith("#"):
        k, _, v = line.partition("=")
        os.environ[k.strip()] = v.strip()
os.environ.update(PAPERTRAIL_DATA_DIR=str(work), PAPERTRAIL_DB_PATH=str(work / "eval.db"),
                  PAPERTRAIL_QDRANT_LOCATION=str(work / "qdrant"))

import validate_questions as vq  # noqa: E402
from papertrail import db  # noqa: E402
from papertrail.answer.quotes import quote_in  # noqa: E402
from papertrail.config import get_settings  # noqa: E402
from papertrail.retrieval.search import retrieve  # noqa: E402
from papertrail.retrieval.store import close_store  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
vq.use_sheet(ROOT / "eval/questions_v3.csv")
lock = vq.check_lock()
rows = [r for r in vq.load_rows() if r["type"].strip() in ("single", "multi")]
saved = {d["id"]: d for d in (json.loads(x) for x in (RUN / "outputs.jsonl").read_text(encoding="utf-8").splitlines() if x.strip())}
labels = {r["id"]: r["correct"] for r in csv.DictReader(open(RUN / "label_answers.csv", encoding="utf-8-sig"))}
s = get_settings()
assert s.retrieval_mode == "vector" and s.top_k == 8 and abs(s.min_relevance - 0.61) < 1e-9

DEEP = 30
results, mismatched = [], []
with db.session() as conn:
    ws = next(w["id"] for w in db.list_workspaces(conn) if w["name"] == "eval")
    arxiv = {d["id"]: Path(d["filename"]).stem for d in db.list_documents(conn, ws)}
    doc_of = {v: k for k, v in arxiv.items()}
    for r in rows:
        deep = retrieve(conn, r["question"], ws, DEEP)
        top8 = retrieve(conn, r["question"], ws, s.top_k)
        if [c["id"] for c in top8] != [x["chunk_id"] for x in saved[r["id"]]["retrieved"]]:
            mismatched.append(r["id"])
        ev, ev_paper = vq.split_list(r["evidence"]), vq.split_list(r["evidence_paper"])
        phrases = []
        for i, e in enumerate(ev):
            rank = next((n for n, c in enumerate(deep, 1) if quote_in(e, c["text"])), None)
            paper = ev_paper[i] if i < len(ev_paper) else (ev_paper[0] if ev_paper else None)
            texts = [t for (t,) in conn.execute("SELECT text FROM chunks WHERE document_id = ?", (doc_of.get(paper),))]
            phrases.append({"phrase": e[:80], "paper": paper, "rank": rank,
                            "matchable": any(quote_in(e, t) for t in texts)})
        top = max(c["score"] for c in top8)
        out = saved[r["id"]]
        label = labels[r["id"]]
        outcome = "correct" if label == "yes" else "partial" if label == "partial" else (
            "refused" if out["refused"] else "wrong")
        if outcome == "correct":
            group = "-"
        elif not all(p["rank"] and p["rank"] <= s.top_k for p in phrases):
            if any(not p["matchable"] for p in phrases if not (p["rank"] and p["rank"] <= s.top_k)):
                group = "unmatchable"
            elif all(p["rank"] for p in phrases):
                group = "A1"
            else:
                group = "A2"
        elif top < s.min_relevance:
            group = "B"
        else:
            group = "C"
        results.append({"id": r["id"], "type": r["type"], "outcome": outcome, "group": group,
                        "refusal_reason": out.get("refusal_reason"), "top_cosine": round(top, 3), "phrases": phrases})
close_store()

print(f"retrieval reproduces the saved run: {28 - len(mismatched)}/{len(rows)}" + (f"  mismatched {mismatched}" if mismatched else ""))
print(f"\n{'id':4} {'type':6} {'outcome':8} {'group':11} {'top':5}  evidence ranks (None = not in top {DEEP})")
for x in results:
    ranks = ", ".join(f"{p['rank']}{'' if p['matchable'] else '?'}" for p in x["phrases"])
    print(f"{x['id']:4} {x['type']:6} {x['outcome']:8} {x['group']:11} {x['top_cosine']:.3f}  {ranks}")
misses = [x for x in results if x["outcome"] != "correct"]
groups = {g: [x["id"] for x in misses if x["group"] == g] for g in ("A1", "A2", "B", "C", "unmatchable")}
print(f"\n{len(misses)} misses:")
for g, ids in groups.items():
    print(f"  {g:11} {len(ids):2}  {' '.join(ids)}")
all_in8 = sum(all(p["rank"] and p["rank"] <= 8 for p in x["phrases"]) for x in results)
k_hits = {k: sum(all(p["rank"] and p["rank"] <= k for p in x["phrases"]) for x in results) for k in (8, 12, 16, 20, 30)}
print(f"\nquestions with all evidence within top k: {k_hits}")

out = ROOT / "eval" / "results" / "diagnostic-miss-sources-20261215"
out.mkdir(parents=True, exist_ok=True)
(out / "results.json").write_text(json.dumps({
    "diagnostic": True, "note": "Where v1's misses on questions_v3 come from; reading rule in PLAN.md (15 Dec).",
    "run": RUN.name, "sheet_sha256": lock["sha256"], "reproduced": len(rows) - len(mismatched), "mismatched": mismatched,
    "groups": groups, "all_evidence_within_k": k_hits, "rows": results}, indent=2), encoding="utf-8")
print(f"Saved {out.relative_to(ROOT)}/results.json")
