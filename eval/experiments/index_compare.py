"""Search-only comparison (15 Dec): which index finds the evidence more often? No LLM calls.

Options S400 (today), S400+H (title/section header embedded), S200 (smaller chunks, top 16),
M400 (bge-m3). Plain cosine search over all chunks of the eval workspace. Rule: PLAN.md, 15 Dec.
    python eval/experiments/index_compare.py
"""

import csv
import json
import os
import sqlite3
import sys
import time
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))
WORK = ROOT / "eval" / "workdir"
CACHE = Path(os.environ.get("INDEX_COMPARE_CACHE", WORK / "index_compare_cache"))
os.environ.setdefault("PAPERTRAIL_DATA_DIR", str(WORK))

from sentence_transformers import SentenceTransformer  # noqa: E402

from papertrail.answer.quotes import quote_in  # noqa: E402
from papertrail.ingest.chunk import chunk_paragraphs, tokenizer_counter  # noqa: E402
from papertrail.ingest.parse import parse_pdf_bytes  # noqa: E402
from papertrail.retrieval.embed import QUERY_INSTRUCTION  # noqa: E402
from papertrail.retrieval.search import _passage_text  # noqa: E402

sys.stdout.reconfigure(encoding="utf-8")
CACHE.mkdir(parents=True, exist_ok=True)
SMALL, M3 = "BAAI/bge-small-en-v1.5", "BAAI/bge-m3"

conn = sqlite3.connect(WORK / "eval.db")
ws = conn.execute("SELECT id FROM workspaces WHERE name = 'eval'").fetchone()[0]
docs = {i: {"stem": Path(f).stem, "title": t, "sha": s} for i, f, t, s in
        conn.execute("SELECT id, filename, title, sha256 FROM documents WHERE workspace_id = ?", (ws,))}
base = [{"id": i, "doc": d, "section": sec or "", "text": t} for i, d, sec, t in conn.execute(
    "SELECT c.id, c.document_id, c.section, c.text FROM chunks c JOIN documents d ON d.id = c.document_id "
    "WHERE d.workspace_id = ? ORDER BY c.document_id, c.ordinal", (ws,))]

# S200: re-chunk the same PDFs, same parser and token counter as ingestion, only the size changes.
small200 = []
for did, d in docs.items():
    parsed = parse_pdf_bytes((WORK / "files" / f"{d['sha']}.pdf").read_bytes())
    for c in chunk_paragraphs(parsed.paragraphs, max_tokens=200, overlap=40, count=tokenizer_counter(SMALL)):
        small200.append({"id": f"{did}:{c.ordinal:04d}", "doc": did, "section": c.section or "", "text": c.text})

models = {}


def model(name):
    if name not in models:
        models[name] = SentenceTransformer(name, device="cpu")
    return models[name]


OPTIONS = {  # name: (model, chunks, text to embed, query prefix, k)
    # The app embeds each chunk with its last section heading in front (search._passage_text).
    "S400": (SMALL, base, _passage_text, QUERY_INSTRUCTION, 8),
    "S400+H": (SMALL, base, lambda c: f"{docs[c['doc']]['title']}\n{_passage_text(c)}", QUERY_INSTRUCTION, 8),
    "S200": (SMALL, small200, _passage_text, QUERY_INSTRUCTION, 16),
    # Plain text, no heading: the first run's inputs (correction, PLAN.md 15 Dec). A like-for-like model comparison.
    "S400-plain": (SMALL, base, lambda c: c["text"], QUERY_INSTRUCTION, 8),
    "M400-plain": (M3, base, lambda c: c["text"], "", 8),
}


def index(name):
    m, chunks, text, _, _ = OPTIONS[name]
    f = CACHE / f"{name}.npy"
    if f.exists():
        return np.load(f)
    t = time.perf_counter()
    v = model(m).encode([text(c) for c in chunks], batch_size=16, normalize_embeddings=True, show_progress_bar=False)
    print(f"  embedded {len(chunks)} chunks for {name} in {time.perf_counter() - t:.0f} s", flush=True)
    np.save(f, v)
    return v


def split(cell):
    return [x.strip() for x in (cell or "").split("|") if x.strip()]


def questions(sheet):
    with open(ROOT / "eval" / sheet, encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f) if r["type"].strip() in ("single", "multi")]


SETS = {"v1 set": questions("questions.csv"), "v2 set": questions("questions_v2.csv"), "v3 set": questions("questions_v3.csv")}
results = {}
for name, (m, chunks, _, prefix, k) in OPTIONS.items():
    vecs = index(name)
    per, t_query = {}, []
    for set_name, rows in SETS.items():
        out = []
        for r in rows:
            t = time.perf_counter()
            q = model(m).encode(prefix + r["question"], normalize_embeddings=True, show_progress_bar=False)
            t_query.append(time.perf_counter() - t)
            top = [chunks[i] for i in np.argsort(-(vecs @ q))[:k]]
            hits = [any(quote_in(e, c["text"]) for c in top) for e in split(r["evidence"])]
            out.append({"id": r["id"], "type": r["type"], "found": sum(hits), "of": len(hits), "all": all(hits),
                        "top_ids": [c["id"] for c in top[:8]]})
        per[set_name] = out
    results[name] = {"rows": per, "chunks": len(chunks), "query_s": round(float(np.median(t_query)), 3)}

# Check: S400 must reproduce v1's saved top 8 on questions_v3.
saved = {d["id"]: [x["chunk_id"] for x in d["retrieved"]] for d in (json.loads(x) for x in (
    ROOT / "eval/results/v1-on-v3set-20261214-102316/outputs.jsonl").read_text(encoding="utf-8").splitlines() if x.strip())}
same = sum(set(x["top_ids"]) == set(saved[x["id"]]) for x in results["S400"]["rows"]["v3 set"])
print(f"S400 reproduces v1's saved top 8 on questions_v3: {same}/{len(SETS['v3 set'])} (same set of passages)")


def score(name, sets):
    rows = [x for s in sets for x in results[name]["rows"][s]]
    return sum(x["all"] for x in rows), len(rows), sum(x["found"] for x in rows), sum(x["of"] for x in rows)


print(f"\n{'option':8} {'chunks':>6} {'query s':>7} | {'CHOOSING (v1+v2)':>22} | {'v1 set':>8} {'v2 set':>8} | {'v3 (not used)':>13}")
summary = {}
for name in OPTIONS:
    a, n, f, of = score(name, ["v1 set", "v2 set"])
    v1, v2, v3 = (score(name, [s]) for s in SETS)
    summary[name] = {"choosing_all": a, "choosing_n": n, "phrases": f"{f}/{of}", "v1": v1[0], "v2": v2[0], "v3": v3[0],
                     "chunks": results[name]["chunks"], "query_s": results[name]["query_s"]}
    print(f"{name:8} {results[name]['chunks']:6} {results[name]['query_s']:7.3f} | {a:3}/{n} all, {f:3}/{of} phrases | "
          f"{v1[0]:3}/{v1[1]:<4} {v2[0]:3}/{v2[1]:<4} | {v3[0]:3}/{v3[1]}")

best = max(summary, key=lambda s: summary[s]["choosing_all"])
margin = summary[best]["choosing_all"] - summary["S400"]["choosing_all"]
verdict = f"{best} leads by {margin} over S400: " + ("clears the 4-question margin" if margin >= 4 else "below the 4-question margin, no change proposed")
print("\n" + verdict)

out = ROOT / "eval" / "results" / "diagnostic-index-compare-20261215"
out.mkdir(parents=True, exist_ok=True)
(out / "results.json").write_text(json.dumps({
    "diagnostic": True, "note": "Search-only index comparison; rule in PLAN.md (15 Dec). Chosen on v1+v2 sets only.",
    "s400_reproduces_v1_top8_on_v3": f"{same}/{len(SETS['v3 set'])}", "summary": summary, "verdict": verdict,
    "rows": {n: r["rows"] for n, r in results.items()}}, indent=2), encoding="utf-8")
print(f"Saved {out.relative_to(ROOT)}/results.json")
