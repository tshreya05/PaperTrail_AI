"""Saved chats: create, append, list, reopen, delete; deleted with their workspace."""

ANSWER = {"question": "What is attention?", "refused": False, "final_answer": "Attention weighs words [1].", "citations": []}


def ws(api, name="w"):
    return api.post("/workspaces", json={"name": name}).json()["id"]


def test_a_chat_is_saved_turn_by_turn_and_reopened(api):
    w = ws(api)
    r = api.post(f"/workspaces/{w}/conversations", json={"question": "What is attention?", "data": ANSWER})
    assert r.status_code == 201, r.text
    chat = r.json()
    assert chat["title"] == "What is attention?" and chat["n_turns"] == 1

    assert api.post(f"/conversations/{chat['id']}/turns",
                    json={"question": "Who wrote it?", "data": {**ANSWER, "question": "Who wrote it?"}}).status_code == 201
    assert api.post(f"/conversations/{chat['id']}/turns",
                    json={"question": "Compare papers", "kind": "map", "data": {"papers": []}}).status_code == 201

    full = api.get(f"/conversations/{chat['id']}").json()
    assert [(t["question"], t["kind"]) for t in full["turns"]] == [
        ("What is attention?", "answer"), ("Who wrote it?", "answer"), ("Compare papers", "map")]
    assert full["turns"][0]["data"] == ANSWER  # stored exactly as received
    assert full["n_turns"] == 3


def test_list_is_newest_first_and_per_workspace(api):
    w, other = ws(api), ws(api, "other")
    first = api.post(f"/workspaces/{w}/conversations", json={"question": "First", "data": ANSWER}).json()
    second = api.post(f"/workspaces/{w}/conversations", json={"question": "Second", "data": ANSWER}).json()
    api.post(f"/workspaces/{other}/conversations", json={"question": "Elsewhere", "data": ANSWER})
    assert [c["title"] for c in api.get(f"/workspaces/{w}/conversations").json()] == ["Second", "First"]
    api.post(f"/conversations/{first['id']}/turns", json={"question": "More", "data": ANSWER})  # used again: moves up
    assert [c["id"] for c in api.get(f"/workspaces/{w}/conversations").json()] == [first["id"], second["id"]]


def test_long_questions_make_short_titles(api):
    w = ws(api)
    chat = api.post(f"/workspaces/{w}/conversations", json={"question": "why " * 100, "data": ANSWER}).json()
    assert len(chat["title"]) == 120 and chat["title"].endswith("…")


def test_delete_and_missing(api):
    w = ws(api)
    chat = api.post(f"/workspaces/{w}/conversations", json={"question": "q", "data": ANSWER}).json()
    assert api.delete(f"/conversations/{chat['id']}").status_code == 204
    assert api.get(f"/conversations/{chat['id']}").status_code == 404
    assert api.post(f"/conversations/{chat['id']}/turns", json={"question": "q", "data": ANSWER}).status_code == 404
    assert api.delete(f"/conversations/{chat['id']}").status_code == 404
    assert api.get("/workspaces/nope/conversations").status_code == 404


def test_bad_turns_are_rejected(api):
    w = ws(api)
    assert api.post(f"/workspaces/{w}/conversations", json={"question": " ", "data": ANSWER}).status_code == 422
    assert api.post(f"/workspaces/{w}/conversations", json={"question": "q", "kind": "x", "data": ANSWER}).status_code == 422


def test_chats_are_deleted_with_their_workspace(api):
    w = ws(api)
    chat = api.post(f"/workspaces/{w}/conversations", json={"question": "q", "data": ANSWER}).json()
    assert api.delete(f"/workspaces/{w}").status_code == 204
    assert api.get(f"/conversations/{chat['id']}").status_code == 404
