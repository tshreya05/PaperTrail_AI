"""Read each paper's details, authors included, in the background soon after it is uploaded.

Reading a paper's authors takes a language-model call (about 15 s a paper on CPU). Done on
demand, the first question about authors, or the first BibTeX export, waited for every
paper in the workspace. This worker does it once per paper ahead of time: papers are queued
after upload, and papers still missing their authors are queued when the app starts.

It keeps out of the way: before each paper it waits until no question is using the model and
nothing has been asked or uploaded for a few seconds (papertrail.activity). It reads one paper
at a time, and a question about a paper the worker is reading waits for it rather than asking
the model a second time (details.paper_lock). If the model cannot be reached, the worker stops
and the papers left are read on demand, as before, or at the next start.
"""

import logging
import queue
import threading

from papertrail import activity, db
from papertrail.config import get_settings
from papertrail.ingest import details as D

log = logging.getLogger("papertrail.details")

_queue: "queue.Queue[str]" = queue.Queue()
_queued: set[str] = set()
_guard = threading.Lock()
_thread: threading.Thread | None = None
# Progress of the current batch, for the app's status menu. state: "idle", "waiting" (for the
# app to be idle), "reading", or "model_down" (stopped; the papers left are read on demand).
_status = {"state": "idle", "done": 0, "total": 0}


def status() -> dict:
    with _guard:
        return dict(_status)


def _set(**kw) -> None:
    with _guard:
        _status.update(kw)


def _needs_reading(conn, document_id: str) -> bool:
    stored = D.load(conn, document_id)
    return stored is None or not stored.authors_checked


def read_now(document_id: str) -> str:
    """Read one paper's details if they are missing. Returns "read", "stored" (nothing to do),
    "gone" (paper or PDF deleted) or "model_down"."""
    with db.session() as conn:
        doc = db.get_document(conn, document_id)
        if doc is None:
            return "gone"
        if not _needs_reading(conn, document_id):
            return "stored"
        details = D.complete_one(conn, doc, authors=True)
    if details is None:
        return "gone"
    return "model_down" if details.authors_error else "read"


def _work() -> None:
    activity.mark_background_thread()
    while True:
        document_id = _queue.get()
        outcome = ""
        try:
            if not activity.idle():
                _set(state="waiting")
                activity.wait_until_idle()
            _set(state="reading")
            outcome = read_now(document_id)
            log.info("Paper details for %s: %s", document_id, outcome)
            if outcome == "model_down":
                _drain()  # each would fail the same way; they are read on demand instead
        except Exception:  # never let one paper stop the worker
            log.exception("Reading paper details failed for %s", document_id)
        finally:
            with _guard:
                _queued.discard(document_id)
                _status["done"] += 1
                if outcome == "model_down":
                    _status.update(state="model_down", done=0, total=0)
                elif _queue.qsize() == 0:
                    _status.update(state="idle", done=0, total=0)
            _queue.task_done()


def _drain() -> None:
    while True:
        try:
            dropped = _queue.get_nowait()
        except queue.Empty:
            return
        with _guard:
            _queued.discard(dropped)
        _queue.task_done()


def schedule(document_ids: list[str]) -> None:
    """Queue papers to be read in the background (a paper already queued is not added twice)."""
    if not get_settings().paper_details or not get_settings().background_details:
        return
    global _thread
    with _guard:
        if not _queued:  # a new batch
            _status.update(state="waiting", done=0, total=0)
        for document_id in document_ids:
            if document_id not in _queued:
                _queued.add(document_id)
                _queue.put(document_id)
                _status["total"] += 1
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_work, name="paper-details", daemon=True)
            _thread.start()


def schedule_missing() -> int:
    """At startup: queue every paper whose authors have not been read yet. Returns how many."""
    if not get_settings().paper_details or not get_settings().background_details:
        return 0
    with db.session() as conn:
        ids = [r[0] for r in conn.execute("SELECT id FROM documents ORDER BY created_at")]
        missing = [i for i in ids if _needs_reading(conn, i)]
    schedule(missing)
    return len(missing)


def wait(timeout: float = 30.0) -> bool:
    """For tests: True once the queue is empty."""
    done = threading.Event()

    def join() -> None:
        _queue.join()
        done.set()

    threading.Thread(target=join, daemon=True).start()
    return done.wait(timeout)
