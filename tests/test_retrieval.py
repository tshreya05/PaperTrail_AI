from tests.test_documents import upload, workspace


def search(api, ws, question, **kw):
    r = api.post(f"/workspaces/{ws}/search", json={"question": question, **kw})
    assert r.status_code == 200, r.text
    return r.json()


def test_search_finds_relevant_chunk_with_metadata(api, tiny_pdf):
    ws = workspace(api)
    doc = upload(api, ws, tiny_pdf).json()
    hits = search(api, ws, "Why scale dot products by the square root of the key size?")
    top = hits[0]
    assert top["page"] == 2 and top["section"] == "2 Method > 2.1 Scaled Attention"
    assert top["document_id"] == doc["id"] and top["document_title"] == "A Tiny Test Paper"
    assert 0 < top["score"] <= 1
    assert [h["score"] for h in hits] == sorted((h["score"] for h in hits), reverse=True)


def test_search_is_scoped_to_workspace(api, tiny_pdf):
    a, b = workspace(api), workspace(api)
    upload(api, a, tiny_pdf)
    assert search(api, b, "attention") == []
    assert len(search(api, a, "attention")) == 2


def test_search_filtered_to_one_document_and_k(api, tiny_pdf, tmp_path):
    import pymupdf

    other = tmp_path / "other.pdf"
    d = pymupdf.open()
    page = d.new_page()
    page.insert_text((72, 72), "On Convolutions", fontsize=16)  # the title line is not indexed
    page.insert_text((72, 100), "Convolutional networks process images with filters.", fontsize=10)
    d.save(other)

    ws = workspace(api)
    tiny = upload(api, ws, tiny_pdf).json()
    conv = upload(api, ws, other).json()
    assert {h["document_id"] for h in search(api, ws, "attention", document_id=conv["id"])} == {conv["id"]}
    assert len(search(api, ws, "attention", k=1)) == 1
    assert {h["document_id"] for h in search(api, ws, "attention", k=10)} == {tiny["id"], conv["id"]}


def test_deleted_document_is_not_retrieved(api, tiny_pdf):
    ws = workspace(api)
    doc = upload(api, ws, tiny_pdf).json()
    api.delete(f"/documents/{doc['id']}")
    assert search(api, ws, "attention") == []


def test_search_missing_workspace_is_404(api):
    assert api.post("/workspaces/nope/search", json={"question": "x"}).status_code == 404
