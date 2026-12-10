"""Diagnostic (10 Dec, not pre-registered): would a key-term answer check catch wrong answers?

Rule, fixed before looking at the result: the question's content terms are its words after
the keyword tokenizer (lower-case, stop words removed), at least 4 characters, minus generic
question words. A term counts as covered if it (or its first 5 letters, for plurals and
inflections) appears in the answer's quoted evidence. An answer is flagged when coverage is
below the cut-off. Reported at cut-offs 0.25 and 0.5, against the author's blind labels, on
the answers actually given in v1-on-v2set and v2-on-v2set (+ v2's two answered unanswerable
questions, wrong by definition). Also with the cited passages instead of the quotes.
No model calls; these answers were already used, so this only says whether the idea is worth
pre-registering.
    python eval/experiments/answer_check.py
"""

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

import metrics  # noqa: E402
from papertrail.retrieval.keyword import tokenize  # noqa: E402

GENERIC = {"according", "paper", "papers", "model", "models", "authors", "both", "each", "used", "uses",
           "using", "name", "show", "find", "report", "reported", "much", "many", "they", "their"}
RUNS = {"v1": "v1-on-v2set-20261210-121543", "v2": "v2-on-v2set-20261210-135914"}
CUTOFFS = (0.25, 0.5)


def terms(question: str) -> list[str]:
    return sorted({t for t in tokenize(question) if len(t) >= 4 and t not in GENERIC})


def coverage(qterms: list[str], text: str) -> float:
    text = text.lower()
    if not qterms:
        return 1.0
    return sum(t in text or t[:5] in text for t in qterms) / len(qterms)


rows = []
for run, folder in RUNS.items():
    d = ROOT / "eval" / "results" / folder
    with open(d / "label_answers.csv", encoding="utf-8-sig", newline="") as f:
        labels = {r["id"]: metrics.normalize_answer_label(r["correct"]) for r in csv.DictReader(f)}
    for line in (d / "outputs.jsonl").read_text(encoding="utf-8").splitlines():
        r = json.loads(line)
        if r["mode"] != "answer" or r["refused"]:
            continue
        if r["type"] == "unanswerable":
            label = "no"  # answering an unanswerable question is wrong by definition
        else:
            label = labels.get(r["id"])
        qt = terms(r["question"])
        quotes = " ".join(s.get("quote") or "" for s in r["sentences"])
        passages = " ".join(c["text"] for c in r["citations"])
        rows.append({"run": run, "id": r["id"], "label": label, "terms": qt,
                     "cov_quotes": round(coverage(qt, quotes), 2), "cov_passages": round(coverage(qt, passages), 2)})

sys.stdout.reconfigure(encoding="utf-8")
out = {}
for source in ("cov_quotes", "cov_passages"):
    for cut in CUTOFFS:
        res = {lab: {"flagged": sum(x[source] < cut for x in rows if x["label"] == lab),
                     "of": sum(x["label"] == lab for x in rows)} for lab in ("yes", "partial", "no")}
        out[f"{source} < {cut}"] = res
        print(f"{source} < {cut}:  wrong flagged {res['no']['flagged']}/{res['no']['of']}  ·  "
              f"partial flagged {res['partial']['flagged']}/{res['partial']['of']}  ·  "
              f"correct flagged {res['yes']['flagged']}/{res['yes']['of']}")

print("\nPer answer (label, quote coverage, passage coverage, terms):")
for x in sorted(rows, key=lambda x: (x["label"] or "", x["cov_quotes"])):
    print(f"  {x['run']} {x['id']:4s} {x['label'] or '-':8s} q={x['cov_quotes']:.2f} p={x['cov_passages']:.2f}  {x['terms']}")

folder = ROOT / "eval" / "results" / "diagnostic-answer-check-20261210"
folder.mkdir(parents=True, exist_ok=True)
(folder / "results.json").write_text(json.dumps({"diagnostic": True, "rule": __doc__, "summary": out, "rows": rows},
                                                indent=2), encoding="utf-8")
print(f"\nSaved {folder.relative_to(ROOT)}/results.json")
