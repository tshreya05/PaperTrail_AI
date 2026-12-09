import { ArrowLeft, ArrowRight, BookOpen, ChevronLeft, ChevronRight, MessageSquare, Quote, RotateCcw, ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { pageImageUrl } from "../api";
import { paperNumbers } from "../lib";
import { useApp, type Turn } from "../state";
import type { AskResponse, Citation } from "../types";
import { Spinner } from "../ui";
import { AnswerBanner, AnswerText, RefusalCard, Takeaways } from "./AnswerTab";
import { Progress } from "./AskCard";

const ZOOMS = [75, 100, 125, 150, 200, 250];
const RENDER_ZOOM = 2.5; // PDF render scale: sharp text up to ~200% on screen

const LABEL = {
  supported: { icon: "✅", text: "Supported", cls: "text-green-700" },
  unsupported: { icon: "⚠️", text: "Unsupported", cls: "text-amber-700" },
  contradicted: { icon: "❌", text: "Contradicted", cls: "text-red-700" },
} as const;

/**
 * Split-screen reading view, opened when a question is asked: the cited paper on the left,
 * the conversation (questions, answers, follow-ups) on the right. Clicking a citation in any
 * answer turns the paper pane to that page.
 */
export function ReadingView() {
  const { closeReading, workspace } = useApp();
  return (
    <div className="mt-3 flex h-[calc(100vh-6rem)] min-h-[520px] flex-col motion-safe:animate-fade-in">
      <div className="mb-3 flex items-center gap-3">
        <button
          type="button"
          onClick={closeReading}
          aria-label="Back to dashboard"
          className="flex items-center gap-1.5 rounded-lg border border-line bg-white px-3 py-1.5 text-sm font-medium text-primary-dark shadow-card hover:bg-violet-50"
        >
          <ArrowLeft size={15} /> Dashboard
        </button>
        <span className="truncate text-sm text-muted">
          Reading mode{workspace ? ` · ${workspace.name}` : ""}
        </span>
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <PaperPane />
        <ConversationPane />
      </div>
    </div>
  );
}

// --- Paper pane ------------------------------------------------------------

function PaperPane() {
  const { turns, focus, setFocus, docs, busy } = useApp();
  const turn = turns.find((t) => t.id === focus?.turnId);
  const answer = turn?.answer;
  const cites = answer?.citations ?? [];
  const current: Citation | undefined = focus ? cites[focus.cite] : undefined;
  const papers = useMemo(() => paperNumbers(cites), [cites]);
  const nPages = docs.find((d) => d.id === current?.document_id)?.n_pages ?? current?.page ?? 1;

  const [viewPage, setViewPage] = useState(current?.page ?? 1);
  const [zoom, setZoom] = useState(100);
  useEffect(() => {
    if (current) setViewPage(current.page);
  }, [current]);

  return (
    <section
      aria-label="Paper"
      className="flex min-h-0 flex-col overflow-hidden rounded-2xl border border-line bg-white shadow-card motion-safe:animate-slide-in-left"
    >
      {!current ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-3 p-8 text-center text-muted">
          {busy?.kind === "ask" ? (
            <>
              <Spinner size={24} />
              <p className="text-sm">Finding the passages that answer your question…</p>
            </>
          ) : (
            <>
              <BookOpen size={28} className="text-primary/60" />
              <p className="text-sm">The cited page appears here when an answer has sources.</p>
            </>
          )}
        </div>
      ) : (
        <>
          <header className="border-b border-line px-5 pb-3 pt-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <div className="text-xs font-semibold uppercase tracking-wide text-primary">
                  Paper {papers.get(current.document_id)}
                </div>
                <h2 className="truncate text-[15px] font-semibold text-ink" title={current.document_title}>
                  {current.document_title}
                </h2>
                {current.section && (
                  <div className="truncate text-xs text-muted">{current.section.split(" > ").slice(-1)[0]}</div>
                )}
              </div>
              <div className="flex shrink-0 items-center gap-1 text-sm text-muted">
                <button
                  type="button"
                  aria-label="Previous page"
                  disabled={viewPage <= 1}
                  onClick={() => setViewPage((p) => p - 1)}
                  className="rounded-full border border-line p-1 hover:bg-violet-50 disabled:opacity-40"
                >
                  <ChevronLeft size={14} />
                </button>
                <span aria-live="polite" className="min-w-[88px] text-center">
                  Page {viewPage} of {nPages}
                </span>
                <button
                  type="button"
                  aria-label="Next page"
                  disabled={viewPage >= nPages}
                  onClick={() => setViewPage((p) => p + 1)}
                  className="rounded-full border border-line p-1 hover:bg-violet-50 disabled:opacity-40"
                >
                  <ChevronRight size={14} />
                </button>
              </div>
            </div>

            <div className="mt-3 flex flex-wrap items-center gap-2">
              {cites.length > 1 && (
                <div className="flex flex-wrap gap-2" role="tablist" aria-label="Sources">
                  {cites.map((c, i) => (
                    <button
                      key={c.n}
                      type="button"
                      role="tab"
                      aria-selected={i === focus!.cite}
                      onClick={() => setFocus({ turnId: turn!.id, cite: i })}
                      className={`rounded-lg px-2.5 py-1 text-xs font-medium transition-colors ${
                        i === focus!.cite ? "bg-primary text-white" : "bg-violet-100 text-primary-dark hover:bg-violet-200"
                      }`}
                    >
                      Paper {papers.get(c.document_id)} <span className="opacity-70">p.{c.page}</span>
                    </button>
                  ))}
                </div>
              )}
              {viewPage !== current.page && (
                <button
                  type="button"
                  onClick={() => setViewPage(current.page)}
                  className="flex items-center gap-1 rounded-lg bg-violet-50 px-2.5 py-1 text-xs font-medium text-primary hover:bg-violet-100"
                >
                  <RotateCcw size={12} /> Back to the cited page ({current.page})
                </button>
              )}
              <div className="ml-auto flex items-center gap-1 text-xs text-muted" aria-label="Zoom">
                <button
                  type="button"
                  aria-label="Zoom out"
                  disabled={zoom <= ZOOMS[0]}
                  onClick={() => setZoom((z) => ZOOMS[Math.max(0, ZOOMS.indexOf(z) - 1)])}
                  className="rounded-md border border-line p-1 hover:bg-violet-50 disabled:opacity-40"
                >
                  <ZoomOut size={14} />
                </button>
                <button
                  type="button"
                  onClick={() => setZoom(100)}
                  title="Fit to width"
                  className="min-w-[48px] rounded-md px-1 py-0.5 text-center font-medium hover:bg-violet-50"
                >
                  {zoom}%
                </button>
                <button
                  type="button"
                  aria-label="Zoom in"
                  disabled={zoom >= ZOOMS[ZOOMS.length - 1]}
                  onClick={() => setZoom((z) => ZOOMS[Math.min(ZOOMS.length - 1, ZOOMS.indexOf(z) + 1)])}
                  className="rounded-md border border-line p-1 hover:bg-violet-50 disabled:opacity-40"
                >
                  <ZoomIn size={14} />
                </button>
              </div>
            </div>
          </header>

          <div className="min-h-0 flex-1 overflow-auto bg-slate-100 p-2">
            <PageImage
              key={`${current.document_id}:${viewPage}`}
              documentId={current.document_id}
              page={viewPage}
              title={current.document_title}
              zoom={zoom}
            />
          </div>
        </>
      )}
    </section>
  );
}

/** Rendered at high resolution so text stays sharp when zoomed; `zoom` is the display width in % of the pane. */
function PageImage({ documentId, page, title, zoom }: { documentId: string; page: number; title: string; zoom: number }) {
  const [state, setState] = useState<"loading" | "ok" | "error">("loading");
  return (
    <div className="relative flex min-h-[300px] items-start justify-center" style={{ width: `${zoom}%` }}>
      {state === "loading" && (
        <span className="absolute top-24">
          <Spinner size={22} />
        </span>
      )}
      {state === "error" ? (
        <p className="pt-24 text-sm text-muted">Page image unavailable</p>
      ) : (
        <img
          src={pageImageUrl(documentId, page, RENDER_ZOOM)}
          alt={`${title}, page ${page}`}
          onLoad={() => setState("ok")}
          onError={() => setState("error")}
          className={`w-full bg-white shadow-card transition-opacity duration-300 ${state === "ok" ? "opacity-100" : "opacity-0"}`}
        />
      )}
    </div>
  );
}

// --- Conversation pane -----------------------------------------------------

function ConversationPane() {
  const { turns, busy, runAsk, workspace } = useApp();
  const [draft, setDraft] = useState("");
  const end = useRef<HTMLDivElement | null>(null);
  const input = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    end.current?.scrollIntoView?.({ behavior: "smooth", block: "end" });
  }, [turns.length, busy]);

  const send = () => {
    if (!draft.trim() || busy) return;
    void runAsk(draft);
    setDraft("");
  };

  return (
    <section
      aria-label="Conversation"
      className="flex min-h-0 flex-col overflow-hidden rounded-2xl border border-line bg-white shadow-card motion-safe:animate-slide-in-right"
    >
      <header className="flex items-center gap-2 border-b border-line px-5 py-3">
        <MessageSquare size={18} className="text-primary" />
        <h2 className="text-[15px] font-semibold">Questions &amp; answers</h2>
        <span className="ml-auto text-xs text-muted">
          {turns.length} {turns.length === 1 ? "question" : "questions"}
        </span>
      </header>

      <div className="min-h-0 flex-1 space-y-5 overflow-auto px-5 py-4">
        {turns.map((t, i) => (
          <TurnView key={t.id} turn={t} pending={i === turns.length - 1 && !t.answer && !t.error && busy?.kind === "ask"} />
        ))}
        <div ref={end} />
      </div>

      <form
        className="border-t border-line px-4 py-3"
        onSubmit={(e) => {
          e.preventDefault();
          send();
        }}
      >
        <div className="flex items-center gap-2">
          <input
            ref={input}
            aria-label="Your question"
            value={draft}
            onChange={(e) => setDraft(e.target.value)}
            placeholder={workspace ? "Ask a follow-up question…" : "Select a workspace first"}
            className="min-w-0 flex-1 rounded-xl border border-line bg-canvas px-4 py-2.5 text-sm outline-none focus:border-primary focus:ring-2 focus:ring-primary/20"
          />
          <button
            type="submit"
            aria-label="Send question"
            disabled={!draft.trim() || !!busy || !workspace}
            title={busy ? "A request is already running" : "Ask"}
            className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary text-white transition-opacity disabled:opacity-40"
          >
            <ArrowRight size={18} />
          </button>
        </div>
        <p className="mt-1.5 text-[11px] text-muted">Each question is answered on its own from the papers in this workspace.</p>
      </form>
    </section>
  );
}

function TurnView({ turn, pending }: { turn: Turn; pending: boolean }) {
  return (
    <article className="space-y-2 motion-safe:animate-rise-in">
      <div className="flex justify-end">
        <p className="max-w-[85%] rounded-2xl rounded-br-md bg-primary px-4 py-2 text-sm text-white">{turn.question}</p>
      </div>
      <div className="rounded-2xl rounded-bl-md border border-line bg-white p-4">
        {pending && <Progress />}
        {turn.error && (
          <p role="alert" className="text-sm text-red-700">
            {turn.error}
          </p>
        )}
        {!pending && !turn.error && !turn.answer && <p className="text-sm text-muted">Waiting for the answer…</p>}
        {turn.answer && <AnswerBlock turnId={turn.id} answer={turn.answer} />}
      </div>
    </article>
  );
}

function AnswerBlock({ turnId, answer }: { turnId: number; answer: AskResponse }) {
  const { focus, setFocus } = useApp();
  const papers = useMemo(() => paperNumbers(answer.citations), [answer]);
  if (answer.refused) return <RefusalCard answer={answer} />;
  const active = focus?.turnId === turnId ? answer.citations[focus.cite] : undefined;
  return (
    <div>
      <AnswerBanner answer={answer} />
      <AnswerText
        answer={answer}
        papers={papers}
        onCite={(i) => setFocus({ turnId, cite: i })}
        activeCite={focus?.turnId === turnId ? focus.cite : undefined}
        className="text-sm leading-relaxed"
      />
      {active && (
        <section
          key={active.chunk_id}
          aria-label="Cited passage"
          className="mt-3 rounded-xl border border-primary/15 bg-violet-50/70 p-3 motion-safe:animate-fade-in"
        >
          <div className="mb-1 flex items-center gap-1.5 text-xs font-semibold text-primary-dark">
            <Quote size={12} /> Cited passage · Paper {papers.get(active.document_id)}, p. {active.page}
          </div>
          <p className="max-h-48 overflow-auto whitespace-pre-line text-[13px] leading-relaxed text-ink/90">{active.text}</p>
        </section>
      )}
      <Takeaways answer={answer} />
      {answer.claims.length > 0 && (
        <details className="mt-3 rounded-lg bg-canvas px-3 py-2 text-[13px]">
          <summary className="cursor-pointer font-medium text-primary-dark">Claim check ({answer.claims.length})</summary>
          <ul className="mt-2 space-y-1.5">
            {answer.claims.map((c) => {
              const l = LABEL[c.label];
              return (
                <li key={c.id} className="flex gap-2">
                  <span aria-hidden>{l.icon}</span>
                  <span className="min-w-0">
                    <span className={`font-medium ${l.cls}`}>{l.text}</span> — {c.text}{" "}
                    {c.citations.map((n) => {
                      const idx = answer.citations.findIndex((x) => x.n === n);
                      return idx < 0 ? null : (
                        <button
                          key={n}
                          type="button"
                          onClick={() => setFocus({ turnId, cite: idx })}
                          className="text-primary hover:underline"
                        >
                          [p.{answer.citations[idx].page}]
                        </button>
                      );
                    })}
                  </span>
                </li>
              );
            })}
          </ul>
          <p className="mt-2 text-[11px] text-muted">The cited passage is the evidence; the verifier can be wrong.</p>
        </details>
      )}
      <p className="mt-2 text-[11px] text-muted">{Math.round(answer.latency_ms / 1000)} s</p>
    </div>
  );
}
