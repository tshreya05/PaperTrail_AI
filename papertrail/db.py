"""SQLite storage: workspaces, documents, chunks, runs, and the LLM response cache."""

import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from papertrail.config import get_settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS workspaces (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    filename TEXT NOT NULL,
    title TEXT,
    n_pages INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (workspace_id, sha256)
);
CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL,
    page INTEGER NOT NULL,
    section TEXT,
    text TEXT NOT NULL,
    token_count INTEGER NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_chunks_document ON chunks(document_id, ordinal);
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL,
    question TEXT NOT NULL,
    mode TEXT NOT NULL,
    config_json TEXT NOT NULL,
    retrieved_json TEXT,
    answer_json TEXT,
    claims_json TEXT,
    evidence_json TEXT,
    latency_ms INTEGER,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS llm_cache (
    key TEXT PRIMARY KEY,
    response_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
-- Publication date, venue and authors read from a paper's first pages (papertrail.ingest.details).
CREATE TABLE IF NOT EXISTS document_details (
    document_id TEXT PRIMARY KEY REFERENCES documents(id) ON DELETE CASCADE,
    version INTEGER NOT NULL,
    details_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
-- Saved chats: each question asked in the reading view, with the full response shown for it.
CREATE TABLE IF NOT EXISTS conversations (
    id TEXT PRIMARY KEY,
    workspace_id TEXT NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    title TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversation_turns (
    id TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations(id) ON DELETE CASCADE,
    seq INTEGER NOT NULL,
    question TEXT NOT NULL,
    kind TEXT NOT NULL,  -- "answer" or "map"
    data_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS conversation_turns_by_conversation ON conversation_turns (conversation_id, seq);
CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


def get_meta(conn: sqlite3.Connection, key: str) -> str | None:
    row = conn.execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
    return row[0] if row else None


def set_meta(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute("INSERT INTO meta (key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_id() -> str:
    return uuid.uuid4().hex


def connect(db_path: Path | None = None) -> sqlite3.Connection:
    path = Path(db_path or get_settings().db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Wait up to 30 s for another connection's write to finish (default 5 s) before failing.
    conn = sqlite3.connect(path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def init_db(db_path: Path | None = None) -> None:
    with connect(db_path) as conn:
        conn.executescript(SCHEMA)


@contextmanager
def session(db_path: Path | None = None) -> Iterator[sqlite3.Connection]:
    conn = connect(db_path)
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


# --- Workspaces -------------------------------------------------------------


def create_workspace(conn: sqlite3.Connection, name: str) -> dict:
    row = {"id": new_id(), "name": name, "created_at": now()}
    conn.execute("INSERT INTO workspaces VALUES (:id, :name, :created_at)", row)
    return row


def list_workspaces(conn: sqlite3.Connection) -> list[dict]:
    return [dict(r) for r in conn.execute("SELECT * FROM workspaces ORDER BY created_at")]


def get_workspace(conn: sqlite3.Connection, workspace_id: str) -> dict | None:
    r = conn.execute("SELECT * FROM workspaces WHERE id = ?", (workspace_id,)).fetchone()
    return dict(r) if r else None


# --- Documents and chunks ---------------------------------------------------


def chunk_id(document_id: str, ordinal: int) -> str:
    """Stable, readable chunk ID: the same document always yields the same IDs."""
    return f"{document_id}:{ordinal:04d}"


def find_document_by_sha(conn: sqlite3.Connection, workspace_id: str, sha256: str) -> dict | None:
    r = conn.execute(
        "SELECT * FROM documents WHERE workspace_id = ? AND sha256 = ?", (workspace_id, sha256)
    ).fetchone()
    return dict(r) if r else None


def insert_document(
    conn: sqlite3.Connection,
    *,
    workspace_id: str,
    filename: str,
    title: str,
    n_pages: int,
    sha256: str,
    chunks: list[dict],
) -> dict:
    """Insert a document and its chunks in one transaction. Each chunk dict has
    ordinal, page, section, text, token_count."""
    doc = {
        "id": new_id(),
        "workspace_id": workspace_id,
        "filename": filename,
        "title": title,
        "n_pages": n_pages,
        "sha256": sha256,
        "created_at": now(),
    }
    conn.execute(
        "INSERT INTO documents VALUES (:id, :workspace_id, :filename, :title, :n_pages, :sha256, :created_at)",
        doc,
    )
    conn.executemany(
        "INSERT INTO chunks VALUES (?, ?, ?, ?, ?, ?, ?)",
        [
            (chunk_id(doc["id"], c["ordinal"]), doc["id"], c["ordinal"], c["page"], c["section"], c["text"], c["token_count"])
            for c in chunks
        ],
    )
    return {**doc, "n_chunks": len(chunks)}


_DOC_WITH_COUNT = """
SELECT d.*, (SELECT COUNT(*) FROM chunks c WHERE c.document_id = d.id) AS n_chunks
FROM documents d
"""


def get_document(conn: sqlite3.Connection, document_id: str) -> dict | None:
    r = conn.execute(_DOC_WITH_COUNT + " WHERE d.id = ?", (document_id,)).fetchone()
    return dict(r) if r else None


def list_documents(conn: sqlite3.Connection, workspace_id: str) -> list[dict]:
    rows = conn.execute(_DOC_WITH_COUNT + " WHERE d.workspace_id = ? ORDER BY d.created_at", (workspace_id,))
    return [dict(r) for r in rows]


def get_chunks(conn: sqlite3.Connection, document_id: str) -> list[dict]:
    rows = conn.execute("SELECT * FROM chunks WHERE document_id = ? ORDER BY ordinal", (document_id,))
    return [dict(r) for r in rows]


def get_chunks_by_ids(conn: sqlite3.Connection, ids: list[str]) -> list[dict]:
    """Chunks with their document title and filename, in the order of `ids`."""
    if not ids:
        return []
    marks = ",".join("?" * len(ids))
    rows = conn.execute(
        f"""SELECT c.*, d.title AS document_title, d.filename
            FROM chunks c JOIN documents d ON d.id = c.document_id
            WHERE c.id IN ({marks})""",
        ids,
    )
    by_id = {r["id"]: dict(r) for r in rows}
    return [by_id[i] for i in ids if i in by_id]


def get_abstract_chunk(conn: sqlite3.Connection, document_id: str) -> dict | None:
    """The first chunk of a section named Abstract, else the document's first chunk
    (some layouts do not mark the abstract as a heading)."""
    r = conn.execute(
        "SELECT * FROM chunks WHERE document_id = ? AND LOWER(section) LIKE 'abstract%' ORDER BY ordinal LIMIT 1",
        (document_id,),
    ).fetchone() or conn.execute(
        "SELECT * FROM chunks WHERE document_id = ? ORDER BY ordinal LIMIT 1", (document_id,)
    ).fetchone()
    return dict(r) if r else None


def delete_document(conn: sqlite3.Connection, document_id: str) -> bool:
    return conn.execute("DELETE FROM documents WHERE id = ?", (document_id,)).rowcount > 0


def delete_workspace(conn: sqlite3.Connection, workspace_id: str) -> list[dict] | None:
    """Delete a workspace with its documents, chunks and runs, within the caller's transaction
    (db.session commits only if nothing fails, so a failure leaves everything in place).
    Returns the deleted documents (id, sha256) for the caller to clean up outside SQLite,
    or None if the workspace does not exist."""
    if get_workspace(conn, workspace_id) is None:
        return None
    docs = [dict(r) for r in conn.execute("SELECT id, sha256 FROM documents WHERE workspace_id = ?", (workspace_id,))]
    conn.execute("DELETE FROM runs WHERE workspace_id = ?", (workspace_id,))
    conn.execute("DELETE FROM chunks WHERE document_id IN (SELECT id FROM documents WHERE workspace_id = ?)", (workspace_id,))
    conn.execute("DELETE FROM documents WHERE workspace_id = ?", (workspace_id,))
    conn.execute("DELETE FROM workspaces WHERE id = ?", (workspace_id,))
    return docs


def sha256_in_use(conn: sqlite3.Connection, sha256: str) -> bool:
    """True if any document (in any workspace) still uses the stored file with this hash."""
    return conn.execute("SELECT 1 FROM documents WHERE sha256 = ? LIMIT 1", (sha256,)).fetchone() is not None


# --- Runs -------------------------------------------------------------------


def log_run(
    conn: sqlite3.Connection,
    *,
    workspace_id: str,
    question: str,
    mode: str,
    config: dict,
    retrieved=None,
    answer=None,
    claims=None,
    evidence=None,
    latency_ms: int | None = None,
) -> str:
    run_id = new_id()

    def dump(v):
        return None if v is None else json.dumps(v)

    conn.execute(
        "INSERT INTO runs VALUES (?,?,?,?,?,?,?,?,?,?,?)",
        (
            run_id,
            workspace_id,
            question,
            mode,
            json.dumps(config),
            dump(retrieved),
            dump(answer),
            dump(claims),
            dump(evidence),
            latency_ms,
            now(),
        ),
    )
    return run_id


# --- LLM cache --------------------------------------------------------------


def cache_get(conn: sqlite3.Connection, key: str) -> dict | None:
    r = conn.execute("SELECT response_json FROM llm_cache WHERE key = ?", (key,)).fetchone()
    return json.loads(r["response_json"]) if r else None


def cache_put(conn: sqlite3.Connection, key: str, response: dict) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO llm_cache VALUES (?, ?, ?)", (key, json.dumps(response), now())
    )
