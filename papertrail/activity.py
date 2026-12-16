"""Whether someone is using the app right now, so background work can keep out of the way.

The local model answers one request at a time on CPU: a background model call started just
before a question would make that question wait. Background workers call `wait_until_idle()`
before each model call; it returns once no foreground model call is running and nothing has
been asked or uploaded for a few seconds.
"""

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager

QUIET_SECONDS = 5.0

_lock = threading.Lock()
_inflight = 0
_last = 0.0  # time.monotonic() of the latest foreground activity
_local = threading.local()


def mark_background_thread() -> None:
    """Model calls made by this thread do not count as someone using the app."""
    _local.background = True


def touch() -> None:
    """Someone did something (asked, uploaded): background work waits a little longer."""
    global _last
    with _lock:
        _last = time.monotonic()


@contextmanager
def foreground() -> Iterator[None]:
    """Wraps a model call; a no-op on a background thread."""
    global _inflight, _last
    if getattr(_local, "background", False):
        yield
        return
    with _lock:
        _inflight += 1
        _last = time.monotonic()
    try:
        yield
    finally:
        with _lock:
            _inflight -= 1
            _last = time.monotonic()


def idle(quiet: float | None = None) -> bool:
    quiet = QUIET_SECONDS if quiet is None else quiet
    with _lock:
        return _inflight == 0 and time.monotonic() - _last >= quiet


def wait_until_idle(quiet: float | None = None, poll: float = 0.2) -> None:
    while not idle(quiet):
        time.sleep(poll)
