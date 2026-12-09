"""Download the evaluation papers listed in eval/PAPERS.md from arXiv (PDFs are not committed).

    python eval/download_papers.py
"""

import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PAPERS = ROOT / "eval" / "papers"


def main() -> None:
    ids = re.findall(r"^\| \d+ \| (\d{4}\.\d{4,5})", (ROOT / "eval" / "PAPERS.md").read_text(encoding="utf-8"), re.M)
    for pid in ids:
        dest = PAPERS / pid / f"{pid}.pdf"
        if dest.exists():
            continue
        dest.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(f"https://arxiv.org/pdf/{pid}", headers={"User-Agent": "papertrail-eval/0.1"})
        data = urllib.request.urlopen(req, timeout=180).read()
        if not data.startswith(b"%PDF"):
            sys.exit(f"{pid}: not a PDF response")
        dest.write_bytes(data)
        print(f"{pid}: {len(data):,} bytes")
        time.sleep(1)  # be polite to arxiv.org
    print(f"{len(ids)} papers listed; all present in {PAPERS.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
