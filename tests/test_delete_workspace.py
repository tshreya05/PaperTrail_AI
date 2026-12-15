"""DELETE /workspaces/{id}: rows, runs, vectors and unshared PDF files go; shared files stay."""

import pymupdf
import pytest

from papertrail import db
from papertrail.api import main
from papertrail.config import get_settings
from papertrail.retrieval import search
from tests.test_documents import upload, workspace


def other_pdf(path):
    d = pymupdf.open()
    page = d.new_page()
    page.insert_text((72, 72), "Second Paper", fontsize=16)
    page.insert_text((72, 100), "Convolutions can replace attention in translation models.", fontsize=10)
    d.save(path)
    return path


def vectors(ws: str) -> int:
    return search.get_store(search.get_embedder().dim).count(ws)


def files_dir():
    return get_settings().data_dir / "files"


@pytest.fixture
def two_workspaces(api, tiny_pdf, tmp_path):
    """A holds tiny.pdf and second.pdf; B holds the same tiny.pdf (same sha256, so one stored file)."""
    a, b = workspace(api), workspace(api)
    a_tiny = upload(api, a, tiny_pdf).json()
    a_other = upload(api, a, other_pdf(tmp_path / "second.pdf")).json()
    b_tiny = upload(api, b, tiny_pdf).json()
    assert a_tiny["sha256"] == b_tiny["sha256"] and a_tiny["id"] != b_tiny["id"]
    with db.session() as conn:
        db.log_run(conn, workspace_id=a, question="qa", mode="answer", config={})
        db.log_run(conn, workspace_id=b, question="qb", mode="answer", config={})
    return {"a": a, "b": b, "a_tiny": a_tiny, "a_other": a_other, "b_tiny": b_tiny}


def counts(ws: str) -> dict:
    with db.session() as conn:
        one = lambda sql: conn.execute(sql, (ws,)).fetchone()[0]  # noqa: E731
        return {
            "workspace": one("SELECT COUNT(*) FROM workspaces WHERE id = ?"),
            "documents": one("SELECT COUNT(*) FROM documents WHERE workspace_id = ?"),
            "chunks": one("SELECT COUNT(*) FROM chunks c JOIN documents d ON d.id = c.document_id WHERE d.workspace_id = ?"),
            "runs": one("SELECT COUNT(*) FROM runs WHERE workspace_id = ?"),
        }


def test_delete_workspace_removes_rows_runs_vectors_and_unshared_files(api, two_workspaces):
    w = two_workspaces
    before_b = counts(w["b"])
    assert counts(w["a"])["chunks"] > 0 and vectors(w["a"]) > 0
    tiny_file = files_dir() / f"{w['a_tiny']['sha256']}.pdf"
    other_file = files_dir() / f"{w['a_other']['sha256']}.pdf"
    assert tiny_file.exists() and other_file.exists()

    assert api.delete(f"/workspaces/{w['a']}").status_code == 204

    assert counts(w["a"]) == {"workspace": 0, "documents": 0, "chunks": 0, "runs": 0}
    assert vectors(w["a"]) == 0
    assert api.get(f"/workspaces/{w['a']}").status_code == 404
    assert api.get(f"/documents/{w['a_other']['id']}").status_code == 404
    assert not other_file.exists()  # used only by A
    assert tiny_file.exists()  # B's document still uses the same file

    # B is untouched.
    assert counts(w["b"]) == before_b and vectors(w["b"]) > 0
    assert [d["id"] for d in api.get(f"/workspaces/{w['b']}/documents").json()] == [w["b_tiny"]["id"]]

    # Deleting B as well removes the now-unused shared file.
    assert api.delete(f"/workspaces/{w['b']}").status_code == 204
    assert not tiny_file.exists() and vectors(w["b"]) == 0


def test_unknown_workspace_is_404(api):
    assert api.delete("/workspaces/missing").status_code == 404
    ws = workspace(api)
    assert api.delete(f"/workspaces/{ws}").status_code == 204  # an empty workspace
    assert api.delete(f"/workspaces/{ws}").status_code == 404  # already gone


def test_failure_part_way_leaves_the_workspace_intact(api, two_workspaces, monkeypatch):
    w = two_workspaces
    before = counts(w["a"])
    n_vectors = vectors(w["a"])
    real = db.delete_workspace

    def fails_after_deleting(conn, workspace_id):
        real(conn, workspace_id)  # rows deleted in the open transaction...
        raise RuntimeError("disk full")  # ...then a failure before commit

    monkeypatch.setattr(db, "delete_workspace", fails_after_deleting)
    with pytest.raises(RuntimeError):
        api.delete(f"/workspaces/{w['a']}")
    assert counts(w["a"]) == before  # rolled back: nothing half-deleted
    assert vectors(w["a"]) == n_vectors  # cleanup never ran
    assert (files_dir() / f"{w['a_other']['sha256']}.pdf").exists()


def test_vector_cleanup_failure_still_leaves_sqlite_consistent(api, two_workspaces, monkeypatch):
    """Vectors and files are removed after the commit: if that fails, SQLite is already fully deleted."""
    w = two_workspaces

    def boom(document_id):
        raise RuntimeError("qdrant unavailable")

    monkeypatch.setattr(main, "remove_document", boom)
    with pytest.raises(RuntimeError):
        api.delete(f"/workspaces/{w['a']}")
    assert counts(w["a"]) == {"workspace": 0, "documents": 0, "chunks": 0, "runs": 0}


def test_document_delete_uses_the_same_cleanup(api, two_workspaces):
    w = two_workspaces
    tiny_file = files_dir() / f"{w['a_tiny']['sha256']}.pdf"
    other_file = files_dir() / f"{w['a_other']['sha256']}.pdf"
    assert api.delete(f"/documents/{w['a_tiny']['id']}").status_code == 204
    assert tiny_file.exists()  # still used by B
    assert api.delete(f"/documents/{w['a_other']['id']}").status_code == 204
    assert not other_file.exists()
    assert vectors(w["a"]) == 0 and vectors(w["b"]) > 0
