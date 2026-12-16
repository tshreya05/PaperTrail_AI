"""Stopping a running request: the model stops mid-answer, nothing is saved, the client is told."""

import json
import threading
import time
from contextlib import contextmanager
from types import SimpleNamespace

import pytest

from papertrail import cancel, llm
from papertrail.answer import generate
from papertrail.config import get_settings
from tests.test_ask_stream import CHUNKS, REPLY, events


class FakeOllama:
    """Ollama, faked. Unstreamed calls answer REPLY at once. Streamed calls send REPLY in small
    pieces; `stop_after` pieces in they stop the request, as the Stop button would while the
    model is writing. With `think`, nothing is sent until the connection is closed: the model is
    still reading a long prompt. `closed` records that the connection was closed."""

    def __init__(self, stop_after: int | None = None, request_id: str = "r1", think: bool = False):
        self.stop_after, self.request_id, self.think = stop_after, request_id, think
        self.sent = 0
        self.closed = threading.Event()
        self.calls = []

    def chat(self, stream=False, **request):
        self.calls.append(False)
        return SimpleNamespace(message=SimpleNamespace(content=json.dumps(REPLY)))

    @contextmanager
    def post_stream(self, request):
        self.calls.append(True)
        yield self._lines(json.dumps(REPLY)), self.closed.set
        self.closed.set()

    def _lines(self, text):
        if self.think:
            self.closed.wait(10)  # blocked, as a socket read is, until the connection is closed
            raise ConnectionResetError("connection closed")
        for i in range(0, len(text), 10):
            if self.stop_after is not None and self.sent == self.stop_after:
                cancel.cancel(self.request_id)
            self.sent += 1
            yield json.dumps({"message": {"content": text[i:i + 10]}})


@pytest.fixture
def workspace(api):
    return api.post("/workspaces", json={"name": "w"}).json()["id"]


@pytest.fixture
def setup(monkeypatch):
    monkeypatch.setattr(generate, "retrieve", lambda conn, q, ws, k, *a, **kw: [dict(c) for c in CHUNKS])
    monkeypatch.setattr(get_settings(), "llm_cache", False)
    monkeypatch.setattr(get_settings(), "verify_claims", False)

    def use(fake):
        monkeypatch.setattr(llm, "client", lambda: fake)
        monkeypatch.setattr(llm, "_post_stream", fake.post_stream)
        return fake

    return use


def runs(api, ws):
    return api.get(f"/workspaces/{ws}/runs").json()


def test_stop_during_the_answer_stops_the_model_and_saves_nothing(api, workspace, setup):
    fake = setup(FakeOllama(stop_after=3))
    r = api.post(f"/workspaces/{workspace}/ask", json={"question": "Why scale?", "request_id": "r1"})
    assert r.status_code == 499 and r.json()["detail"] == "Stopped."
    assert fake.sent == 4 and fake.closed.is_set()  # stopped mid-answer: the stream was closed, not read to the end
    assert runs(api, workspace) == []  # a stopped question is not logged


def test_the_same_question_without_a_stop_is_answered_and_identical(api, workspace, setup):
    fake = setup(FakeOllama())
    streamed = api.post(f"/workspaces/{workspace}/ask", json={"question": "Why scale?", "request_id": "r2"}).json()
    assert fake.calls == [True]  # a stoppable request streams from the model
    fake = setup(FakeOllama())
    plain = api.post(f"/workspaces/{workspace}/ask", json={"question": "Why scale?"}).json()
    assert fake.calls == [False]  # without a request id (e.g. evaluation runs), the call is unchanged
    assert streamed["final_answer"] == plain["final_answer"] and not streamed["refused"]


def test_stop_while_the_model_reads_the_prompt_cuts_it_off_at_once(api, workspace, setup):
    """On CPU the model can read a long prompt for minutes before writing anything: a stop then
    must close the connection rather than wait for the first piece of output."""
    fake = setup(FakeOllama(think=True))
    threading.Timer(0.3, lambda: cancel.cancel("p1")).start()
    t = time.time()
    r = api.post(f"/workspaces/{workspace}/ask", json={"question": "Why scale?", "request_id": "p1"})
    assert r.status_code == 499 and fake.closed.is_set()
    assert time.time() - t < 3  # not the 10 s the fake would otherwise block


def test_stream_reports_a_stop_as_an_error_event(api, workspace, setup):
    setup(FakeOllama(stop_after=2, request_id="s1"))
    r = api.post(f"/workspaces/{workspace}/ask-stream", json={"question": "Why scale?", "request_id": "s1"})
    evs = events(r)
    assert evs[-1] == ("error", {"status": 499, "detail": "Stopped."})
    assert all(name != "result" for name, _ in evs)


def test_a_stop_that_arrives_before_the_request_starts_still_stops_it(api, workspace, setup):
    fake = setup(FakeOllama())
    assert api.post("/requests/early/cancel").json() == {"running": False}
    r = api.post(f"/workspaces/{workspace}/ask", json={"question": "Why scale?", "request_id": "early"})
    assert r.status_code == 499 and fake.calls == []  # no model call at all


def test_evidence_map_can_be_stopped(api, workspace, setup, monkeypatch):
    from papertrail.api import main

    def slow_map(*a, **k):
        cancel.cancel("m1")
        cancel.check()

    monkeypatch.setattr(main, "build_evidence_map", slow_map)
    r = api.post(f"/workspaces/{workspace}/evidence-map", json={"question": "Why scale?", "request_id": "m1"})
    assert r.status_code == 499


def test_a_stop_is_not_swallowed_by_error_handlers():
    assert not issubclass(cancel.Cancelled, Exception)  # `except Exception` (e.g. "authors could not be read") lets it through


def test_tokens_belong_to_their_own_request_and_thread():
    seen = []
    with cancel.request("a") as token:
        assert cancel.current() is token and cancel.cancel("a") is True
        with pytest.raises(cancel.Cancelled):
            cancel.check()
        t = threading.Thread(target=lambda: seen.append(cancel.current()))
        t.start()
        t.join()
    assert seen == [None] and cancel.current() is None
    cancel.check()  # outside a request: nothing to stop
