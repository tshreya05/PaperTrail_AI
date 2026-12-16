import type { AskResponse, Chat, ChatSummary, Doc, HistoryTurn, EvaluationLatest, EvidenceMap, Health, HighlightSpan, References, RunSummary, SearchHit, Workspace } from "./types";

const BASE: string =
  import.meta.env.VITE_API_URL ?? (import.meta.env.DEV ? "http://localhost:8000" : "");

/** Local models are slow (minutes per answer), so slow calls get a 30-minute ceiling, not a short one. */
const SLOW_MS = 30 * 60 * 1000;
const FAST_MS = 60 * 1000;

export class ApiError extends Error {
  constructor(message: string, public status: number) {
    super(message);
  }
}

/** The user pressed Stop: the request was cancelled, on the server too. Not an error to show. */
export class StoppedError extends ApiError {
  constructor() {
    super("Stopped.", 499);
  }
}

/** Ends `ctrl` when the caller's `signal` (the Stop button) fires. */
function follow(ctrl: AbortController, signal?: AbortSignal) {
  if (!signal) return;
  if (signal.aborted) ctrl.abort();
  else signal.addEventListener("abort", () => ctrl.abort(), { once: true });
}

async function request<T>(
  method: string,
  path: string,
  body?: unknown,
  timeoutMs = FAST_MS,
  form?: FormData,
  signal?: AbortSignal,
): Promise<T> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  follow(ctrl, signal);
  try {
    const res = await fetch(`${BASE}${path}`, {
      method,
      signal: ctrl.signal,
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
    });
    if (res.status === 499) throw new StoppedError();
    if (!res.ok) {
      let detail = res.statusText;
      try {
        const j = await res.json();
        detail = typeof j.detail === "string" ? j.detail : JSON.stringify(j.detail ?? j);
      } catch {
        /* keep statusText */
      }
      throw new ApiError(detail || `Request failed (${res.status})`, res.status);
    }
    return res.status === 204 ? (undefined as T) : ((await res.json()) as T);
  } catch (e) {
    if (e instanceof ApiError) throw e;
    if (signal?.aborted) throw new StoppedError();
    if (e instanceof DOMException && e.name === "AbortError") throw new ApiError("The request timed out.", 0);
    throw new ApiError("Cannot reach the PaperTrail API. Is it running?", 0);
  } finally {
    clearTimeout(timer);
  }
}

export type AskStage = "searching" | "writing" | "checking" | "done" | "refused";

/** The server reported a failure inside the stream (e.g. the model is down). Retrying via /ask would fail the same way. */
export class StreamServerError extends ApiError {}

/** POST /ask-stream: call `onStage` for each "stage" event and resolve with the "result" event's payload
 *  (identical to /ask's response). Rejects with StreamServerError for a server "error" event, and with a plain
 *  Error for anything wrong with the stream itself (no body, endpoint missing, connection dropped, no result). */
/** A request the Stop button can cancel: its id (for the server) and the signal that aborts it here. */
export interface Stoppable {
  requestId: string;
  signal: AbortSignal;
}

export async function askStream(
  ws: string,
  question: string,
  onStage: (s: AskStage) => void,
  history?: HistoryTurn[],
  stop?: Stoppable,
): Promise<AskResponse> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), SLOW_MS);
  follow(ctrl, stop?.signal);
  try {
    const res = await fetch(`${BASE}/workspaces/${ws}/ask-stream`, {
      method: "POST",
      signal: ctrl.signal,
      headers: { "Content-Type": "application/json", Accept: "text/event-stream" },
      body: JSON.stringify({
        question,
        verify: true,
        policy: "flag",
        ...(history?.length ? { history } : {}),
        ...(stop ? { request_id: stop.requestId } : {}),
      }),
    });
    if (res.status === 422) {
      const j = await res.json().catch(() => ({}));
      throw new StreamServerError(typeof j.detail === "string" ? j.detail : "Invalid question", 422);
    }
    if (!res.ok || !res.body) throw new Error(`stream unavailable (${res.status})`);
    const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
    let buf = "";
    for (;;) {
      const { value, done } = await reader.read();
      if (done) break;
      buf += value;
      let cut: number;
      while ((cut = buf.indexOf("\n\n")) >= 0) {
        const block = buf.slice(0, cut);
        buf = buf.slice(cut + 2);
        let event = "message";
        let data = "";
        for (const line of block.split("\n")) {
          if (line.startsWith("event:")) event = line.slice(6).trim();
          else if (line.startsWith("data:")) data += line.slice(5).trim();
        }
        const payload = data ? JSON.parse(data) : {};
        if (event === "stage") onStage(payload.stage as AskStage);
        else if (event === "result") return payload as AskResponse;
        else if (event === "error") {
          if (payload.status === 499) throw new StoppedError();
          throw new StreamServerError(payload.detail ?? "Answering failed.", payload.status ?? 500);
        }
      }
    }
    throw new Error("stream ended without a result");
  } catch (e) {
    if (stop?.signal.aborted) throw new StoppedError();
    throw e;
  } finally {
    clearTimeout(timer);
  }
}

export const pageImageUrl = (documentId: string, page: number, zoom = 1.5) =>
  `${BASE}/documents/${documentId}/pages/${page}.png?zoom=${zoom}`;

export const api = {
  health: () => request<Health>("GET", "/health"),
  workspaces: () => request<Workspace[]>("GET", "/workspaces"),
  createWorkspace: (name: string) => request<Workspace>("POST", "/workspaces", { name }),
  deleteWorkspace: (id: string) => request<void>("DELETE", `/workspaces/${id}`),
  documents: (ws: string) => request<Doc[]>("GET", `/workspaces/${ws}/documents`),
  uploadDocument: (ws: string, file: File) => {
    const form = new FormData();
    form.append("file", file);
    return request<Doc & { duplicate: boolean }>("POST", `/workspaces/${ws}/documents`, undefined, 10 * 60 * 1000, form);
  },
  deleteDocument: (id: string) => request<void>("DELETE", `/documents/${id}`),
  ask: (ws: string, question: string, force = false, history?: HistoryTurn[], stop?: Stoppable) =>
    request<AskResponse>(
      "POST",
      `/workspaces/${ws}/ask`,
      {
        question,
        verify: true,
        policy: "flag",
        ...(force ? { force: true } : {}),
        ...(history?.length ? { history } : {}),
        ...(stop ? { request_id: stop.requestId } : {}),
      },
      SLOW_MS,
      undefined,
      stop?.signal,
    ),
  /** Stop a running request (see Stoppable): the server stops its model call. */
  cancelRequest: (requestId: string) => request<{ running: boolean }>("POST", `/requests/${requestId}/cancel`),
  evidenceMap: (ws: string, question: string, documentIds?: string[], stop?: Stoppable) =>
    request<EvidenceMap>(
      "POST",
      `/workspaces/${ws}/evidence-map`,
      { question, k: 4, document_ids: documentIds, ...(stop ? { request_id: stop.requestId } : {}) },
      SLOW_MS,
      undefined,
      stop?.signal,
    ),
  search: (ws: string, question: string) =>
    request<SearchHit[]>("POST", `/workspaces/${ws}/search`, { question, k: 5 }),
  /** Reading a paper's authors the first time takes a model call (about 15 s a paper), so this is a slow call. */
  references: (ws: string, documentIds?: string[]) =>
    request<References>("POST", `/workspaces/${ws}/references`, { document_ids: documentIds ?? null }, SLOW_MS),
  conversations: (ws: string) => request<ChatSummary[]>("GET", `/workspaces/${ws}/conversations`),
  conversation: (id: string) => request<Chat>("GET", `/conversations/${id}`),
  createConversation: (ws: string, question: string, kind: "answer" | "map", data: unknown) =>
    request<ChatSummary>("POST", `/workspaces/${ws}/conversations`, { question, kind, data }),
  addConversationTurn: (id: string, question: string, kind: "answer" | "map", data: unknown) =>
    request<{ ok: boolean }>("POST", `/conversations/${id}/turns`, { question, kind, data }),
  deleteConversation: (id: string) => request<void>("DELETE", `/conversations/${id}`),
  runs: (ws: string, limit = 50) => request<RunSummary[]>("GET", `/workspaces/${ws}/runs?limit=${limit}`),
  evaluation: () => request<EvaluationLatest>("GET", "/evaluation/latest"),
  highlights: (documentId: string, page: number, texts: { kind: "passage" | "quote"; text: string }[]) =>
    request<{ page: number; spans: HighlightSpan[] }>("POST", `/documents/${documentId}/pages/${page}/highlights`, { texts }),
};
