"""Run PaperTrail on the evaluation questions and store every output for scoring.

    python eval/run_eval.py                      # full run on the frozen sheet
    python eval/run_eval.py --resume RUN_DIR     # continue an interrupted run
    python eval/run_eval.py --unfrozen --ids Q001,Q020 --name smoke   # development only

- Refuses to run unless eval/questions.csv matches eval/questions.lock (the labels were
  frozen before the run). `--unfrozen` allows a development run; its results are marked
  `reportable: false` and must not be quoted in the README.
- One run serves both arms of the verification comparison: each answer's draft is the
  "verification off" output and its verified-only text (policy=remove) is "verification on".
- Contradiction questions build an evidence map over the papers named in their
  expected_stances (one LLM call per paper), not over all 25 papers (CPU budget).
- Outputs are appended to outputs.jsonl one question at a time, so an interrupted run can
  be resumed with --resume. Ingestion and the LLM cache live in a persistent work folder
  (default eval/workdir), so reruns reuse them.
- Results: eval/results/<run>/config.json, outputs.jsonl. Score with eval/metrics.py.
"""

import argparse
import json
import os
import platform
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

import validate_questions as vq  # noqa: E402


def git_commit() -> str:
    try:
        sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
        dirty = subprocess.run(["git", "status", "--porcelain"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        return sha + ("+uncommitted-changes" if dirty else "")
    except (subprocess.CalledProcessError, FileNotFoundError):
        return "no-commit"


def load_config_file(path: Path) -> dict:
    """Set PAPERTRAIL_* variables from a settings file (they win over .env). Returns its path,
    sha256 and values, stored in the run's config.json."""
    import hashlib

    values = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        key, _, value = line.partition("=")
        if not key.startswith("PAPERTRAIL_"):
            sys.exit(f"{path}: unexpected line {line!r}")
        os.environ[key.strip()] = value.strip()
        values[key.strip()] = value.strip()
    return {"path": str(path), "sha256": hashlib.sha256(path.read_bytes()).hexdigest(), "values": values}


def wait_for_ollama(host: str, model: str, timeout_s: float = 180, poll_s: float = 5) -> None:
    """Before starting, wait for Ollama (it may still be starting after login) and check the model is installed."""
    import httpx

    deadline = time.monotonic() + timeout_s
    announced = False
    while True:
        try:
            tags = httpx.get(f"{host}/api/tags", timeout=5).json()
            break
        except httpx.HTTPError:
            if time.monotonic() > deadline:
                sys.exit(f"Ollama is not reachable at {host} after {timeout_s:.0f} s. Start the Ollama app and run this again.")
            if not announced:
                print(f"Waiting for Ollama at {host} (up to {timeout_s:.0f} s)...", flush=True)
                announced = True
            time.sleep(poll_s)
    names = {m.get("name", "") for m in tags.get("models", [])} | {m.get("model", "") for m in tags.get("models", [])}
    if model not in names and f"{model}:latest" not in names:
        sys.exit(f"Ollama is running but model {model!r} is not installed. Run: ollama pull {model}")
    print(f"Ollama ready ({model}).", flush=True)


def setup_workspace(conn, papers_dir: Path) -> tuple[str, dict[str, str]]:
    """Ingest every eval paper once (dedupe makes this idempotent). Returns (workspace id, arxiv id -> document id)."""
    from papertrail import db
    from papertrail.ingest.service import ingest_pdf

    ws = next((w["id"] for w in db.list_workspaces(conn) if w["name"] == "eval"), None) or db.create_workspace(conn, "eval")["id"]
    for pdf in sorted(papers_dir.glob("*/*.pdf")):
        r = ingest_pdf(conn, ws, pdf.name, pdf.read_bytes())
        if not r.duplicate:
            print(f"  indexed {pdf.stem}: {r.document['n_chunks']} chunks", flush=True)
    docmap = {Path(d["filename"]).stem: d["id"] for d in db.list_documents(conn, ws)}
    return ws, docmap


def run_question(conn, ws: str, row: dict, docmap: dict[str, str]) -> dict:
    """Run one question and return a JSON-safe record of everything needed for scoring."""
    from papertrail.answer.generate import ask
    from papertrail.evidence.stance import build_evidence_map

    arxiv_of = {v: k for k, v in docmap.items()}
    kind = row["type"].strip().lower()
    base = {"id": row["id"].strip(), "type": kind, "question": row["question"].strip()}
    started = time.perf_counter()

    if kind == "contradiction":
        pids = [item.partition("=")[0].strip() for item in vq.split_list(row["expected_stances"])]
        doc_ids = [docmap[p] for p in pids if p in docmap]
        m = build_evidence_map(conn, ws, base["question"], k=4, document_ids=doc_ids)
        stances = []
        for p in m.papers:
            stances.append({
                "paper": arxiv_of.get(p.document_id, p.document_id),
                "stance": p.stance, "model_stance": p.model_stance, "source": p.source,
                "quote": p.quote, "quote_found": p.quote_found, "reason": p.reason, "top_score": p.top_score,
                "passage": p.passage,
            })
        return {**base, "mode": "evidence_map", "stances": stances, "run_id": m.run_id,
                "latency_ms": int((time.perf_counter() - started) * 1000)}

    a = ask(conn, ws, base["question"], verify=True)
    from papertrail import db

    retrieved_chunks = db.get_chunks_by_ids(conn, [r["chunk_id"] for r in a.retrieved])
    text_of = {c["id"]: c["text"] for c in retrieved_chunks}
    return {
        **base,
        "mode": "answer",
        "refused": a.refused,
        "refusal_reason": a.refusal_reason,
        "top_score": a.top_score,
        "answer": a.text,  # verification OFF arm
        "answer_flagged": a.flagged_text,
        "answer_verified": a.verified_text,  # verification ON arm (policy=remove)
        "sentences": [{"text": s.text, "citations": s.citations, "quote": s.quote, "quote_found": s.quote_found,
                       "citation_repaired": s.citation_repaired} for s in a.sentences],
        "citations": [{"n": c.n, "chunk_id": c.chunk_id, "paper": arxiv_of.get(c.document_id, c.document_id),
                       "page": c.page, "section": c.section, "text": c.text} for c in a.citations],
        "claims": a.claims,
        "verification": a.verification,
        # chunk ids are "<document_id>:<ordinal>", so the paper is recoverable from the id
        "retrieved": [{"chunk_id": r["chunk_id"], "paper": arxiv_of.get(r["chunk_id"].split(":")[0], ""),
                       "page": r["page"], "score": r["score"], "text": text_of.get(r["chunk_id"], "")}
                      for r in a.retrieved],
        "run_id": a.run_id,
        "latency_ms": int((time.perf_counter() - started) * 1000),
    }


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--unfrozen", action="store_true", help="allow running on unfrozen labels (development only)")
    ap.add_argument("--ids", help="comma-separated question ids to run (default: all)")
    ap.add_argument("--limit", type=int, help="run at most N questions")
    ap.add_argument("--name", default="eval", help="run name prefix")
    ap.add_argument("--resume", help="existing run folder to continue")
    ap.add_argument("--workdir", default=str(ROOT / "eval" / "workdir"), help="persistent ingestion + LLM cache folder")
    ap.add_argument("--sheet", help="question sheet (default eval/questions.csv); its lock is <sheet>.lock")
    ap.add_argument("--config", help="settings file of PAPERTRAIL_* lines, e.g. eval/configs/v2.env")
    args = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

    if args.sheet:
        vq.use_sheet(args.sheet)
    config_file = load_config_file(Path(args.config)) if args.config else None
    lock = {"unfrozen": True} if args.unfrozen else vq.check_lock()
    reportable = not args.unfrozen

    work = Path(args.workdir)
    os.environ["PAPERTRAIL_DATA_DIR"] = str(work)
    os.environ["PAPERTRAIL_DB_PATH"] = str(work / "eval.db")
    os.environ["PAPERTRAIL_QDRANT_LOCATION"] = str(work / "qdrant")
    from papertrail import db
    from papertrail.config import get_settings
    from papertrail.retrieval.store import close_store

    rows = vq.load_rows()
    if args.ids:
        wanted = {x.strip() for x in args.ids.split(",")}
        rows = [r for r in rows if r["id"].strip() in wanted]
    if args.limit:
        rows = rows[: args.limit]

    if args.resume:
        out_dir = Path(args.resume)
        config = json.loads((out_dir / "config.json").read_text(encoding="utf-8"))
        if config.get("lock", {}).get("sha256") != lock.get("sha256"):
            sys.exit("The labels changed since this run started; start a new run instead of resuming.")
    else:
        out_dir = ROOT / "eval" / "results" / f"{args.name}-{datetime.now():%Y%m%d-%H%M%S}"
        out_dir.mkdir(parents=True)
        config = {
            "started_at": datetime.now(timezone.utc).isoformat(),
            "reportable": reportable,
            "post_eval": args.name.startswith("post-eval"),  # a change made after the official run: report separately
            "lock": lock,
            "sheet": str(vq.SHEET.relative_to(ROOT)) if vq.SHEET.is_relative_to(ROOT) else str(vq.SHEET),
            "config_file": config_file,
            "git_commit": git_commit(),
            "settings": get_settings().snapshot(),
            "python": platform.python_version(),
            "machine": platform.platform(),
            "questions": [r["id"].strip() for r in rows],
        }
        (out_dir / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")

    outputs = out_dir / "outputs.jsonl"
    done = set()
    if outputs.exists():
        done = {json.loads(line)["id"] for line in outputs.read_text(encoding="utf-8").splitlines() if line.strip()}

    print(f"Run folder: {out_dir.relative_to(ROOT)}  ({'REPORTABLE' if reportable else 'UNFROZEN - not for reporting'})")
    wait_for_ollama(get_settings().ollama_host, get_settings().llm_model)
    db.init_db()
    with db.session() as conn:
        ws, docmap = setup_workspace(conn, ROOT / "eval" / "papers")
    todo = [r for r in rows if r["id"].strip() not in done]
    print(f"{len(done)} already done, {len(todo)} to run")

    from papertrail.llm import LLMError

    t0 = time.perf_counter()
    for i, row in enumerate(todo, 1):
        try:
            with db.session() as conn:
                record = run_question(conn, ws, row, docmap)
        except LLMError as e:
            close_store()
            print(f"\nStopped at {row['id'].strip()}: {e}")
            print(f"{i - 1 + len(done)} question(s) are saved. Fix the problem, then continue with:")
            print(f"  python eval/run_eval.py --resume {out_dir.relative_to(ROOT)}")
            sys.exit(1)
        with open(outputs, "a", encoding="utf-8") as f:
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
        elapsed = time.perf_counter() - t0
        eta = elapsed / i * (len(todo) - i)
        status = "refused" if record.get("refused") else ("map" if record["mode"] == "evidence_map" else "answered")
        print(f"[{i}/{len(todo)}] {record['id']} {record['type']:13s} {status:8s} {record['latency_ms'] / 1000:5.0f}s"
              f"   elapsed {elapsed / 60:5.1f} min, ~{eta / 60:5.1f} min left", flush=True)
    close_store()

    config["finished_at"] = datetime.now(timezone.utc).isoformat()
    (out_dir / "config.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    print(f"\nDone. Score it with:  python eval/metrics.py {out_dir.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
