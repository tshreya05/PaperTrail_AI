"""Ingestion: validate a PDF, parse and chunk it, and store it in a workspace.

Uploading the same file twice to one workspace returns the existing document.
The original PDF is kept under data/files/ so the UI can show cited pages later.
"""

import hashlib
import sqlite3
from dataclasses import dataclass

import pymupdf

from papertrail import db
from papertrail.config import get_settings
from papertrail.ingest.chunk import TokenCounter, chunk_paragraphs, tokenizer_counter
from papertrail.ingest.parse import has_text_layer, parse_pdf_bytes
from papertrail.retrieval.search import add_vectors, embed_chunks

MIN_CHUNKS = 1
SCANNED_PDF_MESSAGE = (
    "This PDF has no text layer (it looks scanned). PaperTrail needs text-based PDFs; OCR is not supported."
)


class IngestError(ValueError):
    """The file cannot be ingested; the message is safe to show to the user."""


@dataclass
class IngestResult:
    document: dict
    duplicate: bool


def get_counter() -> TokenCounter:
    return tokenizer_counter(get_settings().embedding_model)


def ingest_pdf(conn: sqlite3.Connection, workspace_id: str, filename: str, data: bytes) -> IngestResult:
    if not data:
        raise IngestError("The file is empty.")
    max_mb = get_settings().max_upload_mb  # the API rejects larger uploads earlier, with 413
    if len(data) > max_mb * 1024 * 1024:
        raise IngestError(f"The file is larger than {max_mb} MB.")
    if not data.startswith(b"%PDF"):
        raise IngestError("The file is not a PDF.")

    sha = hashlib.sha256(data).hexdigest()
    existing = db.find_document_by_sha(conn, workspace_id, sha)
    if existing:
        return IngestResult(db.get_document(conn, existing["id"]), duplicate=True)

    try:
        parsed = parse_pdf_bytes(data)
    except (pymupdf.FileDataError, RuntimeError) as e:
        raise IngestError(f"The PDF could not be read: {e}") from e

    if not has_text_layer(parsed):
        raise IngestError(SCANNED_PDF_MESSAGE)  # before anything is written or embedded

    s = get_settings()
    chunks = chunk_paragraphs(
        parsed.paragraphs, max_tokens=s.chunk_tokens, overlap=s.chunk_overlap, count=get_counter()
    )
    if len(chunks) < MIN_CHUNKS:
        raise IngestError(
            "No text was found in this PDF. Scanned or image-only PDFs are not supported."
        )

    files_dir = s.data_dir / "files"
    files_dir.mkdir(parents=True, exist_ok=True)
    (files_dir / f"{sha}.pdf").write_bytes(data)

    rows = [
        {"ordinal": c.ordinal, "page": c.page, "section": c.section, "text": c.text, "token_count": c.token_count}
        for c in chunks
    ]
    # Embed before the first database write: embedding is slow (about a minute per paper with
    # bge-m3 on CPU), and SQLite's write lock, held from the first INSERT to the commit, would
    # make every other write in that time fail with "database is locked". If embedding fails,
    # nothing has been written.
    vectors = embed_chunks(rows)

    # A first paper in an empty index records which model builds it (papertrail.retrieval.reindex);
    # an older index without a record is left for the API's start-up check to re-index.
    first_in_index = conn.execute("SELECT 1 FROM chunks LIMIT 1").fetchone() is None
    document = db.insert_document(
        conn,
        workspace_id=workspace_id,
        filename=filename,
        title=parsed.title or filename,
        n_pages=parsed.n_pages,
        sha256=sha,
        chunks=rows,
    )
    stored = db.get_chunks(conn, document["id"])  # same order as `rows` (by ordinal)
    assert [c["ordinal"] for c in stored] == [r["ordinal"] for r in rows]
    # If storing the vectors fails, the exception aborts the SQLite transaction too, so the
    # database never holds a document that cannot be retrieved.
    add_vectors(workspace_id, stored, vectors)
    if first_in_index and db.get_meta(conn, "embedding_model") is None:
        db.set_meta(conn, "embedding_model", s.embedding_model)
    return IngestResult(document, duplicate=False)
