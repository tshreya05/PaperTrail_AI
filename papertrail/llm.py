"""Thin wrapper around the LLM provider (local Ollama).

Every pipeline step (answering, claim splitting, verification, stance labelling) calls
`complete_json`, which returns a validated Pydantic object. Swapping models for evaluation
means changing `PAPERTRAIL_LLM_MODEL`, nothing else.
"""

import hashlib
import http.client
import json
import socket
import time
import urllib.parse
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from typing import TypeVar

import ollama
from pydantic import BaseModel, ValidationError

from papertrail import activity, cancel, db
from papertrail.config import get_settings

T = TypeVar("T", bound=BaseModel)


class LLMError(RuntimeError):
    """The model did not return valid output after retries."""


_client: ollama.Client | None = None


def client() -> ollama.Client:
    global _client
    if _client is None:
        s = get_settings()
        _client = ollama.Client(host=s.ollama_host, timeout=s.llm_timeout_s)
    return _client


RECONNECT_WAITS_S = (5, 15, 30)  # Ollama restarting or still starting up after login


def _chat_with_reconnect(request: dict):
    """Call Ollama; on a connection failure wait and retry a few times before giving up."""
    for wait in (*RECONNECT_WAITS_S, None):
        try:
            return client().chat(**request)
        except ConnectionError:
            if wait is None:
                raise
            time.sleep(wait)


@contextmanager
def _post_stream(request: dict) -> Iterator[tuple[Iterator[str], Callable[[], None]]]:
    """POST /api/chat with streaming: (response lines, close). The connection is open before the
    request is sent, so `close` works from the start: Ollama sends nothing, not even headers,
    until its first word, and on CPU reading a long prompt takes minutes. `close` may be called
    from another thread: it shuts the socket down, which wakes the blocked read at once and tells
    Ollama the client has gone, so it stops."""
    s = get_settings()
    url = urllib.parse.urlsplit(s.ollama_host)
    conn = http.client.HTTPConnection(url.hostname or "localhost", url.port or 80, timeout=s.llm_timeout_s)
    try:
        conn.connect()
    except OSError as e:
        raise ConnectionError(str(e)) from e
    sock = conn.sock

    def close() -> None:
        try:
            sock.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass

    def lines() -> Iterator[str]:
        body = json.dumps({**request, "stream": True}).encode()
        conn.request("POST", (url.path.rstrip("/") or "") + "/api/chat", body=body,
                     headers={"Content-Type": "application/json"})
        resp = conn.getresponse()
        if resp.status != 200:
            raw = resp.read().decode(errors="replace")
            try:
                detail = json.loads(raw).get("error", raw)
            except ValueError:
                detail = raw
            raise ollama.ResponseError(detail, resp.status)
        buf = b""
        while data := resp.read1(65536):
            buf += data
            while b"\n" in buf:
                line, buf = buf.split(b"\n", 1)
                yield line.decode()
        if buf.strip():
            yield buf.decode()

    try:
        yield lines(), close
    finally:
        conn.close()


def _chat_cancellable(request: dict, token: cancel.Token) -> str:
    """The same request, streamed, so the Stop button can cut it off at once. Output is
    identical to the unstreamed call (same model, prompt and options)."""
    for wait in (*RECONNECT_WAITS_S, None):
        try:
            parts: list[str] = []
            with _post_stream(request) as (lines, close):
                forget = token.on_cancel(close)
                try:
                    for line in lines:
                        if token.cancelled:
                            raise cancel.Cancelled()
                        if not line.strip():
                            continue
                        chunk = json.loads(line)
                        if chunk.get("error"):
                            raise ollama.ResponseError(chunk["error"])
                        parts.append((chunk.get("message") or {}).get("content") or "")
                except (OSError, http.client.HTTPException):
                    if token.cancelled:  # our own close() broke the connection
                        raise cancel.Cancelled() from None
                    raise
                finally:
                    forget()
            if token.cancelled:
                raise cancel.Cancelled()
            return "".join(parts)
        except ConnectionError:
            if wait is None or token.cancelled:
                raise
            time.sleep(wait)
    raise AssertionError("unreachable")


def complete_json(
    system: str, user: str, output: type[T], *, schema: dict | None = None, max_retries: int = 1
) -> T:
    """Send one request and return the response parsed into `output`.

    Ollama constrains decoding to the JSON schema. Temperature 0 and a fixed seed keep
    evaluation runs repeatable; identical requests are served from the SQLite cache.
    `schema` overrides the schema derived from `output`, e.g. to restrict a field to an
    enum of allowed values; the result is still validated against `output`.
    """
    s = get_settings()
    request = {
        "model": s.llm_model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "format": schema or output.model_json_schema(),
        "options": {
            "temperature": s.llm_temperature,
            "seed": s.llm_seed,
            "num_ctx": s.llm_num_ctx,
            "num_predict": s.llm_max_tokens,
        },
    }

    cancel.check()  # a stopped request makes no more model calls
    key = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
    if s.llm_cache:
        with db.session() as conn:
            cached = db.cache_get(conn, key)
        if cached is not None:
            return output.model_validate(cached)

    last_error: Exception | None = None
    for _ in range(max_retries + 1):
        try:
            token = cancel.current()
            with activity.foreground():  # background work waits while a question uses the model
                if token is not None:  # a request the user can stop: stream, so it stops mid-answer
                    content = _chat_cancellable(request, token)
                else:
                    content = _chat_with_reconnect(request).message.content
        except ollama.ResponseError as e:
            raise LLMError(f"Ollama error: {e.error}. Is the model pulled? Try: ollama pull {s.llm_model}") from e
        except ConnectionError as e:
            raise LLMError(f"Cannot reach Ollama at {s.ollama_host}. Is it running?") from e
        try:
            parsed = output.model_validate_json(content)
            break
        except ValidationError as e:  # e.g. output cut off by num_predict
            last_error = e
    else:
        raise LLMError(f"Model output did not match {output.__name__}: {last_error}")

    if s.llm_cache:
        with db.session() as conn:
            db.cache_put(conn, key, parsed.model_dump(mode="json"))
    return parsed
