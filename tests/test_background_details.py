"""Paper details (authors included) are read in the background after upload, out of the way of questions."""

import threading
import time

import pytest

from papertrail import activity, db
from papertrail.ingest import background, details as D
from tests.test_details import paper


@pytest.fixture
def fake_model(monkeypatch):
    """A model that names Grace Hopper, counts its calls and records which thread made them."""
    from papertrail import llm
    from papertrail.ingest.details import AuthorsOut

    calls: list[str] = []

    def fake(*a, **k):
        calls.append(threading.current_thread().name)
        return AuthorsOut(authors=["Grace Hopper"])

    monkeypatch.setattr(llm, "complete_json", fake)
    return calls


@pytest.fixture
def on(monkeypatch):
    from papertrail.config import get_settings

    monkeypatch.setattr(get_settings(), "background_details", True)
    monkeypatch.setattr(activity, "QUIET_SECONDS", 0.0)
    background._set(state="idle", done=0, total=0)  # progress is per process; an earlier test may have left some


def upload(api, ws, path):
    with path.open("rb") as f:
        r = api.post(f"/workspaces/{ws}/documents", files={"file": (path.name, f, "application/pdf")})
    assert r.status_code == 201, r.text
    return r.json()["id"]


def test_authors_are_read_after_upload_so_the_first_question_is_instant(api, tmp_path, fake_model, on):
    ws = api.post("/workspaces", json={"name": "w"}).json()["id"]
    upload(api, ws, paper(tmp_path / "b.pdf", "Beta Models", ["Grace Hopper", "arXiv:2104.09864v5 [cs.CL] 8 Nov 2023"]))
    assert background.wait()
    assert fake_model == ["paper-details"]  # read once, by the background worker

    a = api.post(f"/workspaces/{ws}/ask", json={"question": "Who wrote these papers?"}).json()
    assert '"Beta Models" is by Grace Hopper.' in a["final_answer"]
    assert fake_model == ["paper-details"]  # the question made no model call


def test_papers_uploaded_before_are_read_at_start(api, tmp_path, fake_model, monkeypatch):
    ws = api.post("/workspaces", json={"name": "w"}).json()["id"]
    doc = upload(api, ws, paper(tmp_path / "b.pdf", "Beta Models", ["Grace Hopper"]))
    assert fake_model == []  # the worker was off during upload

    from papertrail.config import get_settings

    monkeypatch.setattr(get_settings(), "background_details", True)
    monkeypatch.setattr(activity, "QUIET_SECONDS", 0.0)
    assert background.schedule_missing() == 1
    assert background.wait()
    with db.session() as conn:
        assert D.load(conn, doc).authors == ["Grace Hopper"]
    assert background.schedule_missing() == 0  # nothing left to read


def test_worker_waits_while_a_question_uses_the_model(api, tmp_path, fake_model, on):
    ws = api.post("/workspaces", json={"name": "w"}).json()["id"]
    with activity.foreground():  # a question's model call is running
        upload(api, ws, paper(tmp_path / "b.pdf", "Beta Models", ["Grace Hopper"]))
        time.sleep(0.6)
        assert fake_model == []
    assert background.wait()
    assert fake_model == ["paper-details"]


def test_model_outage_stops_the_worker_and_questions_retry(api, tmp_path, monkeypatch, on):
    from papertrail import llm
    from papertrail.ingest.details import AuthorsOut

    calls = []

    def down(*a, **k):
        calls.append(1)
        raise ConnectionError("down")

    monkeypatch.setattr(llm, "complete_json", down)
    ws = api.post("/workspaces", json={"name": "w"}).json()["id"]
    upload(api, ws, paper(tmp_path / "a.pdf", "Alpha Networks", ["Kim Lee"]))
    assert background.wait()
    assert calls == [1]

    monkeypatch.setattr(llm, "complete_json", lambda *a, **k: AuthorsOut(authors=["Kim Lee"]))
    a = api.post(f"/workspaces/{ws}/ask", json={"question": "Who wrote Alpha Networks?"}).json()
    assert '"Alpha Networks" is by Kim Lee.' in a["final_answer"]  # read on demand, as before


def test_a_paper_is_never_read_twice_at_once(api, tmp_path, monkeypatch):
    """A question arriving while the worker reads the same paper waits for it instead of asking the model again."""
    from papertrail import llm
    from papertrail.ingest.details import AuthorsOut

    calls = []

    def slow(*a, **k):
        calls.append(1)
        time.sleep(0.4)
        return AuthorsOut(authors=["Grace Hopper"])

    monkeypatch.setattr(llm, "complete_json", slow)
    ws = api.post("/workspaces", json={"name": "w"}).json()["id"]
    doc_id = upload(api, ws, paper(tmp_path / "b.pdf", "Beta Models", ["Grace Hopper"]))

    def read():
        with db.session() as conn:
            D.complete_one(conn, db.get_document(conn, doc_id), authors=True)

    threads = [threading.Thread(target=read) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert calls == [1]


def test_activity_counts_foreground_model_calls_only():
    activity.touch()
    assert not activity.idle(quiet=60)
    with activity.foreground():
        assert not activity.idle(quiet=0)
    assert activity.idle(quiet=0)

    seen = []

    def worker():
        activity.mark_background_thread()
        with activity.foreground():
            seen.append(activity.idle(quiet=0))

    t = threading.Thread(target=worker)
    t.start()
    t.join()
    assert seen == [True]  # the background thread's own call does not count


def test_health_reports_background_progress(api, tmp_path, monkeypatch, on):
    from papertrail import llm
    from papertrail.ingest.details import AuthorsOut

    release = threading.Event()

    def held(*a, **k):
        release.wait(5)
        return AuthorsOut(authors=["Grace Hopper"])

    monkeypatch.setattr(llm, "complete_json", held)
    assert api.get("/health").json()["details"] == {"state": "idle", "done": 0, "total": 0}
    ws = api.post("/workspaces", json={"name": "w"}).json()["id"]
    upload(api, ws, paper(tmp_path / "a.pdf", "Alpha Networks", ["Kim Lee"]))
    upload(api, ws, paper(tmp_path / "b.pdf", "Beta Models", ["Grace Hopper"]))
    deadline = time.time() + 5
    while api.get("/health").json()["details"]["state"] != "reading" and time.time() < deadline:
        time.sleep(0.05)
    d = api.get("/health").json()["details"]
    assert d["state"] == "reading" and d["total"] == 2 and d["done"] == 0
    release.set()
    assert background.wait()
    assert api.get("/health").json()["details"] == {"state": "idle", "done": 0, "total": 0}


def test_health_reports_a_model_outage(api, tmp_path, monkeypatch, on):
    from papertrail import llm

    def down(*a, **k):
        raise ConnectionError("down")

    monkeypatch.setattr(llm, "complete_json", down)
    ws = api.post("/workspaces", json={"name": "w"}).json()["id"]
    upload(api, ws, paper(tmp_path / "a.pdf", "Alpha Networks", ["Kim Lee"]))
    assert background.wait()
    assert api.get("/health").json()["details"]["state"] == "model_down"
