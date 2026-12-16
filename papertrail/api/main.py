"""FastAPI app: health, workspaces, documents, search, ask, and evidence map."""

import json
import queue
import re
import threading
from contextlib import asynccontextmanager
from pathlib import Path

import pymupdf
from fastapi import Depends, FastAPI, HTTPException, Query, Response, UploadFile, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from papertrail import activity, cancel, db, llm
from papertrail.answer.followup import Turn as FollowUpTurn
from papertrail.answer.generate import ask as answer_question
from papertrail.evidence.stance import build_evidence_map
from papertrail.config import get_settings
from papertrail.ingest import background as details_worker
from papertrail.ingest.service import IngestError, ingest_pdf
from papertrail import conversations as chats
from papertrail import references as refs
from papertrail.retrieval.search import remove_document, retrieve, retrieve_per_document
from papertrail.retrieval import reindex
from papertrail.retrieval.store import close_store


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    reindex.start_if_needed()  # re-embeds stored papers in the background if the model changed
    details_worker.schedule_missing()  # reads authors of papers uploaded before, when the app is idle
    yield
    close_store()


app = FastAPI(title="PaperTrail AI", version="0.1.0", lifespan=lifespan)


def index_ready() -> None:
    """Endpoints that read or change the vector index wait while it is being rebuilt."""
    msg = reindex.busy_message()
    if msg:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, msg)


READY = [Depends(index_ready)]


@app.middleware("http")
async def mark_activity(request, call_next):
    """Asking and uploading count as using the app: background model work waits."""
    if request.method != "GET":
        activity.touch()
    return await call_next(request)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
    allow_methods=["*"],
    allow_headers=["*"],
)

REPO_ROOT = Path(__file__).resolve().parents[2]
WEB_DIST = REPO_ROOT / "web" / "dist"
EVAL_RESULTS = REPO_ROOT / "eval" / "results"


class WorkspaceIn(BaseModel):
    name: str


class AskIn(BaseModel):
    question: str
    request_id: str | None = None  # lets POST /requests/{id}/cancel stop it
    history: list[FollowUpTurn] | None = None  # earlier turns, oldest first, for follow-up questions
    k: int | None = None
    verify: bool | None = None  # default: settings.verify_claims
    policy: str | None = None  # "flag" or "remove"; default: settings.unverified_policy
    force: bool = False  # answer even when the best passage is below the relevance threshold


class EvidenceMapIn(BaseModel):
    question: str
    request_id: str | None = None  # lets POST /requests/{id}/cancel stop it
    k: int = 4
    document_ids: list[str] | None = None


class PerPaperSearchIn(BaseModel):
    question: str
    k: int = 4
    document_ids: list[str] | None = None


class TurnIn(BaseModel):
    question: str
    kind: str = "answer"  # "answer" (an /ask response) or "map" (an evidence map)
    data: dict


class ReferencesIn(BaseModel):
    document_ids: list[str] | None = None  # None: every paper in the workspace


class SearchIn(BaseModel):
    question: str
    k: int | None = None
    document_id: str | None = None


def _require_workspace(conn, workspace_id: str) -> dict:
    ws = db.get_workspace(conn, workspace_id)
    if ws is None:
        raise HTTPException(404, "Workspace not found")
    return ws


def _require_document(conn, document_id: str) -> dict:
    doc = db.get_document(conn, document_id)
    if doc is None:
        raise HTTPException(404, "Document not found")
    return doc


@app.get("/health")
def health() -> dict:
    s = get_settings()
    st = reindex.status()
    return {"status": "ok", "llm_model": s.llm_model, "embedding_model": s.embedding_model,
            "index": {"state": st["state"], "done": st["done"], "total": st["total"], "error": st["error"]},
            "details": details_worker.status()}


# --- Workspaces -------------------------------------------------------------


@app.post("/workspaces", status_code=201)
def create_workspace(body: WorkspaceIn) -> dict:
    with db.session() as conn:
        return db.create_workspace(conn, body.name)


@app.get("/workspaces")
def list_workspaces() -> list[dict]:
    with db.session() as conn:
        return db.list_workspaces(conn)


@app.get("/workspaces/{workspace_id}")
def get_workspace(workspace_id: str) -> dict:
    with db.session() as conn:
        return _require_workspace(conn, workspace_id)


# --- Documents --------------------------------------------------------------


PDF_MAGIC = b"%PDF-"
UPLOAD_CHUNK = 1024 * 1024
NOT_PDF_MESSAGE = "Only PDF files are supported."


def _read_upload(file: UploadFile) -> bytes:
    """Read an upload in 1 MiB chunks, stopping as soon as it exceeds the size limit, so an
    oversized file is never held in memory whole. Starlette has already spooled the multipart
    body to a temporary file; this reads from that."""
    limit_mb = get_settings().max_upload_mb
    limit = limit_mb * 1024 * 1024
    first = file.file.read(UPLOAD_CHUNK)
    if first and not first.startswith(PDF_MAGIC):
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, NOT_PDF_MESSAGE)
    chunks, size = [first], len(first)
    while size <= limit and (chunk := file.file.read(UPLOAD_CHUNK)):
        chunks.append(chunk)
        size += len(chunk)
    if size > limit:
        raise HTTPException(
            status.HTTP_413_CONTENT_TOO_LARGE,
            f"This file is larger than the {limit_mb} MB upload limit.",
        )
    return b"".join(chunks)  # empty files go on to ingest_pdf, which explains "The file is empty."


@app.post("/workspaces/{workspace_id}/documents", status_code=201, dependencies=READY)
def upload_document(workspace_id: str, file: UploadFile, response: Response) -> dict:
    """Upload a PDF. Returns 201 for a new document, 200 if the same file is already in the workspace.
    413 if larger than settings.max_upload_mb, 415 if the bytes are not a PDF (checked from the
    content, not the filename or content type). A rejected file stores nothing."""
    data = _read_upload(file)
    with db.session() as conn:
        _require_workspace(conn, workspace_id)
        try:
            result = ingest_pdf(conn, workspace_id, file.filename or "upload.pdf", data)
        except IngestError as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from e
    if result.duplicate:
        response.status_code = status.HTTP_200_OK
    else:
        details_worker.schedule([result.document["id"]])  # authors are read once the app is idle
    return {**result.document, "duplicate": result.duplicate}


@app.get("/workspaces/{workspace_id}/documents")
def list_documents(workspace_id: str) -> list[dict]:
    with db.session() as conn:
        _require_workspace(conn, workspace_id)
        return db.list_documents(conn, workspace_id)


@app.get("/documents/{document_id}")
def get_document(document_id: str) -> dict:
    with db.session() as conn:
        return _require_document(conn, document_id)


@app.get("/documents/{document_id}/chunks")
def get_document_chunks(document_id: str) -> list[dict]:
    with db.session() as conn:
        _require_document(conn, document_id)
        return db.get_chunks(conn, document_id)


def _cleanup_deleted_documents(docs: list[dict]) -> None:
    """After documents' rows are committed as deleted: remove their vectors, and their stored PDF
    (data_dir/files/<sha256>.pdf) unless another document still uses the same file. Runs after
    the SQLite commit, so a failure here leaves at worst an orphan vector or file, never a
    half-deleted workspace or document (search ignores vectors whose chunk rows are gone)."""
    files = get_settings().data_dir / "files"
    for d in docs:
        remove_document(d["id"])
    with db.session() as conn:
        unused = {d["sha256"] for d in docs if not db.sha256_in_use(conn, d["sha256"])}
    for sha in unused:
        (files / f"{sha}.pdf").unlink(missing_ok=True)


@app.delete("/documents/{document_id}", status_code=204, dependencies=READY)
def delete_document(document_id: str) -> None:
    with db.session() as conn:
        doc = db.get_document(conn, document_id)
        if doc is None or not db.delete_document(conn, document_id):
            raise HTTPException(404, "Document not found")
    _cleanup_deleted_documents([doc])


@app.delete("/workspaces/{workspace_id}", status_code=204, dependencies=READY)
def delete_workspace(workspace_id: str) -> None:
    """Delete a workspace: its documents, chunks and saved runs (one SQLite transaction), then
    their vectors and any stored PDF no other document uses. 404 if it does not exist."""
    with db.session() as conn:
        docs = db.delete_workspace(conn, workspace_id)
        if docs is None:
            raise HTTPException(404, "Workspace not found")
    _cleanup_deleted_documents(docs)


# --- Retrieval --------------------------------------------------------------


@app.post("/workspaces/{workspace_id}/search", dependencies=READY)
def search(workspace_id: str, body: SearchIn) -> list[dict]:
    """Top-k chunks for a question, best first. For checking retrieval; /ask builds on it."""
    with db.session() as conn:
        _require_workspace(conn, workspace_id)
        return retrieve(conn, body.question, workspace_id, body.k or get_settings().top_k, body.document_id)


@app.post("/workspaces/{workspace_id}/search-per-paper", dependencies=READY)
def search_per_paper(workspace_id: str, body: PerPaperSearchIn) -> list[dict]:
    """Top-k chunks from each paper separately (input to the evidence map)."""
    with db.session() as conn:
        _require_workspace(conn, workspace_id)
        return [p.to_dict() for p in retrieve_per_document(conn, body.question, workspace_id, body.k, body.document_ids)]


# --- Saved chats ------------------------------------------------------------


def _check_turn(body: TurnIn) -> None:
    if body.kind not in chats.KINDS:
        raise HTTPException(422, f"kind must be one of {', '.join(chats.KINDS)}")
    if not body.question.strip():
        raise HTTPException(422, "Question is empty")


@app.get("/workspaces/{workspace_id}/conversations")
def list_conversations(workspace_id: str) -> list[dict]:
    """The workspace's saved chats, most recently used first (without their turns)."""
    with db.session() as conn:
        _require_workspace(conn, workspace_id)
        return chats.list_conversations(conn, workspace_id)


@app.post("/workspaces/{workspace_id}/conversations", status_code=201)
def create_conversation(workspace_id: str, body: TurnIn) -> dict:
    """Start a saved chat with its first answered turn."""
    _check_turn(body)
    with db.session() as conn:
        _require_workspace(conn, workspace_id)
        return chats.create_conversation(conn, workspace_id, body.question.strip(), body.kind, body.data)


@app.get("/conversations/{conversation_id}")
def get_conversation(conversation_id: str) -> dict:
    with db.session() as conn:
        found = chats.get_conversation(conn, conversation_id)
    if found is None:
        raise HTTPException(404, "Chat not found")
    return found


@app.post("/conversations/{conversation_id}/turns", status_code=201)
def add_conversation_turn(conversation_id: str, body: TurnIn) -> dict:
    _check_turn(body)
    with db.session() as conn:
        if not chats.add_turn(conn, conversation_id, body.question.strip(), body.kind, body.data):
            raise HTTPException(404, "Chat not found")
        return {"ok": True}


@app.delete("/conversations/{conversation_id}", status_code=204)
def delete_conversation(conversation_id: str) -> None:
    with db.session() as conn:
        if not chats.delete_conversation(conn, conversation_id):
            raise HTTPException(404, "Chat not found")


# --- References -------------------------------------------------------------


@app.post("/workspaces/{workspace_id}/references")
def references(workspace_id: str, body: ReferencesIn) -> dict:
    """A reference entry per paper (BibTeX and a one-line reference), from each paper's first pages.
    The first time a paper's authors are needed the language model reads them (about 15 s a paper)."""
    with db.session() as conn:
        _require_workspace(conn, workspace_id)
        found = refs.references(conn, workspace_id, body.document_ids)
        return {"entries": [refs.to_dict(r) for r in found], "bibtex": refs.to_bibtex(found)}


# --- Answering --------------------------------------------------------------


@app.post("/workspaces/{workspace_id}/ask", dependencies=READY)
def ask(workspace_id: str, body: AskIn) -> dict:
    """Answer from the workspace's papers with page-level citations, or refuse.

    Runs the local LLM, so it can take a minute or more on CPU."""
    question = body.question.strip()
    if not question:
        raise HTTPException(422, "Question is empty")
    policy = body.policy or get_settings().unverified_policy
    if policy not in ("flag", "remove"):
        raise HTTPException(422, 'policy must be "flag" or "remove"')
    with db.session() as conn:
        _require_workspace(conn, workspace_id)
        try:
            with cancel.request(body.request_id):
                answer = answer_question(conn, workspace_id, question, k=body.k, verify=body.verify, force=body.force,
                                         history=_history(body))
        except llm.LLMError as e:
            raise HTTPException(503, str(e)) from e
        except cancel.Cancelled:
            raise HTTPException(STOPPED, "Stopped.") from None
    return answer.to_dict(policy)


STOPPED = 499  # the client stopped the request (nginx's "client closed request")


@app.post("/requests/{request_id}/cancel")
def cancel_request(request_id: str) -> dict:
    """Stop a running /ask, /ask-stream or /evidence-map request started with this request_id.
    Its model call stops mid-answer and nothing is saved. A request that has not started yet
    is stopped as soon as it starts."""
    return {"running": cancel.cancel(request_id)}


MAX_HISTORY = 3


def _history(body: AskIn) -> list[FollowUpTurn] | None:
    """The last few turns only: enough to resolve "it" and "the second paper", and a short prompt."""
    return body.history[-MAX_HISTORY:] if body.history else None


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


@app.post("/workspaces/{workspace_id}/ask-stream", dependencies=READY)
def ask_stream(workspace_id: str, body: AskIn) -> StreamingResponse:
    """Same as /ask, as Server-Sent Events: a "stage" event as each step starts
    ({"stage": "searching" | "writing" | "checking" | "done" | "refused"}), then one
    "result" event whose data is exactly /ask's response. If the model fails, an "error"
    event ({"status": 503, "detail": ...}) replaces the result. Bad input and a missing
    workspace are rejected before the stream starts, with the same status codes as /ask."""
    question = body.question.strip()
    if not question:
        raise HTTPException(422, "Question is empty")
    policy = body.policy or get_settings().unverified_policy
    if policy not in ("flag", "remove"):
        raise HTTPException(422, 'policy must be "flag" or "remove"')
    with db.session() as conn:
        _require_workspace(conn, workspace_id)

    events: queue.Queue = queue.Queue()
    request_id = body.request_id or db.new_id()  # without one, closing the stream still stops it

    def run() -> None:
        try:
            with cancel.request(request_id), db.session() as conn:  # SQLite connections stay in their thread
                answer = answer_question(conn, workspace_id, question, k=body.k, verify=body.verify,
                                         progress=lambda stage: events.put(_sse("stage", {"stage": stage})),
                                         history=_history(body))
            events.put(_sse("result", answer.to_dict(policy)))
        except cancel.Cancelled:
            events.put(_sse("error", {"status": STOPPED, "detail": "Stopped."}))
        except llm.LLMError as e:
            events.put(_sse("error", {"status": 503, "detail": str(e)}))
        except Exception as e:  # never leave the client waiting on a dead stream
            events.put(_sse("error", {"status": 500, "detail": f"Answering failed: {e}"}))
        finally:
            events.put(None)

    threading.Thread(target=run, daemon=True).start()

    def stream():
        finished = False
        try:
            while (item := events.get()) is not None:
                yield item
            finished = True
        finally:
            if not finished:  # the client went away (closed the page, or stopped): stop the model too
                cancel.cancel(request_id)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# --- Evidence map -----------------------------------------------------------


@app.post("/workspaces/{workspace_id}/evidence-map", dependencies=READY)
def evidence_map(workspace_id: str, body: EvidenceMapIn) -> dict:
    """For one question, each paper's stance (supporting / contradicting / not addressing)
    with its deciding passage and a reason. One local LLM call per relevant paper, so it
    takes a few minutes on CPU."""
    question = body.question.strip()
    if not question:
        raise HTTPException(422, "Question is empty")
    with db.session() as conn:
        _require_workspace(conn, workspace_id)
        try:
            with cancel.request(body.request_id):
                return build_evidence_map(conn, workspace_id, question, k=body.k, document_ids=body.document_ids).to_dict()
        except llm.LLMError as e:
            raise HTTPException(503, str(e)) from e
        except cancel.Cancelled:
            raise HTTPException(STOPPED, "Stopped.") from None


# --- Read-only routes for the web UI ----------------------------------------


@app.get("/documents/{document_id}/pages/{n}.png")
def page_image(document_id: str, n: int, zoom: float = Query(1.5, ge=0.5, le=4.0)) -> Response:
    """The PDF page `n` (1-based) rendered as a PNG. Rendered once, then cached under data/pages/."""
    with db.session() as conn:
        doc = _require_document(conn, document_id)
    if n < 1 or n > doc["n_pages"]:
        raise HTTPException(404, "Page not found")
    data_dir = get_settings().data_dir
    pdf_path = data_dir / "files" / f"{doc['sha256']}.pdf"
    if not pdf_path.exists():
        raise HTTPException(404, "The original PDF is not stored")
    cached = data_dir / "pages" / f"{doc['sha256']}-{n}-{zoom:g}.png"
    if not cached.exists():
        cached.parent.mkdir(parents=True, exist_ok=True)
        with pymupdf.open(pdf_path) as pdf:
            if n > pdf.page_count:
                raise HTTPException(404, "Page not found")
            png = pdf[n - 1].get_pixmap(matrix=pymupdf.Matrix(zoom, zoom)).tobytes("png")
        cached.write_bytes(png)
    return Response(cached.read_bytes(), media_type="image/png", headers={"Cache-Control": "max-age=86400"})


class HighlightText(BaseModel):
    kind: str = "passage"  # "passage" (light shading) or "quote" (the exact phrase an answer relied on)
    text: str


class HighlightsIn(BaseModel):
    texts: list[HighlightText]


@app.post("/documents/{document_id}/pages/{n}/highlights")
def page_highlights(document_id: str, n: int, body: HighlightsIn) -> dict:
    """Where each text appears on page `n`, as boxes in page fractions (0-1) for drawing over the
    page image. A text that cannot be found well enough gets no boxes rather than wrong ones."""
    from papertrail.ingest.highlight import locate_on_page

    if not body.texts or len(body.texts) > 10:
        raise HTTPException(422, "Send between 1 and 10 texts")
    if any(t.kind not in ("passage", "quote") or len(t.text) > 6000 for t in body.texts):
        raise HTTPException(422, 'Each text needs kind "passage" or "quote" and at most 6000 characters')
    with db.session() as conn:
        doc = _require_document(conn, document_id)
    if n < 1 or n > doc["n_pages"]:
        raise HTTPException(404, "Page not found")
    pdf_path = get_settings().data_dir / "files" / f"{doc['sha256']}.pdf"
    if not pdf_path.exists():
        raise HTTPException(404, "The original PDF is not stored")
    return {"page": n, "spans": locate_on_page(pdf_path, n, [(t.kind, t.text) for t in body.texts])}


# Fields returned per claim / per paper by /runs. A run stored before a field existed gives None.
CLAIM_TRACE_FIELDS = ("id", "text", "label", "source", "reason", "model_label", "model_reason")
STANCE_TRACE_FIELDS = ("document_id", "title", "stance", "model_stance", "evidence_type", "source",
                       "quote", "quote_found", "reason")


@app.get("/workspaces/{workspace_id}/runs")
def list_runs(workspace_id: str, limit: int = Query(50, ge=1, le=500)) -> list[dict]:
    """Recent runs, newest first, with claim counts (for the activity card)."""
    with db.session() as conn:
        _require_workspace(conn, workspace_id)
        rows = conn.execute(
            "SELECT id, question, mode, created_at, latency_ms, claims_json, evidence_json FROM runs "
            "WHERE workspace_id = ? ORDER BY created_at DESC LIMIT ?",
            (workspace_id, limit),
        ).fetchall()
    out = []
    for r in rows:
        claims = json.loads(r["claims_json"]) if r["claims_json"] else []
        stances = json.loads(r["evidence_json"]) if r["evidence_json"] else []
        out.append(
            {
                "id": r["id"],
                "question": r["question"],
                "mode": r["mode"],
                "created_at": r["created_at"],
                "latency_ms": r["latency_ms"],
                "claims": len(claims),
                "claims_supported": sum(c.get("label") == "supported" for c in claims),
                "claims_unsupported": sum(c.get("label") == "unsupported" for c in claims),
                "claims_contradicted": sum(c.get("label") == "contradicted" for c in claims),
                # Raw decision fields, so a rule that overrode the model is traceable.
                "claim_verdicts": [{k: c.get(k) for k in CLAIM_TRACE_FIELDS} for c in claims],
                "stances": [{k: p.get(k) for k in STANCE_TRACE_FIELDS} for p in stances],
            }
        )
    return out


def _run_started(folder: Path) -> str:
    m = re.search(r"(\d{8}-\d{6})$", folder.name)
    return m.group(1) if m else ""


def _failure_sections() -> list[dict]:
    path = EVAL_RESULTS.parent / "FAILURES.md"
    if not path.exists():
        return []
    sections, current = [], None
    for line in path.read_text(encoding="utf-8").splitlines():
        m = re.match(r"^##\s+(F\d+)\s+[—-]\s+(.*)$", line)
        if m:
            current = {"id": m.group(1), "title": m.group(2).strip(), "body": ""}
            sections.append(current)
        elif line.startswith("## "):
            current = None
        elif current is not None:
            current["body"] += line + "\n"
    for s in sections:
        s["body"] = s["body"].strip()
    return sections


# Settings that change what an answer is; paths, device, caching and checks done separately do not.
ANSWER_SETTINGS = (
    "llm_model", "answer_prompt_version", "embedding_model", "chunk_tokens", "chunk_overlap", "top_k",
    "min_relevance", "retrieval_mode", "hybrid_candidates", "rrf_k", "max_chunks_per_paper",
    "named_paper_retrieval", "subquestion_retrieval", "multi_paper_fusion", "multi_paper_top_k", "reranker_model",
)


def _matches_app(cfg: dict) -> bool:
    """True when the run answered with the app's current settings (a setting the run did not
    record had not been added yet, so it is not compared)."""
    run, app_now = cfg.get("settings"), get_settings().snapshot()
    if not isinstance(run, dict):
        return False
    return all(run[k] == app_now.get(k) for k in ANSWER_SETTINGS if k in run)


@app.get("/evaluation/latest")
def evaluation_latest() -> dict:
    """Metrics of the newest official run made with the app's current settings, so the page
    describes the app as it is (a rejected experiment run later must not replace it). If no
    official run matches, the newest official one, marked matches_app: false.

    Official: config.json says "reportable": true and metrics.json exists. Post-evaluation
    re-runs (config "post_eval": true) are partial and are not the official result."""
    best: dict[bool, tuple[str, Path, dict]] = {}
    if EVAL_RESULTS.is_dir():
        for folder in EVAL_RESULTS.iterdir():
            cfg_path, metrics_path = folder / "config.json", folder / "metrics.json"
            if not (cfg_path.is_file() and metrics_path.is_file()):
                continue
            try:
                cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if cfg.get("reportable") is not True or cfg.get("post_eval"):
                continue
            key, match = _run_started(folder), _matches_app(cfg)
            for group in {True, False} if match else {False}:
                if group not in best or key > best[group][0]:
                    best[group] = (key, folder, cfg)
    chosen = best.get(True) or best.get(False)
    if chosen is None:
        raise HTTPException(404, "No reportable evaluation run found")
    _, folder, cfg = chosen
    metrics = json.loads((folder / "metrics.json").read_text(encoding="utf-8"))
    return {
        "run": folder.name,
        "model": metrics.get("model") or cfg.get("settings", {}).get("llm_model"),
        "started_at": cfg.get("started_at"),
        "matches_app": True in best,
        "metrics": metrics,
        "failures": _failure_sections(),
    }


# Keep last: the built web UI is served at "/" and must not shadow the API routes above.
if (WEB_DIST / "index.html").is_file():
    app.mount("/", StaticFiles(directory=WEB_DIST, html=True), name="web")
