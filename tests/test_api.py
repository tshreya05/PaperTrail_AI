def test_health(api):
    r = api.get("/health")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


def test_workspace_roundtrip(api):
    created = api.post("/workspaces", json={"name": "Demo"}).json()
    assert api.get(f"/workspaces/{created['id']}").json()["name"] == "Demo"
    assert len(api.get("/workspaces").json()) == 1
    assert api.get("/workspaces/missing").status_code == 404


def test_llm_retries_bad_json_then_caches(api, monkeypatch):
    from types import SimpleNamespace

    from pydantic import BaseModel

    from papertrail import llm

    class Answer(BaseModel):
        answer: str

    replies = iter(['{"answer": "Par', '{"answer": "Paris"}'])
    calls = []

    class FakeClient:
        def chat(self, **request):
            calls.append(request)
            return SimpleNamespace(message=SimpleNamespace(content=next(replies)))

    monkeypatch.setattr(llm, "client", lambda: FakeClient())
    assert llm.complete_json("sys", "Capital of France?", Answer).answer == "Paris"
    assert len(calls) == 2  # first reply was truncated JSON, so it retried
    assert calls[0]["format"] == Answer.model_json_schema()
    assert llm.complete_json("sys", "Capital of France?", Answer).answer == "Paris"
    assert len(calls) == 2  # second call served from the SQLite cache
