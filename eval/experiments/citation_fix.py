"""Day 7 experiment: does quote-then-cite (prompt v2) fix wrong citation labels?

Asks each labelled question with prompt v1 and v2 on the same workspace and settings,
then scores each answer against its pre-written evidence string:
- evidence hit: at least one cited passage contains the evidence
- citation precision: share of cited passages that contain the evidence
- first person: the answer says "we" or "our"

Uses whatever data folder PAPERTRAIL_* points to; the first workspace must hold the paper.
    python eval/experiments/citation_fix.py eval/experiments/citation_questions.jsonl
"""

import json
import re
import sys
from datetime import datetime
from pathlib import Path

from papertrail import db
from papertrail.answer.generate import ask
from papertrail.answer.quotes import normalize
from papertrail.config import get_settings
from papertrail.retrieval.store import close_store

FIRST_PERSON = re.compile(r"\b(we|our)\b", re.I)


def score(answer, evidence: str) -> dict:
    e = normalize(evidence)
    hits = [e in normalize(c.text) for c in answer.citations]
    return {
        "refused": answer.refused,
        "answer": answer.text,
        "pages": [c.page for c in answer.citations],
        "evidence_hit": any(hits),
        "citation_precision": round(sum(hits) / len(hits), 3) if hits else None,
        "first_person": bool(FIRST_PERSON.search(answer.text)) if not answer.refused else False,
        "quotes_found": [s.quote_found for s in answer.sentences],
        "repaired": [s.citation_repaired for s in answer.sentences],
        "latency_s": round(answer.latency_ms / 1000),
        "run_id": answer.run_id,
    }


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    questions = [json.loads(x) for x in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if x.strip()]
    settings = get_settings()
    with db.session() as conn:
        ws = db.list_workspaces(conn)[0]["id"]

    results = {1: [], 2: []}
    for q in questions:
        for v in (1, 2):
            settings.answer_prompt_version = v
            with db.session() as conn:
                r = {"question": q["question"], **score(ask(conn, ws, q["question"]), q["evidence"])}
            results[v].append(r)
            print(f"v{v} | hit={r['evidence_hit']!s:5} prec={r['citation_precision']} we={r['first_person']!s:5} "
                  f"repaired={r['repaired']} found={r['quotes_found']} {r['latency_s']}s | {q['question']}")
            print(f"     {r['answer']}  pages={r['pages']}")
    close_store()

    summary = {}
    for v, rows in results.items():
        answered = [r for r in rows if not r["refused"]]
        precs = [r["citation_precision"] for r in answered if r["citation_precision"] is not None]
        summary[f"v{v}"] = {
            "answered": f"{len(answered)}/{len(rows)}",
            "evidence_hit": f"{sum(r['evidence_hit'] for r in answered)}/{len(answered)}",
            "mean_citation_precision": round(sum(precs) / len(precs), 3) if precs else None,
            "first_person": f"{sum(r['first_person'] for r in answered)}/{len(answered)}",
            "sentences_repaired": sum(sum(r["repaired"]) for r in rows),
            "quotes_not_found": sum(r["quotes_found"].count(False) for r in rows),
        }
    print("\n" + json.dumps(summary, indent=2))

    out = Path("eval/results") / f"citation-fix-{datetime.now():%Y%m%d-%H%M%S}"
    out.mkdir(parents=True, exist_ok=True)
    settings.answer_prompt_version = 2
    (out / "results.json").write_text(json.dumps(
        {"summary": summary, "settings": settings.snapshot(), "v1": results[1], "v2": results[2]}, indent=2
    ), encoding="utf-8")
    print(f"Saved {out / 'results.json'}")


if __name__ == "__main__":
    main()
