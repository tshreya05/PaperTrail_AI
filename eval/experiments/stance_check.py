"""Day 12 check: evidence map on real papers vs pre-written expected stances.

    python eval/experiments/stance_check.py [--version N] [--tag NAME] QUESTIONS PDF [PDF ...]
Uses the data folder in PAPERTRAIL_* (papers are ingested once and reused).
"""

import json
import sys
from datetime import datetime
from pathlib import Path

from papertrail import db
from papertrail.config import get_settings
from papertrail.evidence.stance import build_evidence_map
from papertrail.ingest.service import ingest_pdf
from papertrail.retrieval.store import close_store

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
args = sys.argv[1:]
version, tag = 2, "stance"
while args and args[0].startswith("--"):
    flag, value, args = args[0], args[1], args[2:]
    if flag == "--version":
        version = int(value)
    elif flag == "--tag":
        tag = value
get_settings().stance_prompt_version = version
sys.argv = [sys.argv[0], *args]
print(f"stance prompt v{version}, questions {args[0]}")
questions = [json.loads(x) for x in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if x.strip()]
db.init_db()
with db.session() as conn:
    ws = next((w["id"] for w in db.list_workspaces(conn) if w["name"] == "stance"), None) or db.create_workspace(conn, "stance")["id"]
    for pdf in sys.argv[2:]:
        ingest_pdf(conn, ws, Path(pdf).name, Path(pdf).read_bytes())
    stem = {d["id"]: Path(d["filename"]).stem for d in db.list_documents(conn, ws)}

rows = []
for q in questions:
    with db.session() as conn:
        m = build_evidence_map(conn, ws, q["question"], k=4)
    print(f"\nQ: {q['question']}  ({m.latency_ms / 1000:.0f}s)")
    for p in m.papers:
        key = stem[p.document_id]
        exp, alt = q["expected"][key], q["also_defensible"].get(key)
        ok = p.stance == exp
        mark = "OK" if ok else ("~ " if p.stance == alt else "XX")
        rows.append({"question": q["question"], "paper": key, "stance": p.stance, "expected": exp, "also_defensible": alt,
                     "exact": ok, "defensible": ok or p.stance == alt, "source": p.source, "model_stance": p.model_stance,
                     "page": p.passage["page"] if p.passage else None, "quote": p.quote, "reason": p.reason})
        where = f"p{p.passage['page']}" if p.passage else "-"
        print(f"  {mark} {key:11s} {p.stance:15s} (expected {exp}{' / ' + alt if alt else ''}) [{p.source}] {where}")
        print(f"       quote: {p.quote[:110]!r}")
        print(f"       reason: {p.reason[:160]}")
close_store()

n = len(rows)
summary = {
    "pairs": n,
    "exact": f"{sum(r['exact'] for r in rows)}/{n}",
    "exact_or_defensible": f"{sum(r['defensible'] for r in rows)}/{n}",
    "wrong_direction": sum({r['stance'], r['expected']} == {"supporting", "contradicting"} for r in rows),
    "false_disagreement": sum(r["stance"] == "contradicting" and r["expected"] != "contradicting" for r in rows),
    "downgraded_by_quote_rule": sum(r["source"] == "rule:quote_not_found" for r in rows),
}
print("\n" + json.dumps(summary, indent=2))
out = Path("eval/results") / f"{tag}-v{version}-{datetime.now():%Y%m%d-%H%M%S}"
out.mkdir(parents=True, exist_ok=True)
(out / "results.json").write_text(json.dumps({"summary": summary, "settings": get_settings().snapshot(), "rows": rows}, indent=2), encoding="utf-8")
print(f"Saved {out / 'results.json'}")
