"""Blind hand labels for two runs on the same questions (PLAN.md, v2 pre-registration).

Step 1, export: one answer sheet and one claim sheet covering both runs, rows shuffled,
the run hidden behind a random code. The key that maps codes to runs is written to a
separate file: do not open it before labelling is finished.
    python eval/blind_pair.py export <run_a> <run_b>

Step 2, split: after filling `correct` (yes/partial/no) and `supported` (yes/no), write
each run's label_answers.csv and label_claims.csv in the format metrics.py reads.
    python eval/blind_pair.py split <labels_folder>
Then score each run with eval/metrics.py as usual.

For a further run on the same questions, reuse labels for word-for-word identical answers
and claims and label only the rest (split then writes carried and new labels together):
    python eval/blind_pair.py carry <new_run> <labelled_run>...
"""

import csv
import json
import random
import secrets
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

import validate_questions as vq  # noqa: E402

ANSWERABLE = ("single", "multi")


def load_run(run_dir: Path) -> tuple[list[dict], dict]:
    config = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    records = [json.loads(x) for x in (run_dir / "outputs.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    return records, config


def answer_rows(records: list[dict], rows: dict) -> list[dict]:
    """Answerable questions, as metrics.py scores them (unanswerable ones are scored
    automatically by the refusal metric)."""
    out = []
    for r in records:
        if r["mode"] != "answer":
            continue
        if r["type"] in ANSWERABLE:
            shown = "(refused: the system said the papers do not answer this)" if r["refused"] else r["answer"]
            out.append({"id": r["id"], "question": r["question"],
                        "expected_answer": rows[r["id"]]["expected_answer"], "system_answer": shown})
    return out


def claim_rows(records: list[dict]) -> list[dict]:
    out = []
    for r in records:
        if r["mode"] != "answer" or r["refused"]:
            continue
        cites = {c["n"]: c for c in r["citations"]}
        for c in r.get("claims", []):
            passages = " || ".join(f"[p{cites[n]['page']} {cites[n]['paper']}] {cites[n]['text']}"
                                   for n in c["citations"] if n in cites)
            out.append({"key": f"{r['id']}:{c['id']}", "question": r["question"], "claim": c["text"],
                        "cited_passages": passages or "(no citation)"})
    return out


def export(run_a: Path, run_b: Path) -> None:
    runs = {"A": run_a, "B": run_b}
    loaded = {k: load_run(v) for k, v in runs.items()}
    sheets = {loaded[k][1].get("sheet") for k in runs}
    if len(sheets) != 1:
        sys.exit(f"The runs used different question sheets: {sheets}")
    sheet = sheets.pop()
    if sheet:
        vq.use_sheet(ROOT / sheet)
    rows = {r["id"].strip(): r for r in vq.load_rows()}

    rng = random.Random(secrets.randbits(64))
    answers, claims, key = [], [], {"runs": {k: str(v) for k, v in runs.items()}, "answers": {}, "claims": {}}
    for k, (records, _) in loaded.items():
        for a in answer_rows(records, rows):
            code = f"a{secrets.token_hex(3)}"
            key["answers"][code] = {"run": k, "id": a["id"]}
            answers.append({"code": code, **{f: a[f] for f in ("question", "expected_answer", "system_answer")}})
        for c in claim_rows(records):
            code = f"c{secrets.token_hex(3)}"
            key["claims"][code] = {"run": k, "key": c["key"]}
            claims.append({"code": code, **{f: c[f] for f in ("question", "claim", "cited_passages")}})
    rng.shuffle(answers)
    rng.shuffle(claims)

    out = ROOT / "eval" / "results" / f"blind-labels-{datetime.now():%Y%m%d-%H%M%S}"
    out.mkdir(parents=True)
    with open(out / "label_answers.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["code", "question", "expected_answer", "system_answer", "correct", "notes"])
        for a in answers:
            w.writerow([a["code"], a["question"], a["expected_answer"], a["system_answer"], "", ""])
    with open(out / "label_claims.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["code", "question", "claim", "cited_passages", "supported", "notes"])
        for c in claims:
            w.writerow([c["code"], c["question"], c["claim"], c["cited_passages"], "", ""])
    (out / "KEY-do-not-open-before-labelling.json").write_text(json.dumps(key, indent=2), encoding="utf-8")
    print(f"Wrote {out.relative_to(ROOT)}: {len(answers)} answers, {len(claims)} claims (both runs, shuffled).")
    print("Fill 'correct' with yes/partial/no (a refusal of an answerable question is 'no') and")
    print("'supported' with yes/no against the cited passages only. Then run:")
    print(f"  python eval/blind_pair.py split {out.relative_to(ROOT)}")


def _labels(run_dir: Path, name: str, key_field: str, match_fields: tuple, label_field: str) -> dict:
    with open(run_dir / f"{name}.csv", encoding="utf-8-sig", newline="") as f:
        return {(r[key_field].split(":")[0],) + tuple(r[m] for m in match_fields): r[label_field]
                for r in csv.DictReader(f) if r[label_field].strip()}


def carry(new_run: Path, labelled_runs: list[Path]) -> None:
    """Reuse labels for answers and claims that are word-for-word identical (same question,
    same text, same cited passages) to ones already labelled in earlier runs; put only the
    rest on a shuffled sheet. `split` writes carried and new labels together."""
    records, config = load_run(new_run)
    if config.get("sheet"):
        vq.use_sheet(ROOT / config["sheet"])
    rows = {r["id"].strip(): r for r in vq.load_rows()}
    old_a, old_c = {}, {}
    for d in labelled_runs:  # earlier runs first; a later run's label wins on a tie
        old_a.update(_labels(d, "label_answers", "id", ("system_answer",), "correct"))
        old_c.update(_labels(d, "label_claims", "key", ("claim", "cited_passages"), "supported"))

    key = {"runs": {"A": str(new_run)}, "answers": {}, "claims": {}, "carried_from": [str(d) for d in labelled_runs],
           "carried_answers": [], "carried_claims": []}
    answers, claims = [], []
    for a in answer_rows(records, rows):
        label = old_a.get((a["id"], a["system_answer"]))
        if label:
            key["carried_answers"].append({**a, "correct": label, "notes": "carried: identical to a labelled answer"})
        else:
            code = f"a{secrets.token_hex(3)}"
            key["answers"][code] = {"run": "A", "id": a["id"]}
            answers.append({"code": code, **{f: a[f] for f in ("question", "expected_answer", "system_answer")}})
    for c in claim_rows(records):
        label = old_c.get((c["key"].split(":")[0], c["claim"], c["cited_passages"]))
        if label:
            key["carried_claims"].append({**c, "supported": label, "notes": "carried: identical to a labelled claim"})
        else:
            code = f"c{secrets.token_hex(3)}"
            key["claims"][code] = {"run": "A", "key": c["key"]}
            claims.append({"code": code, **{f: c[f] for f in ("question", "claim", "cited_passages")}})
    rng = random.Random(secrets.randbits(64))
    rng.shuffle(answers)
    rng.shuffle(claims)

    out = ROOT / "eval" / "results" / f"blind-labels-{datetime.now():%Y%m%d-%H%M%S}"
    out.mkdir(parents=True)
    with open(out / "label_answers.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["code", "question", "expected_answer", "system_answer", "correct", "notes"])
        for a in answers:
            w.writerow([a["code"], a["question"], a["expected_answer"], a["system_answer"], "", ""])
    with open(out / "label_claims.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["code", "question", "claim", "cited_passages", "supported", "notes"])
        for c in claims:
            w.writerow([c["code"], c["question"], c["claim"], c["cited_passages"], "", ""])
    (out / "KEY-do-not-open-before-labelling.json").write_text(json.dumps(key, indent=2), encoding="utf-8")
    print(f"Carried {len(key['carried_answers'])} answer and {len(key['carried_claims'])} claim labels.")
    print(f"Wrote {out.relative_to(ROOT)}: {len(answers)} answers, {len(claims)} claims to label (shuffled).")
    print(f"Then run:  python eval/blind_pair.py split {out.relative_to(ROOT)}")


def split(folder: Path) -> None:
    key = json.loads((folder / "KEY-do-not-open-before-labelling.json").read_text(encoding="utf-8"))
    def sheet(name: str) -> Path:  # a filled copy saved as <name>_labelled.csv is preferred
        labelled = folder / f"{name}_labelled.csv"
        return labelled if labelled.exists() else folder / f"{name}.csv"

    with open(sheet("label_answers"), encoding="utf-8-sig", newline="") as f:
        answers = list(csv.DictReader(f))
    with open(sheet("label_claims"), encoding="utf-8-sig", newline="") as f:
        claims = list(csv.DictReader(f))
    blank = [a["code"] for a in answers if not a["correct"].strip()] + [c["code"] for c in claims if not c["supported"].strip()]
    if blank:
        print(f"Note: {len(blank)} row(s) are not labelled yet; they are left blank in the split sheets.")
    for run, run_dir in key["runs"].items():
        run_dir = Path(run_dir)
        with open(run_dir / "label_answers.csv", "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["id", "question", "expected_answer", "system_answer", "correct", "notes"])
            for a in answers:
                k = key["answers"][a["code"]]
                if k["run"] == run:
                    w.writerow([k["id"], a["question"], a["expected_answer"], a["system_answer"], a["correct"], a["notes"]])
            for a in key.get("carried_answers", []):
                w.writerow([a["id"], a["question"], a["expected_answer"], a["system_answer"], a["correct"], a["notes"]])
        with open(run_dir / "label_claims.csv", "w", encoding="utf-8-sig", newline="") as f:
            w = csv.writer(f)
            w.writerow(["key", "question", "claim", "cited_passages", "supported", "notes"])
            for c in claims:
                k = key["claims"][c["code"]]
                if k["run"] == run:
                    w.writerow([k["key"], c["question"], c["claim"], c["cited_passages"], c["supported"], c["notes"]])
            for c in key.get("carried_claims", []):
                w.writerow([c["key"], c["question"], c["claim"], c["cited_passages"], c["supported"], c["notes"]])
        print(f"Wrote labels for run {run}: {run_dir}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) == 4 and sys.argv[1] == "export":
        export(Path(sys.argv[2]), Path(sys.argv[3]))
    elif len(sys.argv) >= 4 and sys.argv[1] == "carry":
        carry(Path(sys.argv[2]), [Path(p) for p in sys.argv[3:]])
    elif len(sys.argv) == 3 and sys.argv[1] == "split":
        split(Path(sys.argv[2]))
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
