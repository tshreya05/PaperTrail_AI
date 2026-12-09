"""Calibrate the refusal threshold (min_relevance) from labelled questions.

The threshold is a cheap first filter: questions whose best retrieval score falls below it
are refused without calling the LLM. It must never refuse an answerable question, so it is
set a safety margin below the lowest-scoring answerable question. Near-topic questions
(about the field but not answered by the papers) are expected to pass it; the LLM's own
"not answerable" check handles those.

    python eval/calibrate_threshold.py --questions eval/calibration/attention_questions.jsonl \
        --pdfs eval/papers/1706.03762/*.pdf

Questions file: JSON lines with "question" and "label" (answerable | off_topic | near_topic).
Uses its own data folder, so it can run while the API server is running.
Results go to eval/results/calibration-<timestamp>/.
"""

import argparse
import glob
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path

MARGIN = 0.05


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--questions", required=True)
    ap.add_argument("--pdfs", required=True, nargs="+", help="PDF paths or globs")
    ap.add_argument("--margin", type=float, default=MARGIN)
    args = ap.parse_args()

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = Path("eval/results") / f"calibration-{stamp}"
    work = out_dir / "work"
    os.environ["PAPERTRAIL_DATA_DIR"] = str(work)
    os.environ["PAPERTRAIL_DB_PATH"] = str(work / "calibration.db")
    os.environ["PAPERTRAIL_QDRANT_LOCATION"] = str(work / "qdrant")

    from papertrail import db
    from papertrail.config import get_settings
    from papertrail.ingest.service import ingest_pdf
    from papertrail.retrieval.search import retrieve
    from papertrail.retrieval.store import close_store

    sys.stdout.reconfigure(encoding="utf-8")
    pdfs = sorted({p for pattern in args.pdfs for p in glob.glob(pattern)})
    questions = [json.loads(line) for line in Path(args.questions).read_text(encoding="utf-8").splitlines() if line.strip()]
    if not pdfs or not questions:
        sys.exit("No PDFs or no questions found.")

    db.init_db()
    with db.session() as conn:
        ws = db.create_workspace(conn, "calibration")["id"]
        for p in pdfs:
            doc = ingest_pdf(conn, ws, Path(p).name, Path(p).read_bytes()).document
            print(f"indexed {doc['title']} ({doc['n_chunks']} chunks)")

    rows = []
    with db.session() as conn:
        for q in questions:
            hits = retrieve(conn, q["question"], ws, k=1)
            rows.append({**q, "top_score": hits[0]["score"] if hits else 0.0,
                         "top_page": hits[0]["page"] if hits else None})
    close_store()

    by_label: dict[str, list[float]] = {}
    for r in rows:
        by_label.setdefault(r["label"], []).append(r["top_score"])

    print("\nTop retrieval score by label")
    for label, scores in by_label.items():
        print(f"  {label:11s} n={len(scores):2d}  min {min(scores):.3f}  mean {sum(scores)/len(scores):.3f}  max {max(scores):.3f}")

    answerable = by_label.get("answerable", [])
    if not answerable:
        sys.exit("Need answerable questions to set a threshold.")
    threshold = round(min(answerable) - args.margin, 2)

    def refused(label: str) -> tuple[int, int]:
        scores = by_label.get(label, [])
        return sum(s < threshold for s in scores), len(scores)

    print(f"\nRecommended min_relevance = {threshold:.2f}  (lowest answerable {min(answerable):.3f} minus margin {args.margin})")
    for label in ("answerable", "off_topic", "near_topic"):
        n, total = refused(label)
        if total:
            print(f"  would refuse {n}/{total} {label}")

    print("\nClosest calls (answerable lowest, unanswerable highest):")
    for r in sorted((r for r in rows if r["label"] == "answerable"), key=lambda r: r["top_score"])[:3]:
        print(f"  {r['top_score']:.3f} answerable  {r['question']}")
    for r in sorted((r for r in rows if r["label"] != "answerable"), key=lambda r: -r["top_score"])[:3]:
        print(f"  {r['top_score']:.3f} {r['label']:10s} {r['question']}")

    summary = {
        "created": stamp,
        "questions_file": args.questions,
        "pdfs": pdfs,
        "margin": args.margin,
        "recommended_min_relevance": threshold,
        "refused": {label: dict(zip(("refused", "total"), refused(label))) for label in by_label},
        "settings": get_settings().snapshot(),
        "rows": rows,
    }
    (out_dir / "calibration.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    shutil.rmtree(work, ignore_errors=True)
    print(f"\nSaved {out_dir / 'calibration.json'}")


if __name__ == "__main__":
    main()
