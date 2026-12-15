"""Validate the evaluation sheet (eval/questions.csv) and optionally freeze it.

    python eval/validate_questions.py            # check and report
    python eval/validate_questions.py --freeze   # check, then write eval/questions.lock

Checks: required columns, question types, unique ids, paper PDFs exist under
eval/papers/<id>/<id>.pdf, every evidence phrase is found in its paper (same matcher the
system uses), evidence/evidence_paper line up, stance format, and the type mix.
Rows whose id starts with "EX" are examples and are skipped.

The lock records a SHA-256 of the sheet; the evaluation harness calls `check_lock()` and
refuses to run on labels that changed after freezing.
"""

import csv
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SHEET = ROOT / "eval" / "questions.csv"
LOCK = ROOT / "eval" / "questions.lock"


def use_sheet(path: str | Path) -> None:
    """Point the module at another question sheet; its lock is the same name with .lock."""
    global SHEET, LOCK
    SHEET = Path(path).resolve()
    LOCK = SHEET.with_suffix(".lock")
PAPERS = ROOT / "eval" / "papers"

COLUMNS = ["id", "type", "question", "papers", "expected_answer", "evidence", "evidence_paper", "expected_stances", "notes"]
TYPES = {"single": 35, "multi": 20, "contradiction": 10, "unanswerable": 10}  # targets
STANCES = {"supporting", "contradicting", "not_addressing"}


def split_list(cell: str) -> list[str]:
    return [x.strip() for x in (cell or "").split("|") if x.strip()]


def pdf_path(arxiv_id: str) -> Path:
    return PAPERS / arxiv_id / f"{arxiv_id}.pdf"


@lru_cache
def paper_text(arxiv_id: str) -> tuple[str, tuple[str, ...]]:
    """Full text and chunk texts of a paper, parsed and chunked exactly as ingestion does."""
    sys.path.insert(0, str(ROOT))
    from papertrail.config import get_settings
    from papertrail.ingest.chunk import approx_counter, chunk_paragraphs
    from papertrail.ingest.parse import parse_pdf

    doc = parse_pdf(pdf_path(arxiv_id))
    s = get_settings()
    chunks = chunk_paragraphs(doc.paragraphs, max_tokens=s.chunk_tokens, overlap=s.chunk_overlap, count=approx_counter)
    return " ".join(p.text for p in doc.paragraphs), tuple(c.text for c in chunks)


def canon_paper(pid: str) -> str:
    """Undo Excel's habit of reading arXiv IDs as numbers ("1901.02860" saved as "1901.0286").

    An ID with a PDF folder is returned as is; otherwise the folder whose ID has the same
    numeric value is returned. Unknown IDs are returned unchanged (the validator reports them)."""
    if pdf_path(pid).exists() or not PAPERS.exists():
        return pid
    try:
        value = float(pid)
    except ValueError:
        return pid
    for folder in PAPERS.iterdir():
        try:
            if folder.is_dir() and float(folder.name) == value:
                return folder.name
        except ValueError:
            continue
    return pid


def _canon_cell(cell: str, with_stance: bool = False) -> str:
    items = []
    for item in split_list(cell):
        if with_stance:
            pid, sep, stance = item.partition("=")
            items.append(f"{canon_paper(pid.strip())}{sep}{stance.strip()}")
        else:
            items.append(canon_paper(item))
    return " | ".join(items)


def load_rows() -> list[dict]:
    """Example rows (id EX...) are skipped. Paper IDs mangled by Excel are repaired on load."""
    with open(SHEET, encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        missing = [c for c in COLUMNS if c not in (reader.fieldnames or [])]
        if missing:
            sys.exit(f"Sheet is missing columns: {missing}")
        rows = [r for r in reader if (r.get("id") or "").strip() and not r["id"].strip().upper().startswith("EX")]
    for r in rows:
        r["papers"] = _canon_cell(r["papers"])
        r["evidence_paper"] = _canon_cell(r["evidence_paper"])
        r["expected_stances"] = _canon_cell(r["expected_stances"], with_stance=True)
    return rows


def validate(rows: list[dict]) -> tuple[list[str], list[str]]:
    sys.path.insert(0, str(ROOT))
    from papertrail.answer.quotes import quote_in

    errors, warnings = [], []
    ids = Counter(r["id"].strip() for r in rows)
    for dup, n in ids.items():
        if n > 1:
            errors.append(f"{dup}: id used {n} times")

    for r in rows:
        rid, kind = r["id"].strip(), r["type"].strip().lower()
        papers = split_list(r["papers"])
        evidence, ev_papers = split_list(r["evidence"]), split_list(r["evidence_paper"])
        if kind not in TYPES:
            errors.append(f"{rid}: type {r['type']!r} is not one of {sorted(TYPES)}")
        if not r["question"].strip():
            errors.append(f"{rid}: question is empty")
        if not papers:
            errors.append(f"{rid}: no papers listed")
        for pid in set(papers) | set(ev_papers):
            if not pdf_path(pid).exists():
                errors.append(f"{rid}: no PDF for paper {pid} (expected {pdf_path(pid).relative_to(ROOT)})")

        if kind == "unanswerable":
            if evidence:
                errors.append(f"{rid}: unanswerable questions should have no evidence")
        else:
            if not r["expected_answer"].strip():
                errors.append(f"{rid}: expected_answer is empty")
            if not evidence:
                errors.append(f"{rid}: evidence is empty")
            if len(evidence) != len(ev_papers):
                errors.append(f"{rid}: {len(evidence)} evidence phrase(s) but {len(ev_papers)} evidence_paper(s); list one paper per phrase")
            for phrase, pid in zip(evidence, ev_papers):
                if not pdf_path(pid).exists():
                    continue
                if len(phrase.split()) < 4:
                    warnings.append(f"{rid}: evidence {phrase!r} is very short; 5-25 words is easier to locate reliably")
                full, chunks = paper_text(pid)
                if not quote_in(phrase, full):
                    errors.append(f"{rid}: evidence not found in {pid}: {phrase!r} (copy it exactly from the PDF)")
                elif not any(quote_in(phrase, c) for c in chunks):
                    warnings.append(f"{rid}: evidence in {pid} spans two chunks; citation scoring may miss it: {phrase[:60]!r}")
            if kind == "multi" and len(set(papers)) < 2:
                errors.append(f"{rid}: multi questions need 2+ papers")

        stances = split_list(r["expected_stances"])
        if kind == "contradiction":
            if len(stances) < 2:
                errors.append(f"{rid}: contradiction questions need a stance for 2+ papers")
            seen = {}
            for item in stances:
                pid, _, stance = item.partition("=")
                pid, stance = pid.strip(), stance.strip()
                if stance not in STANCES:
                    errors.append(f"{rid}: stance {item!r} must look like 1706.03762=supporting")
                elif not pdf_path(pid).exists():
                    errors.append(f"{rid}: stance names unknown paper {pid}")
                seen[pid] = stance
            if seen and len(set(seen.values()) - {"not_addressing"}) < 2:
                warnings.append(f"{rid}: no supporting-vs-contradicting split; is it really a contradiction question?")
        elif stances:
            warnings.append(f"{rid}: expected_stances is only used for contradiction questions")
    return errors, warnings


def fingerprint() -> str:
    """SHA-256 of the sheet with Windows line endings, whatever the file has: git checks the
    sheet out with Linux line endings elsewhere (e.g. Colab), and the locks were made on Windows."""
    data = SHEET.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    return hashlib.sha256(data).hexdigest()


def check_lock() -> dict:
    """For the evaluation harness: return the lock, or exit if labels changed after freezing."""
    if not LOCK.exists():
        sys.exit(f"{LOCK.name} not found: validate and freeze {SHEET.name} first.")
    lock = json.loads(LOCK.read_text(encoding="utf-8"))
    if lock["sha256"] != fingerprint():
        sys.exit(f"{SHEET.name} changed after it was frozen. Labels must not change after freezing.")
    return lock


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    if "--sheet" in sys.argv:  # e.g. --sheet eval/questions_v2.csv (lock: eval/questions_v2.lock)
        use_sheet(sys.argv[sys.argv.index("--sheet") + 1])
    rows = load_rows()
    errors, warnings = validate(rows)
    mix = Counter(r["type"].strip().lower() for r in rows)
    per_paper = Counter(pid for r in rows for pid in split_list(r["papers"]))

    print(f"{len(rows)} questions (examples skipped)")
    for kind, target in TYPES.items():
        print(f"  {kind:14s} {mix.get(kind, 0):3d} / target ~{target}")
    available = sorted(p.name for p in PAPERS.iterdir() if p.is_dir() and pdf_path(p.name).exists()) if PAPERS.exists() else []
    unused = [p for p in available if per_paper.get(p, 0) == 0]
    thin = [p for p in available if per_paper.get(p, 0) == 1]
    print(f"  papers used: {len(per_paper)} of {len(available)} available")
    if unused:
        print(f"  not used yet: {', '.join(unused)}")
    if thin:
        print(f"  used only once: {', '.join(thin)}")
    for w in warnings:
        print(f"WARNING {w}")
    for e in errors:
        print(f"ERROR   {e}")
    print(f"\n{len(errors)} error(s), {len(warnings)} warning(s)")

    drafts = [r["id"].strip() for r in rows if "AI DRAFT" in (r.get("notes") or "")]
    if drafts:
        print(f"Not yet reviewed ({len(drafts)}): {', '.join(drafts)}")

    if "--freeze" in sys.argv:
        if errors:
            sys.exit("Not frozen: fix the errors first.")
        if drafts:
            sys.exit("Not frozen: some rows are still AI drafts; review them and mark them 'reviewed' first.")
        if not rows:
            sys.exit("Not frozen: the sheet has no questions yet.")
        lock = {
            "sha256": fingerprint(),
            "frozen_at": datetime.now(timezone.utc).isoformat(),
            "questions": len(rows),
            "by_type": dict(mix),
        }
        LOCK.write_text(json.dumps(lock, indent=2), encoding="utf-8")
        print(f"Frozen: {LOCK.relative_to(ROOT)} (sha256 {lock['sha256'][:12]}...)")
    sys.exit(1 if errors else 0)


if __name__ == "__main__":
    main()
