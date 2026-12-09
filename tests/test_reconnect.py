import sys
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from papertrail import llm

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "eval"))
import run_eval  # noqa: E402


class FlakyClient:
    def __init__(self, failures: int):
        self.failures, self.calls = failures, 0

    def chat(self, **request):
        self.calls += 1
        if self.calls <= self.failures:
            raise ConnectionError("refused")
        return SimpleNamespace(message=SimpleNamespace(content="{}"))


def test_chat_retries_then_succeeds(monkeypatch):
    fake = FlakyClient(failures=2)
    monkeypatch.setattr(llm, "client", lambda: fake)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    assert llm._chat_with_reconnect({}).message.content == "{}"
    assert fake.calls == 3


def test_chat_gives_up_after_retries(monkeypatch):
    fake = FlakyClient(failures=99)
    monkeypatch.setattr(llm, "client", lambda: fake)
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    with pytest.raises(ConnectionError):
        llm._chat_with_reconnect({})
    assert fake.calls == len(llm.RECONNECT_WAITS_S) + 1


class Tags:
    def __init__(self, names):
        self.names = names

    def json(self):
        return {"models": [{"name": n, "model": n} for n in self.names]}


def test_wait_for_ollama_ready_and_model_check(monkeypatch):
    monkeypatch.setattr(httpx, "get", lambda url, timeout=None: Tags(["qwen2.5:7b", "llama3.2:3b"]))
    run_eval.wait_for_ollama("http://x", "qwen2.5:7b")  # no exit
    with pytest.raises(SystemExit, match="ollama pull mistral"):
        run_eval.wait_for_ollama("http://x", "mistral")


def test_wait_for_ollama_waits_for_startup(monkeypatch):
    attempts = {"n": 0}

    def get(url, timeout=None):
        attempts["n"] += 1
        if attempts["n"] < 3:
            raise httpx.ConnectError("not yet")
        return Tags(["qwen2.5:7b"])

    monkeypatch.setattr(httpx, "get", get)
    monkeypatch.setattr(run_eval.time, "sleep", lambda s: None)
    run_eval.wait_for_ollama("http://x", "qwen2.5:7b")
    assert attempts["n"] == 3


def test_wait_for_ollama_times_out(monkeypatch):
    def down(url, timeout=None):
        raise httpx.ConnectError("down")

    monkeypatch.setattr(httpx, "get", down)
    monkeypatch.setattr(run_eval.time, "sleep", lambda s: None)
    with pytest.raises(SystemExit, match="not reachable"):
        run_eval.wait_for_ollama("http://x", "qwen2.5:7b", timeout_s=0)
