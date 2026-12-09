import { BookOpenText, ChevronDown, ChevronRight, FileText } from "lucide-react";
import { useState } from "react";
import { stanceOpenable, useApp } from "../state";
import type { EvidenceMap, PaperStance } from "../types";
import { STANCE_STYLE, StancePill } from "../ui";

export const RULE_TEXT: Record<string, string> = {
  "rule:below_threshold": "No passage in this paper was relevant enough to the question, so no stance was assigned.",
  "rule:no_passages": "No passages from this paper were retrieved for this question.",
  "rule:quote_not_found": "The model's quoted evidence could not be found in the paper, so this was set to Not Addressed.",
  "rule:other_work": "The evidence described other papers' work rather than this paper's own findings, so this was set to Not Addressed.",
};

export const isRule = (p: PaperStance) => p.source.startsWith("rule:");

export function EvidenceRow({
  paper,
  index,
  expandable,
  onOpen,
  onOpenInPaper,
}: {
  paper: PaperStance;
  index: number;
  expandable: boolean;
  onOpen?: () => void;
  /** Open this paper's deciding page in the reading view. */
  onOpenInPaper?: () => void;
}) {
  const [open, setOpen] = useState(false);
  const st = STANCE_STYLE[paper.stance];
  const rule = isRule(paper);
  const page = paper.passage?.page;
  const Chevron = expandable && open ? ChevronDown : ChevronRight;
  return (
    <div className={`rounded-xl border ${st.tint} ${rule ? "opacity-75 saturate-50" : ""}`}>
      <button
        type="button"
        aria-expanded={expandable ? open : undefined}
        onClick={() => (expandable ? setOpen((o) => !o) : onOpen?.())}
        className="flex w-full items-center gap-3 rounded-xl p-2.5 text-left"
      >
        <span className="flex h-9 w-8 shrink-0 items-center justify-center rounded-lg bg-white/80">
          <FileText size={20} className={st.icon} />
        </span>
        <span className="min-w-0 flex-1">
          <span className="block text-sm font-bold">Paper {index + 1}</span>
          <span className="block truncate text-xs text-ink/80">{paper.title}</span>
          {paper.quote && (
            <span className="mt-1 block text-[11px] italic leading-snug text-ink/70">
              <span className="line-clamp-1">“{paper.quote}”</span>
              {page != null && <span className="not-italic"> • p. {page}</span>}
            </span>
          )}
          {!paper.quote && rule && <span className="mt-1 block text-[11px] text-muted">Rule-based result</span>}
        </span>
        <StancePill stance={paper.stance} />
        <Chevron size={16} className="shrink-0 text-ink/60" aria-hidden />
      </button>
      {expandable && open && (
        <div className="space-y-2 border-t border-white/70 px-4 pb-4 pt-3 text-sm">
          <p className={rule ? "text-ink/80" : ""}>
            <span className="font-semibold">Why: </span>
            {rule ? RULE_TEXT[paper.source] ?? paper.reason : paper.reason}
          </p>
          {rule && paper.reason && paper.source !== "rule:below_threshold" && paper.source !== "rule:no_passages" && (
            <p className="text-xs text-muted">Model's note: {paper.reason}</p>
          )}
          {paper.passage && !(paper.source === "rule:below_threshold") && (
            <div className="rounded-lg bg-white/70 p-3 text-xs leading-relaxed text-ink/80">
              <div className="mb-1 font-semibold text-muted">Deciding passage · p. {paper.passage.page}</div>
              <div className="max-h-40 overflow-auto whitespace-pre-line">{paper.passage.text}</div>
            </div>
          )}
          {onOpenInPaper && stanceOpenable(paper) && (
            <button
              type="button"
              onClick={onOpenInPaper}
              className="flex items-center gap-1.5 text-sm font-semibold text-primary hover:underline"
            >
              <BookOpenText size={15} /> Open in paper (p. {paper.passage!.page})
            </button>
          )}
        </div>
      )}
    </div>
  );
}

/** True when no paper was judged by the model: every paper fell below the relevance threshold or had no passages. */
export const nothingMatched = (m: EvidenceMap) =>
  m.papers.length > 0 && m.papers.every((p) => p.source === "rule:below_threshold" || p.source === "rule:no_passages");

export function NothingMatchedHint() {
  const app = useApp();
  return (
    <div role="note" className="mb-4 rounded-xl border border-primary/20 bg-violet-50 p-4 text-sm">
      <div className="font-semibold text-primary-dark">No paper was relevant enough to take a stance</div>
      <p className="mt-1 text-ink/80">
        The evidence map works on a yes/no question or a specific claim, for example "Does self-attention outperform
        recurrence on translation?". Requests like "summarize the paper" don't fit it.
      </p>
      <button
        type="button"
        className="mt-2 font-semibold text-primary hover:underline"
        onClick={() => {
          app.setPage("workspace");
          setTimeout(app.focusQuestion, 0);
        }}
      >
        Use "Ask a Question" for summaries and open questions →
      </button>
    </div>
  );
}
