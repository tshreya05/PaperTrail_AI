"""Score an evaluation run against the frozen labels.

    python eval/metrics.py RUN_DIR                  # automatic metrics -> metrics.json, metrics.md
    python eval/metrics.py RUN_DIR --export-labels  # write blind hand-labelling sheets
    (fill them in, then run the first command again: hand-label metrics are added)

Automatic metrics (from evidence phrases written before the run):
- refusal: unanswerable questions refused; answerable questions wrongly refused
- retrieval recall@k: evidence phrases found in the retrieved chunks
- citation evidence hit: the answer cites a chunk that contains the evidence (a proxy
  for citation accuracy; the hand labels below are the real measure)
- verifier label counts, and answers that become refusals with verification on
- stance accuracy for contradiction questions (exact, wrong direction, false disagreement)
- latency

Hand-label metrics (non-circular, see PLAN.md §5): each drafted claim is labelled by a
person who does not see the verifier's verdict. From that:
- unsupported-claim rate with verification off (all drafted claims) and on (kept claims)
- supported claims wrongly removed by verification
- verifier precision / recall for flagging unsupported claims
- answer correctness against the expected answers
"""

import csv
import json
import random
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "eval"))

import validate_questions as vq  # noqa: E402
from papertrail.answer.quotes import quote_in  # noqa: E402

ANSWERABLE = {"single", "multi"}


def ratio(n: int, d: int) -> dict:
    return {"n": n, "of": d, "rate": round(n / d, 3) if d else None}


def evidence_of(row: dict) -> list[str]:
    return vq.split_list(row.get("evidence", ""))


def refusal_metrics(records: list[dict], rows: dict) -> dict:
    unans = [r for r in records if r["type"] == "unanswerable"]
    ans = [r for r in records if r["type"] in ANSWERABLE]
    return {
        "unanswerable_refused": ratio(sum(r["refused"] for r in unans), len(unans)),
        "answerable_wrongly_refused": ratio(sum(r["refused"] for r in ans), len(ans)),
    }


def retrieval_metrics(records: list[dict], rows: dict) -> dict:
    phrases_found = phrases_total = q_all = q_any = 0
    ans = [r for r in records if r["type"] in ANSWERABLE]
    for r in ans:
        ev = evidence_of(rows[r["id"]])
        hits = [any(quote_in(e, c["text"]) for c in r["retrieved"]) for e in ev]
        phrases_found += sum(hits)
        phrases_total += len(hits)
        q_all += bool(hits) and all(hits)
        q_any += any(hits)
    return {
        "evidence_phrases_retrieved": ratio(phrases_found, phrases_total),
        "questions_all_evidence_retrieved": ratio(q_all, len(ans)),
        "questions_any_evidence_retrieved": ratio(q_any, len(ans)),
    }


def citation_metrics(records: list[dict], rows: dict) -> dict:
    answered = [r for r in records if r["type"] in ANSWERABLE and not r["refused"]]
    q_hit = q_all = cited = cited_with_ev = 0
    for r in answered:
        ev = evidence_of(rows[r["id"]])
        per_phrase = [any(quote_in(e, c["text"]) for c in r["citations"]) for e in ev]
        q_hit += any(per_phrase)
        q_all += bool(per_phrase) and all(per_phrase)
        for c in r["citations"]:
            cited += 1
            cited_with_ev += any(quote_in(e, c["text"]) for e in ev)
    return {
        "answers_citing_evidence": ratio(q_hit, len(answered)),
        "answers_citing_all_evidence": ratio(q_all, len(answered)),
        "citations_containing_evidence": ratio(cited_with_ev, cited),
        "note": "Proxy: a citation without the evidence phrase can still support its claim. Hand labels are the real measure.",
    }


def verifier_metrics(records: list[dict]) -> dict:
    answered = [r for r in records if r["mode"] == "answer" and not r["refused"]]
    claims = [c for r in answered for c in r.get("claims", [])]
    labels = {lab: sum(c["label"] == lab for c in claims) for lab in ("supported", "unsupported", "contradicted")}
    became_refusal = sum(1 for r in answered if r.get("answer_verified", "").startswith("An answer was drafted, but none"))
    fully = sum(1 for r in answered if r.get("verification", {}).get("all_supported"))
    return {
        "claims": len(claims),
        "labels": labels,
        "answers_fully_supported": ratio(fully, len(answered)),
        "answers_refused_when_verification_on": ratio(became_refusal, len(answered)),
        "note": "Verifier's own labels: descriptive only. They must not be used as the measure of correctness.",
    }


def stance_metrics(records: list[dict], rows: dict) -> dict:
    pairs = exact = wrong_dir = false_dis = missed_dis = 0
    q_perfect = 0
    maps = [r for r in records if r["mode"] == "evidence_map"]
    per_question = []
    for r in maps:
        expected = {}
        for item in vq.split_list(rows[r["id"]]["expected_stances"]):
            pid, _, stance = item.partition("=")
            expected[pid.strip()] = stance.strip()
        got = {s["paper"]: s["stance"] for s in r["stances"]}
        correct = 0
        for pid, exp in expected.items():
            g = got.get(pid, "missing")
            pairs += 1
            ok = g == exp
            exact += ok
            correct += ok
            wrong_dir += {g, exp} == {"supporting", "contradicting"}
            false_dis += g == "contradicting" and exp != "contradicting"
            missed_dis += exp == "contradicting" and g != "contradicting"
        q_perfect += correct == len(expected)
        per_question.append({"id": r["id"], "correct": correct, "of": len(expected)})
    return {
        "pairs_exact": ratio(exact, pairs),
        "wrong_direction": ratio(wrong_dir, pairs),
        "false_disagreement": ratio(false_dis, pairs),
        "missed_disagreement": ratio(missed_dis, pairs),
        "questions_all_stances_correct": ratio(q_perfect, len(maps)),
        "per_question": per_question,
    }


def latency_metrics(records: list[dict]) -> dict:
    out = {}
    for kind in ("single", "multi", "unanswerable", "contradiction"):
        secs = [r["latency_ms"] / 1000 for r in records if r["type"] == kind]
        if secs:
            out[kind] = {"median_s": round(statistics.median(secs)), "max_s": round(max(secs)), "n": len(secs)}
    out["total_minutes"] = round(sum(r["latency_ms"] for r in records) / 60000, 1)
    return out


# --- Hand labels ------------------------------------------------------------


def export_labels(run_dir: Path, records: list[dict], rows: dict, seed: int = 0) -> None:
    """Blind sheets: claims (verifier verdict hidden, shuffled) and answers (vs expected)."""
    items = []
    for r in records:
        if r["mode"] != "answer" or r["refused"]:
            continue
        cites = {c["n"]: c for c in r["citations"]}
        for c in r.get("claims", []):
            passages = " || ".join(f"[p{cites[n]['page']} {cites[n]['paper']}] {cites[n]['text']}" for n in c["citations"] if n in cites)
            items.append({"key": f"{r['id']}:{c['id']}", "question": r["question"], "claim": c["text"], "cited_passages": passages or "(no citation)"})
    random.Random(seed).shuffle(items)
    with open(run_dir / "label_claims.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["key", "question", "claim", "cited_passages", "supported", "notes"])
        for it in items:
            w.writerow([it["key"], it["question"], it["claim"], it["cited_passages"], "", ""])
    with open(run_dir / "label_answers.csv", "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "question", "expected_answer", "system_answer", "correct", "notes"])
        for r in records:
            if r["mode"] == "answer" and r["type"] in ANSWERABLE:
                w.writerow([r["id"], r["question"], rows[r["id"]]["expected_answer"], r["answer"], "", ""])
    print(f"Wrote {run_dir / 'label_claims.csv'} ({len(items)} claims) and {run_dir / 'label_answers.csv'}")
    print("Fill 'supported' with yes/no (judge the claim against the cited passages only),")
    print("and 'correct' with yes/partial/no. The verifier's verdicts are deliberately not shown.")


def _read_labels(path: Path, key: str, col: str) -> dict:
    if not path.exists():
        return {}
    with open(path, encoding="utf-8-sig", newline="") as f:
        return {r[key].strip(): r[col].strip().lower() for r in csv.DictReader(f) if r.get(col, "").strip()}


def hand_label_metrics(run_dir: Path, records: list[dict], rows_by_id: dict | None = None) -> dict | None:
    claim_labels = _read_labels(run_dir / "label_claims.csv", "key", "supported")
    answer_labels = _read_labels(run_dir / "label_answers.csv", "id", "correct")
    if not claim_labels and not answer_labels:
        return None
    out = {}
    if claim_labels:
        rows = []
        for r in records:
            if r["mode"] != "answer" or r["refused"]:
                continue
            for c in r.get("claims", []):
                human = claim_labels.get(f"{r['id']}:{c['id']}")
                if human in ("yes", "no"):
                    rows.append((human == "yes", c["label"] == "supported"))
        kept = [h for h, v in rows if v]
        flagged = [h for h, v in rows if not v]
        true_unsupported = [h for h, _ in rows if not h]
        out["claims_labelled"] = len(rows)
        out["unsupported_rate_verification_off"] = ratio(sum(not h for h, _ in rows), len(rows))
        out["unsupported_rate_verification_on"] = ratio(sum(not h for h in kept), len(kept))
        out["supported_claims_wrongly_removed"] = ratio(sum(flagged), sum(h for h, _ in rows))
        out["verifier_precision_flagging_unsupported"] = ratio(sum(not h for h in flagged), len(flagged))
        out["verifier_recall_flagging_unsupported"] = ratio(sum(not h for h, v in rows if not v), len(true_unsupported))
    if answer_labels:
        normalized = {k: normalize_answer_label(v) for k, v in answer_labels.items()}
        unrecognized = sorted(k for k, v in normalized.items() if v is None)
        vals = [v for v in normalized.values() if v is not None]
        out["answers_labelled"] = len(vals)
        out["answers_correct"] = ratio(vals.count("yes"), len(vals))
        out["answers_partially_correct"] = ratio(vals.count("partial"), len(vals))
        out["answers_wrong"] = ratio(vals.count("no"), len(vals))
        if unrecognized:
            out["answer_labels_unrecognized"] = unrecognized

        # Among answers actually given (not refused), and by whether the evidence reached the model.
        by_id = {r["id"]: r for r in records}
        given = [normalized[k] for k in normalized if normalized[k] and k in by_id and not by_id[k]["refused"]]
        out["answers_given"] = len(given)
        out["answers_given_correct"] = ratio(given.count("yes"), len(given))
        out["answers_given_partially_correct"] = ratio(given.count("partial"), len(given))
        out["answers_given_wrong"] = ratio(given.count("no"), len(given))
        if rows_by_id:
            groups: dict[str, list[str]] = {"all_evidence_retrieved": [], "not_all_evidence_retrieved": []}
            for qid, label in normalized.items():
                rec, row = by_id.get(qid), rows_by_id.get(qid)
                if not label or rec is None or row is None or rec["mode"] != "answer":
                    continue
                ev = evidence_of(row)
                full = bool(ev) and all(any(quote_in(e, c["text"]) for c in rec["retrieved"]) for e in ev)
                outcome = "refused" if rec["refused"] else label
                groups["all_evidence_retrieved" if full else "not_all_evidence_retrieved"].append(outcome)
            for g, outcomes in groups.items():
                out[f"{g}_correct"] = ratio(outcomes.count("yes"), len(outcomes))
                out[f"{g}_refused"] = ratio(outcomes.count("refused"), len(outcomes))
    return out


ANSWER_LABELS = {
    "yes": "yes", "correct": "yes", "right": "yes", "y": "yes",
    "partial": "partial", "partially correct": "partial", "partly correct": "partial", "partially": "partial",
    "no": "no", "wrong": "no", "incorrect": "no", "system answer wrong": "no", "n": "no",
}


def normalize_answer_label(value: str) -> str | None:
    """Accept the author's wording ("correct", "partially correct", "system answer wrong") as yes/partial/no."""
    return ANSWER_LABELS.get(" ".join(value.strip().lower().split()))


def score(run_dir: Path) -> dict:
    records = [json.loads(x) for x in (run_dir / "outputs.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    rows = {r["id"].strip(): r for r in vq.load_rows()}
    config = json.loads((run_dir / "config.json").read_text(encoding="utf-8"))
    m = {
        "run": run_dir.name,
        "reportable": config.get("reportable", False),
        "post_eval": config.get("post_eval", False),
        "labels_sha256": config.get("lock", {}).get("sha256"),
        "model": config["settings"]["llm_model"],
        "questions_scored": len(records),
        "refusal": refusal_metrics(records, rows),
        "retrieval": retrieval_metrics(records, rows),
        "citations": citation_metrics(records, rows),
        "verifier": verifier_metrics(records),
        "stances": stance_metrics(records, rows),
        "latency": latency_metrics(records),
    }
    hand = hand_label_metrics(run_dir, records, rows)
    if hand:
        m["hand_labels"] = hand
    return m


def to_markdown(m: dict) -> str:
    def fmt(x):
        return "-" if not x or x.get("rate") is None else f"{x['n']}/{x['of']} ({x['rate']:.0%})"

    lines = [f"# Metrics — {m['run']}", "",
             f"Model `{m['model']}` · {m['questions_scored']} questions · labels sha256 `{(m['labels_sha256'] or 'UNFROZEN')[:12]}`"
             + ("" if m["reportable"] else " · **UNFROZEN: not for reporting**")
             + (" · **POST-EVALUATION run: report separately from the official result**" if m.get("post_eval") else ""), "",
             "| Metric | Value |", "|---|---|"]
    rows = [
        ("Unanswerable questions refused", m["refusal"]["unanswerable_refused"]),
        ("Answerable questions wrongly refused", m["refusal"]["answerable_wrongly_refused"]),
        ("Evidence phrases retrieved (recall@k)", m["retrieval"]["evidence_phrases_retrieved"]),
        ("Answers citing the evidence (proxy)", m["citations"]["answers_citing_evidence"]),
        ("Citations containing evidence (proxy)", m["citations"]["citations_containing_evidence"]),
        ("Answers fully supported (verifier's own labels)", m["verifier"]["answers_fully_supported"]),
        ("Answers refused with verification on", m["verifier"]["answers_refused_when_verification_on"]),
        ("Stance pairs exact", m["stances"]["pairs_exact"]),
        ("Stance wrong direction", m["stances"]["wrong_direction"]),
        ("False disagreement", m["stances"]["false_disagreement"]),
    ]
    for name, val in rows:
        lines.append(f"| {name} | {fmt(val)} |")
    h = m.get("hand_labels")
    if h:
        lines += ["", "**Hand labels (blind)**", "", "| Metric | Value |", "|---|---|"]
        for k, v in h.items():
            if isinstance(v, dict):
                lines.append(f"| {k.replace('_', ' ')} | {fmt(v)} |")
    lines += ["", f"Total run time: {m['latency']['total_minutes']} min"]
    return "\n".join(lines) + "\n"


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    run_dir = Path(sys.argv[1])
    sheet = json.loads((run_dir / "config.json").read_text(encoding="utf-8")).get("sheet")
    if sheet:  # runs on another question set (e.g. eval/questions_v2.csv) are scored against it
        vq.use_sheet(ROOT / sheet if not Path(sheet).is_absolute() else sheet)
    if "--export-labels" in sys.argv:
        records = [json.loads(x) for x in (run_dir / "outputs.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
        export_labels(run_dir, records, {r["id"].strip(): r for r in vq.load_rows()})
        return
    m = score(run_dir)
    (run_dir / "metrics.json").write_text(json.dumps(m, indent=2), encoding="utf-8")
    md = to_markdown(m)
    (run_dir / "metrics.md").write_text(md, encoding="utf-8")
    print(md)


if __name__ == "__main__":
    main()
