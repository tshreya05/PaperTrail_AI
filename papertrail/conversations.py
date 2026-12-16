"""Saved chats: the questions asked in the reading view and the responses shown for them.

The app saves each turn once it is answered, so a chat can be reopened later, read again and
continued with follow-up questions. The response is stored exactly as the app received it
(the /ask response, or an evidence map opened in the reading view); nothing is answered again.
Deleting a workspace deletes its chats.
"""

import json
import sqlite3

from papertrail import db

KINDS = ("answer", "map")
TITLE_CHARS = 120


def _title(question: str) -> str:
    q = " ".join(question.split())
    return q if len(q) <= TITLE_CHARS else q[: TITLE_CHARS - 1].rstrip() + "…"


def _summary(row: sqlite3.Row) -> dict:
    return {"id": row["id"], "workspace_id": row["workspace_id"], "title": row["title"],
            "created_at": row["created_at"], "updated_at": row["updated_at"], "n_turns": row["n_turns"]}


_SUMMARY = """SELECT c.*, (SELECT COUNT(*) FROM conversation_turns t WHERE t.conversation_id = c.id) AS n_turns
              FROM conversations c"""


def list_conversations(conn: sqlite3.Connection, workspace_id: str) -> list[dict]:
    """Newest activity first."""
    rows = conn.execute(_SUMMARY + " WHERE c.workspace_id = ? ORDER BY c.updated_at DESC, c.created_at DESC",
                        (workspace_id,))
    return [_summary(r) for r in rows]


def get_conversation(conn: sqlite3.Connection, conversation_id: str) -> dict | None:
    row = conn.execute(_SUMMARY + " WHERE c.id = ?", (conversation_id,)).fetchone()
    if row is None:
        return None
    turns = conn.execute("SELECT question, kind, data_json, created_at FROM conversation_turns "
                         "WHERE conversation_id = ? ORDER BY seq", (conversation_id,))
    return {**_summary(row), "turns": [{"question": t["question"], "kind": t["kind"], "data": json.loads(t["data_json"]),
                                        "created_at": t["created_at"]} for t in turns]}


def create_conversation(conn: sqlite3.Connection, workspace_id: str, question: str, kind: str, data: dict) -> dict:
    """A new chat, titled by its first question, holding that first turn."""
    conversation_id, now = db.new_id(), db.now()
    conn.execute("INSERT INTO conversations VALUES (?, ?, ?, ?, ?)",
                 (conversation_id, workspace_id, _title(question), now, now))
    add_turn(conn, conversation_id, question, kind, data)
    return get_conversation(conn, conversation_id)


def add_turn(conn: sqlite3.Connection, conversation_id: str, question: str, kind: str, data: dict) -> bool:
    """Append a turn; False if the chat does not exist."""
    if conn.execute("SELECT 1 FROM conversations WHERE id = ?", (conversation_id,)).fetchone() is None:
        return False
    now = db.now()
    seq = conn.execute("SELECT COALESCE(MAX(seq), 0) + 1 FROM conversation_turns WHERE conversation_id = ?",
                       (conversation_id,)).fetchone()[0]
    conn.execute("INSERT INTO conversation_turns VALUES (?, ?, ?, ?, ?, ?, ?)",
                 (db.new_id(), conversation_id, seq, question, kind, json.dumps(data), now))
    conn.execute("UPDATE conversations SET updated_at = ? WHERE id = ?", (now, conversation_id))
    return True


def delete_conversation(conn: sqlite3.Connection, conversation_id: str) -> bool:
    return conn.execute("DELETE FROM conversations WHERE id = ?", (conversation_id,)).rowcount > 0
