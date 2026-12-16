export interface Workspace {
  id: string;
  name: string;
  created_at: string;
}

export interface Doc {
  id: string;
  workspace_id: string;
  filename: string;
  title: string | null;
  n_pages: number;
  n_chunks: number;
  created_at: string;
}

export interface Health {
  status: string;
  llm_model: string;
  embedding_model: string;
  /** Vector index state: "reindexing" after the search model changed (papers are re-embedded once). */
  index?: { state: "ready" | "reindexing" | "error"; done: number; total: number; error: string | null };
  /** Papers' details (authors, date, venue) read in the background after upload. */
  details?: { state: "idle" | "waiting" | "reading" | "model_down"; done: number; total: number };
}

export interface Citation {
  n: number;
  chunk_id: string;
  document_id: string;
  document_title: string;
  page: number;
  section: string;
  score: number;
  text: string;
}

export type ClaimLabel = "supported" | "unsupported" | "contradicted";

export interface Claim {
  id: string;
  text: string;
  sentence_index: number;
  citations: number[];
  label: ClaimLabel;
  reason: string;
  source: string;
}

export interface Verification {
  supported: number;
  unsupported: number;
  contradicted: number;
  total: number;
  all_supported: boolean;
}

/** One sentence of the drafted answer, with the exact phrase the model quoted from its source. */
export interface AnswerSentence {
  text: string;
  citations: number[];
  quote: string;
  quote_found: boolean | null;
  citation_repaired: boolean;
}

export interface HighlightSpan {
  kind: "passage" | "quote";
  match: number;
  rects: [number, number, number, number][]; // x0, y0, x1, y1 as fractions of the page
}

/** An earlier question and its answer, sent so a follow-up ("Who wrote it?") can be understood. */
export interface HistoryTurn {
  question: string;
  answer: string; // the answer's text, citation markers removed
  papers: string[]; // titles of the papers it cited
}

export interface AskResponse {
  sentences?: AnswerSentence[];
  /** The question answered. For a follow-up rewritten into a complete question, the rewritten one. */
  question: string;
  /** Set only when the question was rewritten: what the user typed. */
  typed_question?: string;
  refused: boolean;
  refusal_reason: string | null;
  citations: Citation[];
  claims: Claim[];
  verification: Verification | null;
  final_answer: string;
  answer: string;
  top_score: number | null;
  latency_ms: number;
  run_id: string | null;
  /** Refused answers only: the best retrieved passages, highest score first (they did not answer). */
  closest_passages?: ClosestPassage[];
  /** Present only on an answer given with force=true below the relevance threshold. */
  low_confidence?: boolean;
  low_confidence_reason?: string | null;
}

export interface ClosestPassage {
  chunk_id: string;
  document_id: string;
  document_title: string;
  page: number;
  section: string;
  text: string;
  score: number;
}

export type Stance = "supporting" | "contradicting" | "not_addressing";

export interface Passage {
  id: string;
  page: number;
  section: string | null;
  text: string;
  score: number | null;
}

export interface PaperStance {
  document_id: string;
  title: string;
  stance: Stance;
  reason: string;
  quote: string;
  quote_found: boolean | null;
  passage: Passage | null;
  top_score: number | null;
  source: string;
}

export interface EvidenceMap {
  question: string;
  papers: PaperStance[];
  counts: Record<Stance, number>;
  latency_ms: number;
  run_id: string | null;
  /** "claim" when the user asked to verify a claim rather than a question. */
  asClaim?: boolean;
}

export interface SearchHit {
  id: string;
  document_id: string;
  document_title: string;
  page: number;
  text: string;
  score: number;
}

export interface RunSummary {
  id: string;
  question: string;
  mode: string;
  created_at: string;
  latency_ms: number | null;
  claims: number;
  claims_supported: number;
  claims_unsupported: number;
  claims_contradicted: number;
}

export interface EvalRate {
  n: number;
  of: number;
  rate: number | null;
}

export interface EvaluationLatest {
  run: string;
  model: string | null;
  started_at: string | null;
  matches_app?: boolean; // false: no official run used the app's current settings
  metrics: {
    questions_scored: number;
    refusal: Record<string, EvalRate>;
    retrieval: Record<string, EvalRate>;
    citations: Record<string, EvalRate | string>;
    verifier: { claims: number; labels: Record<string, number>; [k: string]: unknown };
    stances: Record<string, EvalRate | unknown[]>;
    latency: Record<string, { median_s: number; max_s: number; n: number } | number>;
    [k: string]: unknown;
  };
  failures: { id: string; title: string; body: string }[];
}

/** A paper's reference entry, read from its own first pages (POST /workspaces/{id}/references). */
export interface Reference {
  document_id: string;
  key: string;
  entry_type: string;
  title: string;
  authors: string[];
  year: string;
  month: string;
  venue: string;
  fields: Record<string, string>;
  arxiv_id: string;
  note: string;
  missing: string[]; // "authors", "year", "venue": not stated on the paper's first pages
  authors_error: boolean; // the model could not be reached to read the authors
  text: string;
  bibtex: string;
}

export interface References {
  entries: Reference[];
  bibtex: string;
}

/** A saved chat, without its turns (GET /workspaces/{id}/conversations). */
export interface ChatSummary {
  id: string;
  workspace_id: string;
  title: string; // its first question
  created_at: string;
  updated_at: string;
  n_turns: number;
}

/** A saved chat with its turns, each response stored exactly as the app showed it. */
export interface Chat extends ChatSummary {
  turns: { question: string; kind: "answer" | "map"; data: unknown; created_at: string }[];
}
