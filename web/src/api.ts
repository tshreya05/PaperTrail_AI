import type { AskResponse, Doc, EvaluationLatest, EvidenceMap, Health, HighlightSpan, RunSummary, SearchHit, Workspace } from "./types";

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

async function request<T>(method: string, path: string, body?: unknown, timeoutMs = FAST_MS, form?: FormData): Promise<T> {
  const ctrl = new AbortController();
  const timer = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(`${BASE}${path}`, {
      method,
      signal: ctrl.signal,
      headers: body !== undefined ? { "Content-Type": "application/json" } : undefined,
      body: form ?? (body !== undefined ? JSON.stringify(body) : undefined),
    });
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
    if (e instanceof DOMException && e.name === "AbortError") throw new ApiError("The request timed out.", 0);
    throw new ApiError("Cannot reach the PaperTrail API. Is it running?", 0);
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
  ask: (ws: string, question: string, force = false) =>
    request<AskResponse>(
      "POST",
      `/workspaces/${ws}/ask`,
      { question, verify: true, policy: "flag", ...(force ? { force: true } : {}) },
      SLOW_MS,
    ),
  evidenceMap: (ws: string, question: string, documentIds?: string[]) =>
    request<EvidenceMap>(
      "POST",
      `/workspaces/${ws}/evidence-map`,
      { question, k: 4, document_ids: documentIds },
      SLOW_MS,
    ),
  search: (ws: string, question: string) =>
    request<SearchHit[]>("POST", `/workspaces/${ws}/search`, { question, k: 5 }),
  runs: (ws: string, limit = 50) => request<RunSummary[]>("GET", `/workspaces/${ws}/runs?limit=${limit}`),
  evaluation: () => request<EvaluationLatest>("GET", "/evaluation/latest"),
  highlights: (documentId: string, page: number, texts: { kind: "passage" | "quote"; text: string }[]) =>
    request<{ page: number; spans: HighlightSpan[] }>("POST", `/documents/${documentId}/pages/${page}/highlights`, { texts }),
};
