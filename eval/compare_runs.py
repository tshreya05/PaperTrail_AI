"""Compare two runs on the same question set (PLAN.md, v2 pre-registration of 10 Dec).

Run after both runs have their blind hand labels (eval/blind_pair.py split):
    python eval/compare_runs.py <v1_run> <v2_run>

Reports the pre-registered primary outcome (correct answers on answerable questions), the
three-part success criterion, the per-question better/same/worse table, and the secondary
numbers. Writes compare.json and compare.md to eval/results/compare-<v1>-vs-<v2>/.

Outcome per answerable question, from the author's label: correct (yes) > partial > wrong
(no). A refusal of an answerable question counts as wrong. "Wrong, not refused" is a wrong
label on an answer that was actually given.
"""

import json
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

import metrics  # noqa: E402
import validate_questions as vq  # noqa: E402

RANK = {"no": 0, "partial": 1, "yes": 2}
NOISE_NOTE = ("With about 30 answerable questions, a difference of 1-2 correct answers is within noise; "
              "read the per-question table, not only the totals.")


def load(run_dir: Path) -> dict:
    config = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    records = [json.loads(x) for x in (run_dir / "outputs.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    raw = metrics._read_labels(run_dir / "label_answers.csv", "id", "correct")
    labels = {k: metrics.normalize_answer_label(v) for k, v in raw.items()}
    return {"dir": run_dir, "config": config, "records": {r["id"]: r for r in records}, "labels": labels}


def outcomes(run: dict) -> dict:
    """Per answerable question: label, refused, and whether it is a wrong answer actually given."""
    out = {}
    for qid, r in run["records"].items():
        if r["type"] not in metrics.ANSWERABLE:
            continue
        label = run["labels"].get(qid)
        out[qid] = {"type": r["type"], "label": label, "refused": bool(r["refused"]),
                    "wrong_given": label == "no" and not r["refused"]}
    return out


def counts(oc: dict, records: dict) -> dict:
    labelled = [o for o in oc.values() if o["label"]]
    unans = [r for r in records.values() if r["type"] == "unanswerable"]
    secs = [r["latency_ms"] / 1000 for r in records.values()]
    return {
        "answerable": len(oc),
        "labelled": len(labelled),
        "correct": sum(o["label"] == "yes" for o in labelled),
        "partial": sum(o["label"] == "partial" for o in labelled),
        "wrong": sum(o["label"] == "no" for o in labelled),
        "wrong_not_refused": sum(o["wrong_given"] for o in labelled),
        "false_refusals": sum(o["refused"] for o in oc.values()),
        "unanswerable": len(unans),
        "unanswerable_answered": sum(not r["refused"] for r in unans),
        "median_seconds_per_question": round(statistics.median(secs)) if secs else None,
    }


def paired(oc1: dict, oc2: dict) -> dict:
    rows, better, worse, same, unlabelled = [], 0, 0, 0, 0
    for qid in sorted(oc1):
        a, b = oc1[qid]["label"], oc2.get(qid, {}).get("label")
        if a is None or b is None:
            unlabelled += 1
            change = "unlabelled"
        elif RANK[b] > RANK[a]:
            better += 1
            change = "better"
        elif RANK[b] < RANK[a]:
            worse += 1
            change = "worse"
        else:
            same += 1
            change = "same"
        rows.append({"id": qid, "type": oc1[qid]["type"], "v1": a, "v2": b,
                     "v1_refused": oc1[qid]["refused"], "v2_refused": oc2.get(qid, {}).get("refused"), "change": change})
    return {"better": better, "same": same, "worse": worse, "unlabelled": unlabelled, "rows": rows}


def criterion(c1: dict, c2: dict) -> dict:
    a = c2["correct"] > c1["correct"]
    b = c2["wrong_not_refused"] <= c1["wrong_not_refused"] + 2
    c = c2["unanswerable_answered"] <= c1["unanswerable_answered"]
    return {"a_more_correct": a, "b_wrong_given_at_most_plus_2": b, "c_no_more_unanswerable_answered": c,
            "met": a and b and c}


def secondary(run_dir: Path) -> dict:
    m = metrics.score(run_dir)
    hand = m.get("hand_labels", {})
    return {
        "evidence_phrases_retrieved": m["retrieval"]["evidence_phrases_retrieved"],
        "questions_all_evidence_retrieved": m["retrieval"]["questions_all_evidence_retrieved"],
        "unsupported_rate_verification_off": hand.get("unsupported_rate_verification_off"),
        "unsupported_rate_verification_on": hand.get("unsupported_rate_verification_on"),
        "latency": m["latency"],
    }


def compare(run1: Path, run2: Path) -> dict:
    r1, r2 = load(run1), load(run2)
    sheets = {r1["config"].get("sheet"), r2["config"].get("sheet")}
    shas = {r1["config"].get("lock", {}).get("sha256"), r2["config"].get("lock", {}).get("sha256")}
    if len(sheets) != 1 or len(shas) != 1:
        sys.exit(f"The runs used different question sheets or labels: {sheets} {shas}")
    sheet = sheets.pop()
    if sheet:
        vq.use_sheet(ROOT / sheet if not Path(sheet).is_absolute() else sheet)
    oc1, oc2 = outcomes(r1), outcomes(r2)
    c1, c2 = counts(oc1, r1["records"]), counts(oc2, r2["records"])
    return {
        "runs": {"v1": run1.name, "v2": run2.name},
        "sheet": sheet, "labels_sha256": shas.pop(),
        "primary": {"v1_correct": f"{c1['correct']}/{c1['answerable']}", "v2_correct": f"{c2['correct']}/{c2['answerable']}"},
        "criterion": criterion(c1, c2),
        "counts": {"v1": c1, "v2": c2},
        "paired": paired(oc1, oc2),
        "secondary": {"v1": secondary(run1), "v2": secondary(run2)},
        "note": NOISE_NOTE,
        "complete": c1["labelled"] == c1["answerable"] and c2["labelled"] == c2["answerable"],
    }


def to_markdown(res: dict) -> str:
    c1, c2 = res["counts"]["v1"], res["counts"]["v2"]
    cr, p = res["criterion"], res["paired"]
    yes = {True: "yes", False: "**no**"}
    lines = [
        f"# v1 vs v2 on `{res['sheet']}`", "",
        f"Runs: `{res['runs']['v1']}` (v1) and `{res['runs']['v2']}` (v2). Labels sha256 `{res['labels_sha256'][:12]}…`.", "",
    ]
    if not res["complete"]:
        lines += ["> **Labels incomplete:** some answers are not labelled yet; numbers below are provisional.", ""]
    lines += [
        "| | v1 | v2 |", "|---|---|---|",
        f"| **Correct (primary)** | **{c1['correct']}/{c1['answerable']}** | **{c2['correct']}/{c2['answerable']}** |",
        f"| Partial | {c1['partial']} | {c2['partial']} |",
        f"| Wrong, answer given | {c1['wrong_not_refused']} | {c2['wrong_not_refused']} |",
        f"| False refusals | {c1['false_refusals']} | {c2['false_refusals']} |",
        f"| Unanswerable answered | {c1['unanswerable_answered']}/{c1['unanswerable']} | {c2['unanswerable_answered']}/{c2['unanswerable']} |",
        f"| Median seconds per question | {c1['median_seconds_per_question']} | {c2['median_seconds_per_question']} |",
        "", "**Pre-registered criterion**", "",
        f"- (a) v2 more correct answers: {yes[cr['a_more_correct']]}",
        f"- (b) v2 wrong answers given ≤ v1 + 2: {yes[cr['b_wrong_given_at_most_plus_2']]}",
        f"- (c) v2 answers no more unanswerable questions: {yes[cr['c_no_more_unanswerable_answered']]}",
        f"- **Met: {yes[cr['met']]}**", "",
        f"**Per question:** better {p['better']} · same {p['same']} · worse {p['worse']}"
        + (f" · unlabelled {p['unlabelled']}" if p["unlabelled"] else ""), "",
        res["note"], "",
        "| Question | Type | v1 | v2 | Change |", "|---|---|---|---|---|",
    ]
    for r in p["rows"]:
        def show(label, refused):
            return f"{label or '—'}{' (refused)' if refused else ''}"
        lines.append(f"| {r['id']} | {r['type']} | {show(r['v1'], r['v1_refused'])} | {show(r['v2'], r['v2_refused'])} | {r['change']} |")
    return "\n".join(lines) + "\n"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    run1, run2 = Path(sys.argv[1]), Path(sys.argv[2])
    res = compare(run1, run2)
    out = ROOT / "eval" / "results" / f"compare-{run1.name}-vs-{run2.name}"
    out.mkdir(parents=True, exist_ok=True)
    (out / "compare.json").write_text(json.dumps(res, indent=2), encoding="utf-8")
    md = to_markdown(res)
    (out / "compare.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"Saved {out}")


if __name__ == "__main__":
    main()
