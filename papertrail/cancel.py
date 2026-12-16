"""Stopping a request that is still running: the app's Stop button.

A question can run for minutes on CPU. When the user stops it, closing the connection is not
enough: the model would keep writing the abandoned answer and the next question would wait
behind it. So each request may carry an id; POST /requests/{id}/cancel marks it cancelled, and
the request's model calls, which stream from Ollama while a request can be cancelled, are cut
off at once: the stop closes the connection to Ollama, which makes it stop, even while it is
still reading a long prompt (on CPU that alone can take minutes, before any output).

`Cancelled` derives from BaseException, like KeyboardInterrupt, so an `except Exception` that
turns a model failure into "could not read the authors" never swallows a stop.
"""

import threading
from collections import OrderedDict
from collections.abc import Iterator
from contextlib import contextmanager


class Cancelled(BaseException):
    """The request was stopped by the user."""


class Token:
    def __init__(self) -> None:
        self._event = threading.Event()
        self._guard = threading.Lock()
        self._callbacks: list = []

    @property
    def cancelled(self) -> bool:
        return self._event.is_set()

    def cancel(self) -> None:
        with self._guard:
            self._event.set()
            callbacks, self._callbacks = self._callbacks, []
        for callback in callbacks:
            try:
                callback()
            except Exception:  # closing an already closed connection, say
                pass

    def on_cancel(self, callback) -> "callable":
        """Call `callback` when the request is stopped (at once if it already is), from the
        stopping thread: e.g. close the model's connection while it is still reading the prompt.
        Returns a function that unregisters it."""
        with self._guard:
            if not self._event.is_set():
                self._callbacks.append(callback)
                return lambda: self._remove(callback)
        callback()
        return lambda: None

    def _remove(self, callback) -> None:
        with self._guard:
            if callback in self._callbacks:
                self._callbacks.remove(callback)


_lock = threading.Lock()
_running: dict[str, Token] = {}
# Stops that arrived before their request started (the two calls race); remembered briefly.
_early: "OrderedDict[str, None]" = OrderedDict()
_EARLY_MAX = 256
_local = threading.local()


@contextmanager
def request(request_id: str | None) -> Iterator[Token]:
    """Run the body as a cancellable request. Model calls on this thread check the token.
    Without a request id nothing could stop it, so nothing changes: model calls run as usual."""
    token = Token()
    if not request_id:
        yield token
        return
    with _lock:
        if _early.pop(request_id, "absent") is None:
            token.cancel()
        _running[request_id] = token
    previous = getattr(_local, "token", None)
    _local.token = token
    try:
        yield token
    finally:
        _local.token = previous
        with _lock:
            if _running.get(request_id) is token:
                del _running[request_id]


def cancel(request_id: str) -> bool:
    """Stop a request. True if it was running; a request that has not started yet is stopped
    as soon as it starts."""
    with _lock:
        token = _running.get(request_id)
        if token is None:
            _early[request_id] = None
            while len(_early) > _EARLY_MAX:
                _early.popitem(last=False)
            return False
    token.cancel()
    return True


def current() -> Token | None:
    return getattr(_local, "token", None)


def check() -> None:
    token = current()
    if token is not None and token.cancelled:
        raise Cancelled()
