"""Day 11 check: per-paper retrieval on 4 real papers.

Builds a fresh workspace from the given PDFs, runs each cross-paper question, and compares
each paper's top chunk to the pre-written expected sections ("A|B" = any of; null = the paper
is not expected to address the question).
    python eval/experiments/per_paper_check.py QUESTIONS PDF [PDF ...]
"""

import json
import os
import re
import shutil
import sys
from datetime import datetime
from pathlib import Path

out = Path("eval/results") / f"per-paper-{datetime.now():%Y%m%d-%H%M%S}"
work = out / "work"
os.environ.update(PAPERTRAIL_DATA_DIR=str(work), PAPERTRAIL_DB_PATH=str(work / "pp.db"),
                  PAPERTRAIL_QDRANT_LOCATION=str(work / "qdrant"))

from papertrail import db  # noqa: E402
from papertrail.config import get_settings  # noqa: E402
from papertrail.ingest.service import ingest_pdf  # noqa: E402
from papertrail.retrieval.search import retrieve_per_document  # noqa: E402
from papertrail.retrieval.store import close_store  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
questions = [json.loads(x) for x in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if x.strip()]
db.init_db()
with db.session() as conn:
    ws = db.create_workspace(conn, "per-paper")["id"]
    for pdf in sys.argv[2:]:
        d = ingest_pdf(conn, ws, Path(pdf).name, Path(pdf).read_bytes()).document
        print(f"indexed {Path(pdf).stem}: {d['title'][:60]} ({d['n_chunks']} chunks)")

rows = []
with db.session() as conn:
    for q in questions:
        print(f"\nQ: {q['question']}")
        for p in retrieve_per_document(conn, q["question"], ws, k=2):
            key = Path(p.filename).stem
            exp = q["expected"].get(key)
            top = p.chunks[0] if p.chunks else None
            section = top["section"].split(" > ")[-1] if top else ""
            if exp is None:
                ok = None  # judged by eye: should be weak / below threshold
            else:
                ok = bool(top and re.search(exp, top["section"], re.I))
            rows.append({"question": q["question"], "paper": key, "top_score": p.top_score, "above_threshold": p.above_threshold,
                         "top_section": section, "top_page": top["page"] if top else None, "expected": exp, "match": ok})
            mark = {True: "OK", False: "XX", None: "--"}[ok]
            print(f"  {mark} {key:11s} top={p.top_score:.3f} above={p.above_threshold!s:5} p{top['page']:<3} [{section[:45]}]"
                  f"  expected: {exp or 'not addressed'}")
close_store()

judged = [r for r in rows if r["match"] is not None]
unexpected = [r for r in rows if r["expected"] is None]
summary = {
    "top_chunk_in_expected_section": f"{sum(r['match'] for r in judged)}/{len(judged)}",
    "expected_addressing_above_threshold": f"{sum(r['above_threshold'] for r in judged)}/{len(judged)}",
    "not_expected_but_above_threshold": f"{sum(r['above_threshold'] for r in unexpected)}/{len(unexpected)}",
}
print("\n" + json.dumps(summary, indent=2))
(out / "results.json").write_text(json.dumps({"summary": summary, "settings": get_settings().snapshot(), "rows": rows}, indent=2), encoding="utf-8")
shutil.rmtree(work, ignore_errors=True)
print(f"Saved {out / 'results.json'}")
