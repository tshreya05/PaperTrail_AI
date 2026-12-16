import { CheckCircle2, ChevronLeft, ChevronRight, CornerDownRight, Lightbulb, TriangleAlert } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { pageImageUrl } from "../api";
import { citationLabel, paperNumbers, parseAnswer, unverified } from "../lib";
import { useApp } from "../state";
import type { AskResponse } from "../types";

export function refusalKind(a: AskResponse): { title: string; body: string } {
  const r = a.refusal_reason ?? "";
  if (r.startsWith("I couldn't find")) {
    return {
      title: "No relevant passage found in this workspace",
      body: "None of the uploaded papers contains a passage close enough to this question. Try rephrasing it, or upload a paper that covers the topic.",
    };
  }
  if (r.startsWith("The papers' first pages")) {
    return {
      title: "The papers don't state this",
      body: "This question asks about the papers themselves (date, venue or authors), and their first pages don't print it.",
    };
  }
  if (r.startsWith("An answer was drafted")) {
    return {
      title: "The drafted answer could not be verified",
      body: "An answer was drafted, but none of its claims could be verified against the cited passages, so it is not shown.",
    };
  }
  return {
    title: "The passages found don't answer this",
    body: "Relevant passages were found, but they do not contain an answer to this question.",
  };
}

/** A refusal from the relevance threshold, with passages to answer from (top_score is null when nothing
 *  was retrieved, and forcing could not help). Model refusals and verification refusals do not qualify. */
export const canAnswerAnyway = (a: AskResponse) =>
  a.refused && (a.refusal_reason ?? "").startsWith("I couldn't find") && a.top_score !== null;

/** A refusal, with an "Answer anyway" button when the threshold refused, followed by the closest
 *  passages retrieval found. `onOpenPassage`, when given, opens a passage's page in the paper pane. */
export function RefusalCard({ answer, onOpenPassage }: { answer: AskResponse; onOpenPassage?: (i: number) => void }) {
  const app = useApp();
  const k = refusalKind(answer);
  const closest = answer.closest_passages ?? [];
  return (
    <div>
      <div role="status" className="rounded-xl border border-line bg-canvas p-5">
        <div className="text-sm font-semibold">{k.title}</div>
        <p className="mt-1 text-sm text-muted">{k.body}</p>
        {canAnswerAnyway(answer) && (
          <div className="mt-3 flex flex-wrap items-center gap-3">
            <button
              type="button"
              disabled={!!app.busy}
              onClick={() => void app.runAsk(answer.question, { force: true })}
              className="rounded-lg border border-primary/40 bg-white px-3 py-1.5 text-xs font-semibold text-primary hover:bg-violet-50 disabled:opacity-50"
            >
              Answer anyway
            </button>
            <span className="text-xs text-muted">
              Asks the model with the closest passages. The answer will be marked low confidence.
            </span>
          </div>
        )}
      </div>
      {closest.length > 0 && (
        <section aria-label="Closest passages found" className="mt-3">
          <h3 className="mb-2 text-xs font-semibold text-ink/80">Closest passages found (these did not answer the question)</h3>
          <ul className="space-y-2">
            {closest.map((p, i) => (
              <li key={p.chunk_id} className="rounded-xl border border-line bg-white p-3 text-[13px]">
                <div className="flex items-baseline justify-between gap-2">
                  <span className="min-w-0 truncate font-semibold">
                    {p.document_title} <span className="font-normal text-muted">· p. {p.page}</span>
                    {p.section && <span className="font-normal text-muted"> · {p.section.split(" > ").slice(-1)[0]}</span>}
                  </span>
                  {onOpenPassage && (
                    <button
                      type="button"
                      onClick={() => onOpenPassage(i)}
                      aria-label={`Open ${p.document_title}, page ${p.page}`}
                      className="shrink-0 text-xs font-semibold text-primary hover:underline"
                    >
                      Open page {p.page} →
                    </button>
                  )}
                </div>
                <p className="mt-1 line-clamp-4 text-ink/80">{p.text}</p>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}

/** Green "grounded in N sources" banner, or amber when some claims could not be verified; a forced
 *  answer gets a low-confidence banner above that. */
/** For a follow-up rewritten into a complete question: the question that was actually answered. */
export function AskedAs({ answer, className = "" }: { answer: AskResponse; className?: string }) {
  if (!answer.typed_question) return null;
  return (
    <p className={`flex items-start gap-1.5 text-xs text-muted ${className}`}>
      <CornerDownRight size={13} className="mt-0.5 shrink-0" />
      <span>
        Answered as: <span className="font-medium text-ink/80">“{answer.question}”</span>
      </span>
    </p>
  );
}

export function AnswerBanner({ answer }: { answer: AskResponse }) {
  return (
    <>
      {answer.low_confidence && (
        <div role="alert" className="mb-2 flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-4 py-2 text-sm text-amber-900">
          <TriangleAlert size={16} className="mt-0.5 shrink-0" />
          <span>
            <span className="font-semibold">Low confidence: answered anyway.</span> No passage was relevant enough to
            answer normally ({answer.low_confidence_reason}). Check the cited passages before relying on this.
          </span>
        </div>
      )}
      <GroundingBanner answer={answer} />
    </>
  );
}

function GroundingBanner({ answer }: { answer: AskResponse }) {
  const warn = unverified(answer);
  const n = answer.citations.length;
  return warn ? (
    <div role="status" className="mb-3 flex items-center gap-2 rounded-lg bg-unaddressed-bg px-4 py-2 text-sm text-amber-800">
      <TriangleAlert size={16} />
      {warn.count} of {warn.total} claims could not be verified — tagged in the answer
    </div>
  ) : (
    <div role="status" className="mb-3 flex items-center gap-2 rounded-lg bg-green-50 px-4 py-2 text-sm text-green-800">
      <CheckCircle2 size={16} className="text-supports" />
      Answer grounded in {n} {n === 1 ? "source" : "sources"} • with page citations
    </div>
  );
}

/** The answer text with [n] markers rendered as citation buttons and the verifier's tags as pills. */
export function AnswerText({
  answer,
  papers,
  onCite,
  activeCite,
  className = "text-[13px] leading-relaxed",
}: {
  answer: AskResponse;
  papers: Map<string, number>;
  onCite: (index: number) => void;
  activeCite?: number;
  className?: string;
}) {
  const cites = answer.citations;
  return (
    <p className={className}>
      {parseAnswer(answer.final_answer).map((s, i) => {
        if (s.kind === "text") return <span key={i}>{s.text}</span>;
        if (s.kind === "tag")
          return (
            <span
              key={i}
              title={s.label === "unsupported" ? "The cited passage does not support this claim" : "The cited passage contradicts this claim"}
              className={`mx-0.5 rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                s.label === "unsupported" ? "bg-unaddressed-bg text-amber-800" : "bg-contradicts-bg text-red-700"
              }`}
            >
              {s.label === "unsupported" ? "⚠ unsupported" : "✖ contradicted"}
            </span>
          );
        const idx = cites.findIndex((c) => c.n === s.n);
        if (idx < 0) return <span key={i}>[{s.n}]</span>;
        return (
          <button
            key={i}
            type="button"
            onClick={() => onCite(idx)}
            className={`mx-0.5 rounded px-0.5 font-medium text-primary transition-colors hover:underline ${
              activeCite === idx ? "bg-violet-100" : ""
            }`}
          >
            [{citationLabel(cites[idx], papers)}]
          </button>
        );
      })}
    </p>
  );
}

/** The claims the verifier labelled supported. */
export function Takeaways({ answer, limit = 4 }: { answer: AskResponse; limit?: number }) {
  const takeaways = answer.claims.filter((c) => c.label === "supported");
  if (takeaways.length === 0) return null;
  return (
    <section className="mt-3 border-t border-line pt-2" aria-label="Key takeaways">
      <h3 className="mb-2 flex items-center gap-2 text-sm font-semibold text-primary-dark">
        <Lightbulb size={16} className="text-unaddressed" /> Key Takeaways (verified claims)
      </h3>
      <ul className="space-y-1 text-[13px]">
        {takeaways.slice(0, limit).map((c) => (
          <li key={c.id} className="flex gap-2">
            <span className="mt-[7px] h-1.5 w-1.5 shrink-0 rounded-full bg-primary" />
            {c.text}
          </li>
        ))}
      </ul>
    </section>
  );
}

export function AnswerTab({ answer }: { answer: AskResponse }) {
  const papers = useMemo(() => paperNumbers(answer.citations), [answer]);
  const [sel, setSel] = useState(0);
  const [picked, setPicked] = useState(false);
  useEffect(() => {
    setSel(0);
    setPicked(false);
  }, [answer]);

  if (answer.refused)
    return (
      <>
        <AskedAs answer={answer} className="mb-3" />
        <RefusalCard answer={answer} />
      </>
    );

  const cites = answer.citations;
  const current = cites[sel];
  const select = (i: number) => {
    setSel(i);
    setPicked(true);
  };

  return (
    <div>
      <AskedAs answer={answer} className="mb-3" />
      <AnswerBanner answer={answer} />

      <div className="flex gap-5">
        <div className="min-w-0 flex-1">
          <AnswerText answer={answer} papers={papers} onCite={select} />
          <Takeaways answer={answer} />
        </div>

        {current && (
          <figure className="hidden w-[180px] shrink-0 sm:block">
            <img
              src={pageImageUrl(current.document_id, current.page, 1)}
              alt={`${current.document_title}, page ${current.page}`}
              className="h-[180px] w-[180px] rounded-2xl border border-line object-cover object-top"
            />
            <figcaption className="mt-1 text-center text-[11px] text-muted">
              {citationLabel(current, papers)}
            </figcaption>
          </figure>
        )}
      </div>

      {picked && current && (
        <div className="mt-3 rounded-xl bg-canvas p-3 text-xs leading-relaxed text-ink/80">
          <div className="mb-1 font-semibold">
            {citationLabel(current, papers)} · {current.document_title}
          </div>
          <div className="max-h-28 overflow-auto whitespace-pre-line">{current.text}</div>
        </div>
      )}

      {cites.length > 0 && (
        <div className="mt-3 flex flex-wrap items-center justify-center gap-3">
          <div className="flex items-center gap-1 text-sm text-muted">
            <button
              type="button"
              aria-label="Previous source"
              disabled={sel === 0}
              onClick={() => select(sel - 1)}
              className="rounded-full border border-line p-1 disabled:opacity-40"
            >
              <ChevronLeft size={14} />
            </button>
            <span aria-live="polite">
              {sel + 1} / {cites.length}
            </span>
            <button
              type="button"
              aria-label="Next source"
              disabled={sel >= cites.length - 1}
              onClick={() => select(sel + 1)}
              className="rounded-full border border-line p-1 disabled:opacity-40"
            >
              <ChevronRight size={14} />
            </button>
          </div>
          <div className="flex flex-wrap gap-2">
            {cites.map((c, i) => (
              <button
                key={c.n}
                type="button"
                aria-pressed={i === sel}
                onClick={() => select(i)}
                className={`rounded-lg px-2.5 py-1 text-xs font-medium ${
                  i === sel ? "bg-primary text-white" : "bg-violet-100 text-primary-dark hover:bg-violet-200"
                }`}
              >
                Paper {papers.get(c.document_id)} <span className="opacity-70">p.{c.page}</span>
              </button>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
