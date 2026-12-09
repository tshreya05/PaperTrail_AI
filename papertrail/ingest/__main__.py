"""Inspect how a PDF is parsed and chunked.

    python -m papertrail.ingest path/to/paper.pdf [--full]
"""

import argparse
import sys

from papertrail.config import get_settings
from papertrail.ingest.chunk import chunk_paragraphs, tokenizer_counter
from papertrail.ingest.parse import parse_pdf


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--full", action="store_true", help="print full chunk text")
    args = ap.parse_args()

    sys.stdout.reconfigure(encoding="utf-8")
    s = get_settings()
    doc = parse_pdf(args.pdf)
    chunks = chunk_paragraphs(
        doc.paragraphs,
        max_tokens=s.chunk_tokens,
        overlap=s.chunk_overlap,
        count=tokenizer_counter(s.embedding_model),
    )
    toks = [c.token_count for c in chunks] or [0]
    print(f"{doc.title} | {doc.n_pages} pages | {len(chunks)} chunks | tokens min/avg/max "
          f"{min(toks)}/{sum(toks) // len(toks)}/{max(toks)}\n")
    for c in chunks:
        body = c.text if args.full else c.text[:90] + ("..." if len(c.text) > 90 else "")
        print(f"#{c.ordinal:03d} p{c.page:<3} {c.token_count:3d}t  [{c.section or '-'}]\n      {body}")


if __name__ == "__main__":
    main()
