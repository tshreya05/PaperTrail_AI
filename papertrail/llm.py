"""Thin wrapper around the LLM provider (local Ollama).

Every pipeline step (answering, claim splitting, verification, stance labelling) calls
`complete_json`, which returns a validated Pydantic object. Swapping models for evaluation
means changing `PAPERTRAIL_LLM_MODEL`, nothing else.
"""

import hashlib
import json
import time
from typing import TypeVar

import ollama
from pydantic import BaseModel, ValidationError

from papertrail import activity, db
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

    key = hashlib.sha256(json.dumps(request, sort_keys=True).encode()).hexdigest()
    if s.llm_cache:
        with db.session() as conn:
            cached = db.cache_get(conn, key)
        if cached is not None:
            return output.model_validate(cached)

    last_error: Exception | None = None
    for _ in range(max_retries + 1):
        try:
            with activity.foreground():  # background work waits while a question uses the model
                response = _chat_with_reconnect(request)
        except ollama.ResponseError as e:
            raise LLMError(f"Ollama error: {e.error}. Is the model pulled? Try: ollama pull {s.llm_model}") from e
        except ConnectionError as e:
            raise LLMError(f"Cannot reach Ollama at {s.ollama_host}. Is it running?") from e
        try:
            parsed = output.model_validate_json(response.message.content)
            break
        except ValidationError as e:  # e.g. output cut off by num_predict
            last_error = e
    else:
        raise LLMError(f"Model output did not match {output.__name__}: {last_error}")

    if s.llm_cache:
        with db.session() as conn:
            db.cache_put(conn, key, parsed.model_dump(mode="json"))
    return parsed
