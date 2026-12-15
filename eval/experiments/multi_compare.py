"""Step 1 of the per-paper search experiment with bge-m3 (PLAN.md, pre-registration 15 Dec).

Search only, no answers: arms A (vector, the default), N (named_paper_retrieval), F
(multi_paper_fusion: needs the local LLM for sub-queries, cached) and the diagnostic A-12 (vector
with 12 passages whenever the detector names 2-4 papers), on the answerable questions of
questions_v3 and questions_v4, with v1-m3.env and the bge-m3 index eval/workdir-m3.
    python eval/experiments/multi_compare.py
"""

import json
import os
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))
work = ROOT / "eval" / "workdir-m3"
for line in (ROOT / "eval/configs/v1-m3.env").read_text(encoding="utf-8").splitlines():
    if line.strip() and not line.startswith("#"):
        k, _, v = line.partition("=")
        os.environ[k.strip()] = v.strip()
os.environ.update(PAPERTRAIL_DATA_DIR=str(work), PAPERTRAIL_DB_PATH=str(work / "eval.db"),
                  PAPERTRAIL_QDRANT_LOCATION=str(work / "qdrant"))

import validate_questions as vq  # noqa: E402
from papertrail import db  # noqa: E402
from papertrail.answer.quotes import quote_in  # noqa: E402
from papertrail.config import get_settings  # noqa: E402
from papertrail.retrieval.named import detect_named_papers  # noqa: E402
from papertrail.retrieval.search import MAX_NAMED_PAPERS, retrieve  # noqa: E402
from papertrail.retrieval.store import close_store  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
SHEETS = ["questions_v3.csv", "questions_v4.csv"]
ARMS = {  # setting switched on for each arm; A-12 is handled below
    "A": {},
    "N": {"PAPERTRAIL_NAMED_PAPER_RETRIEVAL": "true"},
    "F": {"PAPERTRAIL_MULTI_PAPER_FUSION": "true"},
    "A-12": {},
}
TOGGLES = ["PAPERTRAIL_NAMED_PAPER_RETRIEVAL", "PAPERTRAIL_MULTI_PAPER_FUSION", "PAPERTRAIL_SUBQUESTION_RETRIEVAL"]


def use_arm(arm: str):
    for t in TOGGLES:
        os.environ[t] = "false"
    os.environ.update(ARMS[arm])
    get_settings.cache_clear()
    s = get_settings()
    assert s.embedding_model == "BAAI/bge-m3" and s.retrieval_mode == "vector" and s.top_k == 8
    assert s.multi_paper_top_k == 12 and s.min_relevance == 0.42
    return s


questions, locks = [], {}
for sheet in SHEETS:
    vq.use_sheet(ROOT / "eval" / sheet)
    locks[sheet] = vq.check_lock()["sha256"]
    for r in vq.load_rows():
        if r["type"].strip() in ("single", "multi"):
            questions.append({**r, "sheet": sheet.removeprefix("questions_").removesuffix(".csv")})

rows = {}
with db.session() as conn:
    ws = next(w["id"] for w in db.list_workspaces(conn) if w["name"] == "eval")
    arxiv = {d["id"]: Path(d["filename"]).stem for d in db.list_documents(conn, ws)}
    use_arm("A")
    named = {}
    for q in questions:
        key = f'{q["sheet"]}:{q["id"]}'
        named[key] = sorted(arxiv[d] for d in detect_named_papers(conn, q["question"], ws))
    for arm in ARMS:
        s = use_arm(arm)
        print(f"arm {arm} ...", flush=True)
        for q in questions:
            key = f'{q["sheet"]}:{q["id"]}'
            fires = 2 <= len(named[key]) <= MAX_NAMED_PAPERS
            k = 12 if arm == "A-12" and fires else s.top_k
            got = retrieve(conn, q["question"], ws, k)
            ev = vq.split_list(q["evidence"])
            found = [any(quote_in(e, c["text"]) for c in got) for e in ev]
            rows.setdefault(key, {"type": q["type"].strip(), "expected_papers": sorted(vq.split_list(q["evidence_paper"])),
                                  "named": named[key], "fires": fires, "arms": {}})
            rows[key]["arms"][arm] = {"found": sum(found), "of": len(ev), "all": all(found), "passages": len(got),
                                      "top": round(max((c["score"] for c in got), default=0.0), 3)}
close_store()

summary = {}
for arm in ARMS:
    t = {}
    for typ in ("multi", "single"):
        sel = [r["arms"][arm] for r in rows.values() if r["type"] == typ]
        t[typ] = {"questions": len(sel), "all_evidence": sum(x["all"] for x in sel),
                  "phrases": sum(x["found"] for x in sel), "of": sum(x["of"] for x in sel)}
    summary[arm] = t
det = {typ: Counter() for typ in ("multi", "single")}
for r in rows.values():
    det[r["type"]]["fires"] += r["fires"]
    det[r["type"]]["exact"] += r["fires"] and r["named"] == r["expected_papers"]
    det[r["type"]]["n"] += 1

print("\narm   multi all-evidence  multi phrases  single all-evidence  single phrases")
for arm, t in summary.items():
    m, s1 = t["multi"], t["single"]
    print(f"{arm:5} {m['all_evidence']:>3}/{m['questions']:<14} {m['phrases']:>3}/{m['of']:<10} "
          f"{s1['all_evidence']:>3}/{s1['questions']:<16} {s1['phrases']:>3}/{s1['of']}")
print(f"\ndetector fires: multi {det['multi']['fires']}/{det['multi']['n']} (exactly the expected papers "
      f"{det['multi']['exact']}), single {det['single']['fires']}/{det['single']['n']}")

# Pre-registered selection rule.
a, n, f = summary["A"], summary["N"], summary["F"]
key_of = lambda t: (t["multi"]["all_evidence"], t["multi"]["phrases"])  # noqa: E731
chosen = "F" if key_of(f) > key_of(n) else "N"  # ties go to N, the simpler
c = summary[chosen]
gain = c["multi"]["all_evidence"] - a["multi"]["all_evidence"]
single_loss = a["single"]["phrases"] - c["single"]["phrases"]
passes = gain >= 2 and single_loss <= 1
print(f"\nselected {chosen}: multi all-evidence {gain:+d} vs A (needs >= +2), single phrases lost {single_loss} "
      f"(allowed <= 1) -> {'GOES TO STEP 2' if passes else 'does not go to step 2'}")

print("\nmulti-paper questions (all evidence? A / N / F / A-12; named papers vs expected):")
for key, r in rows.items():
    if r["type"] == "multi":
        marks = " ".join(("yes" if r["arms"][x]["all"] else f'{r["arms"][x]["found"]}/{r["arms"][x]["of"]}').ljust(4) for x in ARMS)
        print(f"  {key:8} {marks}  named {r['named'] or '-'} expected {r['expected_papers']}")

out = ROOT / "eval" / "results" / "multi-compare-m3-20261215"
out.mkdir(parents=True, exist_ok=True)
(out / "results.json").write_text(json.dumps({
    "diagnostic": True, "note": "Step 1 of the per-paper search experiment with bge-m3; rule in PLAN.md (15 Dec).",
    "sheets": locks, "config": "v1-m3.env", "workdir": "workdir-m3", "summary": summary,
    "detector": {k: dict(v) for k, v in det.items()}, "selected": chosen, "multi_gain": gain,
    "single_phrases_lost": single_loss, "goes_to_step_2": passes, "rows": rows}, indent=2), encoding="utf-8")
print(f"Saved {out.relative_to(ROOT)}/results.json")
