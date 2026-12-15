from pathlib import Path

from tests.conftest import make_blank_pdf


def workspace(api) -> str:
    return api.post("/workspaces", json={"name": "Test"}).json()["id"]


def upload(api, ws: str, path: Path, name: str | None = None):
    with open(path, "rb") as f:
        return api.post(
            f"/workspaces/{ws}/documents",
            files={"file": (name or path.name, f, "application/pdf")},
        )


def test_upload_stores_document_and_chunks(api, tiny_pdf, tmp_path):
    ws = workspace(api)
    r = upload(api, ws, tiny_pdf)
    assert r.status_code == 201
    doc = r.json()
    assert doc["title"] == "A Tiny Test Paper"
    assert doc["n_pages"] == 2 and doc["n_chunks"] == 2 and doc["duplicate"] is False

    chunks = api.get(f"/documents/{doc['id']}/chunks").json()
    assert [(c["page"], c["section"]) for c in chunks] == [(1, "1 Introduction"), (2, "2 Method > 2.1 Scaled Attention")]
    assert chunks[0]["id"] == f"{doc['id']}:0000"

    assert [d["id"] for d in api.get(f"/workspaces/{ws}/documents").json()] == [doc["id"]]
    assert (tmp_path / "data" / "files" / f"{doc['sha256']}.pdf").exists()


def test_duplicate_upload_returns_existing(api, tiny_pdf):
    ws = workspace(api)
    first = upload(api, ws, tiny_pdf).json()
    again = upload(api, ws, tiny_pdf, name="renamed.pdf")
    assert again.status_code == 200
    assert again.json()["id"] == first["id"] and again.json()["duplicate"] is True
    assert len(api.get(f"/workspaces/{ws}/documents").json()) == 1


def test_same_file_in_two_workspaces_is_two_documents(api, tiny_pdf):
    a, b = workspace(api), workspace(api)
    assert upload(api, a, tiny_pdf).json()["id"] != upload(api, b, tiny_pdf).json()["id"]


def test_rejects_non_pdf_and_scanned_pdf(api, tmp_path):
    ws = workspace(api)
    txt = tmp_path / "notes.txt"
    txt.write_text("not a pdf")
    r = upload(api, ws, txt)
    assert r.status_code == 415 and r.json()["detail"] == "Only PDF files are supported."

    r = upload(api, ws, make_blank_pdf(tmp_path / "scan.pdf"))
    assert r.status_code == 422 and "no text layer" in r.json()["detail"]
    assert api.get(f"/workspaces/{ws}/documents").json() == []


def test_upload_to_missing_workspace_is_404(api, tiny_pdf):
    assert upload(api, "nope", tiny_pdf).status_code == 404


def test_delete_document_removes_chunks(api, tiny_pdf):
    ws = workspace(api)
    doc = upload(api, ws, tiny_pdf).json()
    assert api.delete(f"/documents/{doc['id']}").status_code == 204
    assert api.get(f"/documents/{doc['id']}").status_code == 404
    assert api.get(f"/workspaces/{ws}/documents").json() == []
    assert api.delete(f"/documents/{doc['id']}").status_code == 404
    # Re-uploading after delete works (no stale dedupe record).
    assert upload(api, ws, tiny_pdf).status_code == 201
