"""Day 9 check: run the verifier on claims with pre-written expected labels.

Each claim cites the chunk that contains its "cite" text. Claims are verified in batches
(one LLM call per batch, as for a real answer). Reports exact-label accuracy and
binary accuracy (supported vs not supported).
    python eval/experiments/verifier_check.py eval/experiments/verifier_claims.jsonl
"""

import json
import sys
import time
from datetime import datetime
from pathlib import Path

from papertrail import db
from papertrail.answer.quotes import normalize
from papertrail.config import get_settings
from papertrail.verify.claims import Claim
from papertrail.verify.verifier import verify_claims

sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
rows = [json.loads(x) for x in Path(sys.argv[1]).read_text(encoding="utf-8").splitlines() if x.strip()]
with db.session() as conn:
    chunks = [dict(r) for r in conn.execute("SELECT id, page, section, text FROM chunks")]

def find_chunk(cite: str) -> dict:
    hits = [c for c in chunks if normalize(cite) in normalize(c["text"])]
    if not hits:
        sys.exit(f"Label error: no chunk contains {cite!r}")
    return hits[0]

results = []
for b in sorted({r["batch"] for r in rows}):
    batch = [r for r in rows if r["batch"] == b]
    claims, passages = [], {}
    for i, r in enumerate(batch, 1):
        ch = find_chunk(r["cite"])
        passages[ch["id"]] = ch["text"]
        claims.append(Claim(f"c{i}", r["claim"], 0, [1], [ch["id"]]))
    t = time.perf_counter()
    verdicts = verify_claims(claims, passages)
    secs = time.perf_counter() - t
    for r, c, v in zip(batch, claims, verdicts):
        ch = passages and find_chunk(r["cite"])
        ok = v.label == r["expected"]
        ok_bin = (v.label == "supported") == (r["expected"] == "supported")
        results.append({**r, "label": v.label, "reason": v.reason, "source": v.source, "exact": ok, "binary": ok_bin,
                        "cited_page": ch["page"], "cited_section": ch["section"].split(" > ")[-1]})
        mark = "OK " if ok else ("~  " if ok_bin else "XX ")
        print(f"{mark} expected {r['expected']:12s} got {v.label:12s} [{v.source}] | {r['claim']}  (cites p{ch['page']} {ch['section'].split(' > ')[-1]})")
        print(f"      reason: {v.reason}")
    print(f"   batch {b}: {secs:.0f}s")

n = len(results)
exact = sum(r["exact"] for r in results)
binary = sum(r["binary"] for r in results)
false_support = sum(r["label"] == "supported" and r["expected"] != "supported" for r in results)
summary = {"claims": n, "exact_label_accuracy": f"{exact}/{n}", "binary_accuracy": f"{binary}/{n}",
           "false_supported": false_support,
           "rule_overrides": sum(r["source"].startswith("rule:") for r in results)}
print("\n" + json.dumps(summary, indent=2))
out = Path("eval/results") / f"verifier-check-{datetime.now():%Y%m%d-%H%M%S}"
out.mkdir(parents=True, exist_ok=True)
(out / "results.json").write_text(json.dumps({"summary": summary, "settings": get_settings().snapshot(), "rows": results}, indent=2), encoding="utf-8")
print(f"Saved {out / 'results.json'}")
