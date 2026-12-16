import { ArrowLeft, ArrowRight, BookOpen, Download, Square, ChevronLeft, ChevronRight, Highlighter, History, MessageSquare, MessageSquarePlus, Quote, RotateCcw, ZoomIn, ZoomOut } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { api, pageImageUrl } from "../api";
import { paperNumbers } from "../lib";
import { stanceOpenable, useApp, type Turn } from "../state";
import type { AskResponse, EvidenceMap, HighlightSpan } from "../types";
import { Spinner, StancePill } from "../ui";
import { AnswerBanner, AnswerText, AskedAs, RefusalCard, Takeaways } from "./AnswerTab";
import { Progress } from "./AskCard";
import { ExportMenu, ExportStatus, useExport } from "./ExportButton";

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
  const { closeReading, workspace, setPage, newChat, focusQuestion, busy, turns } = useApp();
  const ex = useExport();
  const saved = turns.filter((t) => t.answer || t.map);
  const exportChat = () => {
    if (ex.busy || saved.length === 0) return;
    void ex.chat(
      saved[0].question,
      saved.map((t) => ({ question: t.question, answer: t.answer, map: t.map })),
    );
  };
  return (
    <div className="mt-3 flex h-[calc(100vh-7.5rem)] min-h-[520px] flex-col motion-safe:animate-fade-in">
      <div className="mb-3 flex items-center gap-3">
        <button
          type="button"
          onClick={closeReading}
          aria-label="Back to dashboard"
          className="flex items-center gap-1.5 rounded-lg border border-line bg-white px-3 py-1.5 text-sm font-medium text-primary-dark shadow-card hover:bg-violet-50"
        >
          <ArrowLeft size={15} /> Dashboard
        </button>
        <span className="min-w-0 flex-1 truncate text-sm text-muted">
          Reading mode{workspace ? ` · ${workspace.name}` : ""}
        </span>
        <button
          type="button"
          onClick={() => {
            closeReading();
            setPage("history");
          }}
          aria-label="Chat history"
          className="flex shrink-0 items-center gap-1.5 rounded-lg border border-line bg-white px-3 py-1.5 text-sm font-medium text-ink shadow-card hover:bg-violet-50"
        >
          <History size={15} /> History
        </button>
        {ex.message && <ExportStatus message={ex.message} className="min-w-0 truncate" />}
        <button
          type="button"
          onClick={exportChat}
          disabled={ex.busy || saved.length === 0}
          aria-label="Export chat"
          title="Save this chat as Markdown, with its quotes and a reference list"
          className="flex shrink-0 items-center gap-1.5 rounded-lg border border-line bg-white px-3 py-1.5 text-sm font-medium text-ink shadow-card hover:bg-violet-50 disabled:opacity-50"
        >
          <Download size={15} /> {ex.busy ? "Exporting…" : "Export chat"}
        </button>
        <button
          type="button"
          onClick={() => {
            newChat();
            setTimeout(() => focusQuestion(), 0);
          }}
          disabled={!!busy || turns.length === 0}
          title={busy ? "A request is already running" : "Start a new chat; this one stays in History"}
          className="flex shrink-0 items-center gap-1.5 rounded-lg border border-line bg-white px-3 py-1.5 text-sm font-medium text-primary-dark shadow-card hover:bg-violet-50 disabled:opacity-50"
        >
          <MessageSquarePlus size={15} /> New chat
        </button>
      </div>
      <div className="grid min-h-0 flex-1 grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <PaperPane />
        <ConversationPane />
      </div>
    </div>
  );
}

// --- Paper pane ------------------------------------------------------------

/** What the paper pane shows: one cited passage (answer) or one paper's deciding passage (evidence map). */
interface Target {
  key: string;
  documentId: string;
  title: string;
  label: string; // "Paper 1"
  page: number;
  section: string | null;
  text: string;
  quotes: string[]; // exact phrases to highlight strongly
}

/** One entry per citation (answers) or per paper (evidence maps); null where a paper cannot be opened. */
function targetsFor(turn: Turn | undefined): (Target | null)[] {
  if (turn?.map) {
    return turn.map.papers.map((p, i) =>
      stanceOpenable(p)
        ? {
            key: `${p.document_id}:${p.passage!.id}`,
            documentId: p.document_id,
            title: p.title,
            label: `Paper ${i + 1}`,
            page: p.passage!.page,
            section: p.passage!.section,
            text: p.passage!.text,
            quotes: p.quote_found && p.quote.trim() ? [p.quote.trim()] : [],
          }
        : null,
    );
  }
  const answer = turn?.answer;
  if (!answer) return [];
  if (answer.refused) {
    // A refusal has no citations; its closest passages can be opened instead.
    return (answer.closest_passages ?? []).map((p, i) => ({
      key: p.chunk_id,
      documentId: p.document_id,
      title: p.document_title,
      label: `Closest ${i + 1}`,
      page: p.page,
      section: p.section || null,
      text: p.text,
      quotes: [],
    }));
  }
  const papers = paperNumbers(answer.citations);
  return answer.citations.map((c) => ({
    key: c.chunk_id,
    documentId: c.document_id,
    title: c.document_title,
    label: `Paper ${papers.get(c.document_id)}`,
    page: c.page,
    section: c.section,
    text: c.text,
    quotes: [
      ...new Set(
        (answer.sentences ?? [])
          .filter((s) => s.citations.includes(c.n) && s.quote_found && s.quote.trim())
          .map((s) => s.quote.trim()),
      ),
    ],
  }));
}

function PaperPane() {
  const { turns, focus, setFocus, docs, busy } = useApp();
  const turn = turns.find((t) => t.id === focus?.turnId);
  const targets = useMemo(() => targetsFor(turn), [turn]);
  const current = focus ? targets[focus.cite] ?? undefined : undefined;
  const openable = targets.map((t, i) => ({ t, i })).filter((x): x is { t: Target; i: number } => x.t !== null);
  const isMap = !!turn?.map;
  const nPages = docs.find((d) => d.id === current?.documentId)?.n_pages ?? current?.page ?? 1;

  const [viewPage, setViewPage] = useState(current?.page ?? 1);
  const [zoom, setZoom] = useState(100);
  const [highlightOn, setHighlightOn] = useState(true);
  useEffect(() => {
    if (current) setViewPage(current.page);
  }, [current]);
  const spans = useHighlights(current);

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
                  {current.label}
                  {isMap && <span className="ml-2 normal-case tracking-normal text-muted">· deciding passage</span>}
                </div>
                <h2 className="truncate text-[15px] font-semibold text-ink" title={current.title}>
                  {current.title}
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
              {openable.length > 1 && (
                <div className="flex flex-wrap gap-2" role="tablist" aria-label="Sources">
                  {openable.map(({ t: c, i }) => (
                    <button
                      key={c.key}
                      type="button"
                      role="tab"
                      aria-selected={i === focus!.cite}
                      onClick={() => setFocus({ turnId: turn!.id, cite: i })}
                      className={`rounded-lg px-2.5 py-1 text-xs font-medium transition-colors ${
                        i === focus!.cite ? "bg-primary text-white" : "bg-violet-100 text-primary-dark hover:bg-violet-200"
                      }`}
                    >
                      {c.label} <span className="opacity-70">p.{c.page}</span>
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
              <button
                type="button"
                aria-pressed={highlightOn}
                onClick={() => setHighlightOn((v) => !v)}
                title={
                  isMap
                    ? "Yellow: the quote that decided the stance. Light yellow: the rest of the deciding passage."
                    : "Yellow: the exact phrase the answer quoted. Light yellow: the rest of the cited passage."
                }
                className={`ml-auto flex items-center gap-1 rounded-md px-2 py-1 text-xs font-medium transition-colors ${
                  highlightOn ? "bg-yellow-100 text-yellow-900" : "text-muted hover:bg-violet-50"
                }`}
              >
                <Highlighter size={13} /> Highlight
              </button>
              <div className="flex items-center gap-1 text-xs text-muted" aria-label="Zoom">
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
              key={`${current.documentId}:${viewPage}`}
              documentId={current.documentId}
              page={viewPage}
              title={current.title}
              zoom={zoom}
              spans={highlightOn && viewPage === current.page ? spans : undefined}
            />
          </div>
        </>
      )}
    </section>
  );
}

/** Rendered at high resolution so text stays sharp when zoomed; `zoom` is the display width in % of the pane. */
function PageImage({
  documentId,
  page,
  title,
  zoom,
  spans,
}: {
  documentId: string;
  page: number;
  title: string;
  zoom: number;
  spans?: HighlightSpan[];
}) {
  const [state, setState] = useState<"loading" | "ok" | "error">("loading");
  const target = useRef<HTMLDivElement | null>(null);
  const boxes = (spans ?? []).flatMap((s, si) => s.rects.map((r, ri) => ({ kind: s.kind, r, key: `${si}-${ri}` })));
  const first = boxes.find((b) => b.kind === "quote") ?? boxes[0];

  // Bring the answer's evidence into view once the page and its highlights are ready.
  useEffect(() => {
    if (state === "ok" && first) target.current?.scrollIntoView?.({ behavior: "smooth", block: "center" });
  }, [state, first?.key, zoom]); // eslint-disable-line react-hooks/exhaustive-deps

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
      {state === "ok" && boxes.length > 0 && (
        <div className="pointer-events-none absolute inset-0" aria-label="Highlights" role="group">
          {boxes.map((b) => (
            <div
              key={b.key}
              ref={b === first ? target : undefined}
              data-kind={b.kind}
              title={b.kind === "quote" ? "Quoted by the answer" : "Cited passage"}
              className={`absolute rounded-sm mix-blend-multiply motion-safe:animate-fade-in ${
                b.kind === "quote" ? "bg-yellow-300/70" : "bg-yellow-200/40"
              }`}
              style={{
                left: `${b.r[0] * 100 - 0.3}%`,
                top: `${b.r[1] * 100 - 0.15}%`,
                width: `${(b.r[2] - b.r[0]) * 100 + 0.6}%`,
                height: `${(b.r[3] - b.r[1]) * 100 + 0.3}%`,
              }}
            />
          ))}
        </div>
      )}
    </div>
  );
}

/** Highlight boxes for the target on its page: the passage (light) and the exact quoted phrases (strong).
 * Fetched once per target. */
function useHighlights(target: Target | undefined): HighlightSpan[] | undefined {
  const [spans, setSpans] = useState<HighlightSpan[] | undefined>(undefined);
  const cache = useRef(new Map<string, HighlightSpan[]>());
  useEffect(() => {
    if (!target) return setSpans(undefined);
    const key = `${target.key}|${target.quotes.join("|")}`;
    const hit = cache.current.get(key);
    if (hit) return setSpans(hit);
    setSpans(undefined);
    let live = true;
    api
      .highlights(target.documentId, target.page, [
        { kind: "passage", text: target.text },
        ...target.quotes.map((q) => ({ kind: "quote" as const, text: q })),
      ])
      .then((r) => {
        cache.current.set(key, r.spans);
        if (live) setSpans(r.spans);
      })
      .catch(() => live && setSpans([])); // no highlight rather than an error over the page
    return () => {
      live = false;
    };
  }, [target]);
  return spans;
}

// --- Conversation pane -----------------------------------------------------

function ConversationPane() {
  const { turns, busy, runAsk, workspace, stop, stoppedQuestion } = useApp();
  const [draft, setDraft] = useState("");
  const end = useRef<HTMLDivElement | null>(null);
  const input = useRef<HTMLInputElement | null>(null);

  // A stopped question comes back into the box, ready to edit and send again.
  useEffect(() => {
    if (!stoppedQuestion) return;
    setDraft(stoppedQuestion.text);
    input.current?.focus();
  }, [stoppedQuestion]);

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
          {busy ? (
            <button
              type="button"
              onClick={stop}
              aria-label="Stop"
              title="Stop: the question goes back in the box so you can edit it"
              className="flex h-10 w-10 items-center justify-center rounded-xl bg-ink text-white hover:opacity-90"
            >
              <Square size={14} fill="currentColor" />
            </button>
          ) : (
            <button
              type="submit"
              aria-label="Send question"
              disabled={!draft.trim() || !workspace}
              title="Ask"
              className="flex h-10 w-10 items-center justify-center rounded-xl bg-primary text-white transition-opacity disabled:opacity-40"
            >
              <ArrowRight size={18} />
            </button>
          )}
        </div>
        <p className="mt-1.5 text-[11px] text-muted">Follow-ups like “Who wrote it?” use the previous answers; each is searched again in this workspace’s papers.</p>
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
      {turn.answer && <AskedAs answer={turn.answer} className="justify-end pr-1" />}
      <div className="rounded-2xl rounded-bl-md border border-line bg-white p-4">
        {pending && <Progress />}
        {turn.error && (
          <p role="alert" className="text-sm text-red-700">
            {turn.error}
          </p>
        )}
        {!pending && !turn.error && !turn.answer && !turn.map && <p className="text-sm text-muted">Waiting for the answer…</p>}
        {turn.answer && <AnswerBlock turnId={turn.id} answer={turn.answer} />}
        {turn.map && <MapBlock turnId={turn.id} map={turn.map} />}
      </div>
    </article>
  );
}

/** An evidence map in the conversation: one row per paper; clicking a row opens its deciding page. */
function MapBlock({ turnId, map }: { turnId: number; map: EvidenceMap }) {
  const { focus, setFocus } = useApp();
  return (
    <div>
      <div className="mb-2 text-xs font-semibold uppercase tracking-wide text-primary">Cross-paper evidence map</div>
      <ul className="space-y-2" aria-label="Paper stances">
        {map.papers.map((p, i) => {
          const can = stanceOpenable(p);
          const active = focus?.turnId === turnId && focus.cite === i;
          return (
            <li key={p.document_id}>
              <button
                type="button"
                disabled={!can}
                aria-pressed={active}
                onClick={() => setFocus({ turnId, cite: i })}
                title={can ? "Open the deciding page" : "No deciding passage to show"}
                className={`w-full rounded-xl border p-3 text-left text-sm transition-colors ${
                  active ? "border-primary bg-violet-50" : "border-line hover:bg-violet-50/60"
                } disabled:cursor-default disabled:opacity-60 disabled:hover:bg-transparent`}
              >
                <span className="flex items-center gap-2">
                  <span className="font-semibold">Paper {i + 1}</span>
                  <span className="min-w-0 flex-1 truncate text-xs text-muted">{p.title}</span>
                  <StancePill stance={p.stance} />
                </span>
                {p.quote && (
                  <span className="mt-1 block text-[12px] italic text-ink/75">
                    “{p.quote}”{p.passage ? <span className="not-italic text-muted"> · p. {p.passage.page}</span> : null}
                  </span>
                )}
                <span className="mt-1 block text-[12px] text-ink/70">{p.reason}</span>
              </button>
            </li>
          );
        })}
      </ul>
      <p className="mt-2 text-[11px] text-muted">The evidence map is experimental: check each stance against its highlighted quote.</p>
    </div>
  );
}

function AnswerBlock({ turnId, answer }: { turnId: number; answer: AskResponse }) {
  const { focus, setFocus } = useApp();
  const papers = useMemo(() => paperNumbers(answer.citations), [answer]);
  const exportRow = (
    <div className="mb-2 flex justify-end">
      <ExportMenu answer={answer} />
    </div>
  );
  if (answer.refused)
    return (
      <div>
        {exportRow}
        <RefusalCard answer={answer} onOpenPassage={(i) => setFocus({ turnId, cite: i })} />
      </div>
    );
  const active = focus?.turnId === turnId ? answer.citations[focus.cite] : undefined;
  return (
    <div>
      {exportRow}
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
      <p className="mt-2 text-[11px] text-muted">{answer.latency_ms < 1000 ? "under 1 s" : `${Math.round(answer.latency_ms / 1000)} s`}</p>
    </div>
  );
}
