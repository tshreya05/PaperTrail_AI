import { ArrowRight, MessageSquare, Square, Scale, Sparkles, BarChart3, ShieldCheck, Network, BookOpen } from "lucide-react";
import { useMemo, type ReactNode } from "react";
import { citationLabel, paperNumbers } from "../lib";
import { suggestedQuestions } from "../suggestions";
import { ExportMenu } from "./ExportButton";
import { useApp, type Tab } from "../state";
import type { AskStage } from "../api";
import type { AskResponse } from "../types";
import { SmallSelect, Spinner } from "../ui";
import { AnswerTab, RefusalCard } from "./AnswerTab";
import { EvidenceRow, NothingMatchedHint, nothingMatched } from "./EvidenceRows";
import { PassageView } from "./PassageView";
import { formatElapsed } from "../lib";

const LABEL_STYLE = {
  supported: { icon: "✅", text: "Supported", cls: "text-green-700" },
  unsupported: { icon: "⚠️", text: "Unsupported", cls: "text-amber-700" },
  contradicted: { icon: "❌", text: "Contradicted", cls: "text-red-700" },
} as const;

const ASK_STEPS: { stage: AskStage; label: string }[] = [
  { stage: "searching", label: "Searching papers" },
  { stage: "writing", label: "Writing answer" },
  { stage: "checking", label: "Checking claims" },
];
const STAGE_LABEL: Record<AskStage, string> = {
  searching: "Searching papers",
  writing: "Writing answer",
  checking: "Checking claims",
  done: "Done",
  refused: "Refused",
};

/** Stages streamed by /ask-stream; shown only when the stream reported one (the /ask fallback has none). */
function AskStages({ stage }: { stage: AskStage }) {
  const current = ASK_STEPS.findIndex((s) => s.stage === stage);
  const finished = stage === "done" || stage === "refused";
  return (
    <>
      <div className="text-ink" data-testid="ask-stage">
        Now: <span className="font-semibold">{STAGE_LABEL[stage]}</span>
      </div>
      <ol className="mt-1 flex flex-wrap items-center gap-x-2 text-xs text-muted" aria-label="Answer progress">
        {ASK_STEPS.map((s, i) => {
          const state = finished || i < current ? "done" : i === current ? "current" : "todo";
          if (stage === "refused" && i > 0) return null; // retrieval refused: the later steps never ran
          return (
            <li key={s.stage} aria-current={state === "current" ? "step" : undefined} className={state === "current" ? "font-semibold text-primary-dark" : ""}>
              {state === "done" ? "✓ " : ""}
              {s.label}
              {i < ASK_STEPS.length - 1 && stage !== "refused" && <span aria-hidden> →</span>}
            </li>
          );
        })}
      </ol>
    </>
  );
}

export function Progress() {
  const { busy, elapsed } = useApp();
  if (!busy) return null;
  const steps =
    busy.kind === "ask"
      ? "Retrieving passages → Drafting answer → Checking claims"
      : "Retrieving passages per paper → Labelling each paper's stance";
  return (
    <div role="status" aria-live="polite" className="mb-4 flex items-start gap-3 rounded-xl border border-primary/20 bg-violet-50 p-4">
      <Spinner size={20} />
      <div className="min-w-0 text-sm">
        <div className="font-semibold text-primary-dark">
          {busy.kind === "ask" ? "Working on your answer" : "Building the evidence map"} · {formatElapsed(elapsed)}
        </div>
        {busy.kind === "ask" && busy.stage ? <AskStages stage={busy.stage} /> : <div className="text-muted">{steps}</div>}
        <div className="mt-0.5 text-xs text-muted">
          {busy.kind === "ask" ? "A verified answer takes about 2–5 minutes" : "About 2 minutes per paper"} on a local model. You can keep reading the previous result.
        </div>
      </div>
    </div>
  );
}

function ClaimsTab({ answer }: { answer: AskResponse }) {
  const papers = useMemo(() => paperNumbers(answer.citations), [answer]);
  if (answer.refused) return <RefusalCard answer={answer} />;
  if (answer.claims.length === 0) return <p className="text-sm text-muted">Claim verification was not run for this answer.</p>;
  return (
    <ul className="space-y-3">
      {answer.claims.map((c) => {
        const st = LABEL_STYLE[c.label];
        return (
          <li key={c.id} className="rounded-xl border border-line p-4">
            <div className="flex items-start gap-3">
              <span aria-hidden>{st.icon}</span>
              <div className="min-w-0 flex-1">
                <div className={`text-xs font-semibold uppercase tracking-wide ${st.cls}`}>{st.text}</div>
                <p className="text-sm">{c.text}</p>
                <div className="mt-1 flex flex-wrap gap-2 text-xs">
                  {c.citations.map((n) => {
                    const cit = answer.citations.find((x) => x.n === n);
                    return cit ? (
                      <span key={n} className="rounded bg-violet-100 px-1.5 py-0.5 font-medium text-primary-dark">
                        {citationLabel(cit, papers)}
                      </span>
                    ) : null;
                  })}
                </div>
                {c.citations.map((n) => {
                  const cit = answer.citations.find((x) => x.n === n);
                  return cit ? (
                    <blockquote key={n} className="mt-2 line-clamp-3 border-l-2 border-line pl-3 text-xs text-ink/80">
                      {cit.text}
                    </blockquote>
                  ) : null;
                })}
                {c.reason && (
                  <p className="mt-2 text-[11px] text-muted">
                    Verifier’s note (may be unreliable): {c.reason}
                  </p>
                )}
              </div>
            </div>
          </li>
        );
      })}
    </ul>
  );
}

function SourcesTab({ answer }: { answer: AskResponse }) {
  const papers = useMemo(() => paperNumbers(answer.citations), [answer]);
  if (answer.citations.length === 0) return <p className="text-sm text-muted">No sources for this question.</p>;
  return (
    <ul className="space-y-4">
      {answer.citations.map((c) => (
        <li key={c.n} className="rounded-xl border border-line p-4">
          <PassageView
            documentId={c.document_id}
            title={c.document_title}
            page={c.page}
            section={c.section}
            text={c.text}
            paperLabel={citationLabel(c, papers).split(",")[0]}
          />
        </li>
      ))}
    </ul>
  );
}

function MapTab() {
  const { evidence, mapFilter, setPage, openStance } = useApp();
  if (!evidence)
    return (
      <p className="text-sm text-muted">
        No evidence map yet. Type a question and choose “Compare findings across papers”.
      </p>
    );
  const rows = evidence.papers
    .map((p, i) => ({ p, i }))
    .filter(({ p }) => !mapFilter || p.stance === mapFilter);
  return (
    <div>
      <p className="mb-3 text-sm text-muted">
        {evidence.asClaim ? "Claim: " : "Question: "}
        <span className="text-ink">{evidence.question}</span>
        {mapFilter && " · showing contradicting papers only"}
      </p>
      {nothingMatched(evidence) && <NothingMatchedHint />}
      <div className="space-y-3">
        {rows.length === 0 && <p className="text-sm text-muted">No paper contradicts this.</p>}
        {rows.map(({ p, i }) => (
          <EvidenceRow key={p.document_id} paper={p} index={i} expandable onOpenInPaper={() => openStance(evidence, evidence.papers.indexOf(p))} />
        ))}
      </div>
      <button type="button" className="mt-3 text-sm font-medium text-primary hover:underline" onClick={() => setPage("map")}>
        Open full Evidence Map →
      </button>
    </div>
  );
}

const TABS: { id: Tab; label: string; icon: ReactNode }[] = [
  { id: "answer", label: "Answer", icon: <MessageSquare size={14} /> },
  { id: "claims", label: "Claim Verification", icon: <ShieldCheck size={14} /> },
  { id: "map", label: "Cross-Paper Evidence Map", icon: <Network size={14} /> },
  { id: "sources", label: "Sources", icon: <BookOpen size={14} /> },
];

export function AskCard() {
  const app = useApp();
  const { answer, busy, question, setQuestion, tab, setTab, workspace } = app;
  const disabled = !workspace || !!busy;
  const suggestions = useMemo(() => suggestedQuestions(app.docs), [app.docs]);
  const q = question.trim();

  return (
    <section className="card !p-6 flex flex-col gap-4" aria-label="Ask a Question">
      <div className="flex items-center justify-between">
        <h2 className="flex items-center gap-3 text-xl font-bold">
          <span className="flex h-10 w-10 items-center justify-center rounded-xl bg-violet-100"><MessageSquare size={21} className="text-primary" /></span> Ask a Question
        </h2>
        <SmallSelect
          label="Select workspace"
          value={workspace?.name ?? "Select Workspace"}
          items={[
            ...app.workspaces.map((w) => ({
              key: w.id,
              label: w.name,
              selected: w.id === workspace?.id,
              onSelect: () => app.selectWorkspace(w.id),
            })),
            { key: "__new", label: <span className="font-medium text-primary">+ New workspace</span>, onSelect: () => app.setNewWorkspaceOpen(true) },
            ...(workspace
              ? [{ key: "__delete", label: <span className="text-red-700">Delete this workspace…</span>, onSelect: () => app.setDeleteWorkspaceOpen(true) }]
              : []),
          ]}
        />
      </div>

      <form
        className="flex items-center gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          void app.runAsk(question);
        }}
      >
        <div className="flex flex-1 items-center gap-3 rounded-2xl border border-line bg-white px-4 py-3.5 shadow-sm focus-within:border-primary/40">
          <Sparkles size={18} className="text-primary" />
          <input
            ref={(el) => app.registerQuestionInput(el)}
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            aria-label="Your question"
            placeholder="Ask anything about the papers in this workspace…"
            className="min-w-0 flex-1 bg-transparent text-[15px] placeholder:text-muted"
          />
        </div>
        {busy ? (
          <button
            type="button"
            onClick={app.stop}
            aria-label="Stop"
            title="Stop: the question goes back in the box so you can edit it"
            className="flex h-[52px] w-[52px] items-center justify-center rounded-2xl bg-ink text-white shadow-lg hover:opacity-90"
          >
            <Square size={16} fill="currentColor" />
          </button>
        ) : (
          <button
            type="submit"
            aria-label="Send question"
            disabled={disabled || !q}
            title="Ask"
            className="flex h-[52px] w-[52px] items-center justify-center rounded-2xl bg-gradient-to-br from-primary to-primary-dark text-white shadow-lg hover:opacity-95 disabled:cursor-not-allowed disabled:opacity-50"
          >
            <ArrowRight size={18} />
          </button>
        )}
      </form>

      {suggestions.length > 0 && (
        <div className="flex flex-wrap items-center gap-2" aria-label="Suggested questions" role="group">
          <span className="text-xs font-medium text-muted">Try:</span>
          {suggestions.map((sq) => (
            <button
              key={sq}
              type="button"
              disabled={!!busy}
              onClick={() => {
                setQuestion(sq);
                app.focusQuestion();
              }}
              title="Put this question in the box"
              className="max-w-full truncate rounded-full border border-line bg-white px-3 py-1 text-xs text-ink/80 hover:border-primary/40 hover:text-primary-dark disabled:opacity-50"
            >
              {sq}
            </button>
          ))}
        </div>
      )}

      <div className="flex flex-wrap gap-2">
        {[
          { label: "Compare findings across papers", icon: <Sparkles size={13} />, run: () => app.runMap(question) },
          { label: "Verify this claim", icon: <Scale size={13} />, run: () => app.runMap(question, { asClaim: true }) },
          { label: "Show contradictory views", icon: <BarChart3 size={13} />, run: () => app.runMap(question, { filter: "contradicting" }) },
        ].map((c) => (
          <button
            key={c.label}
            type="button"
            disabled={disabled || !q}
            onClick={() => void c.run()}
            className="flex items-center gap-1.5 rounded-lg bg-violet-50 px-3 py-1.5 text-xs font-medium text-primary-dark hover:bg-violet-100 disabled:opacity-50"
          >
            {c.icon} {c.label}
          </button>
        ))}
      </div>

      <div className="rounded-xl border border-line">
        <div className="flex items-center justify-between border-b border-line px-3">
          <div role="tablist" aria-label="Result views" className="flex gap-1 overflow-x-auto">
            {TABS.map((t) => {
              const active = tab === t.id;
              const label = t.id === "sources" ? `Sources (${answer?.citations.length ?? 0})` : t.label;
              return (
                <button
                  key={t.id}
                  role="tab"
                  id={`tab-${t.id}`}
                  aria-selected={active}
                  aria-controls="tab-panel"
                  onClick={() => setTab(t.id)}
                  className={`flex items-center gap-1.5 whitespace-nowrap border-b-2 px-3 py-2 text-xs font-medium ${
                    active ? "border-primary text-primary" : "border-transparent text-ink/70 hover:text-ink"
                  }`}
                >
                  {t.icon} {label}
                </button>
              );
            })}
          </div>
          <ExportMenu
            answer={answer}
            buttonClass="flex items-center gap-1 rounded-lg border border-line px-3 py-1.5 text-xs font-medium"
          />
        </div>

        <div id="tab-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="p-3">
          <Progress />
          {app.error && (
            <div role="alert" className="mb-4 rounded-lg bg-contradicts-bg px-4 py-2 text-sm text-red-800">
              {app.error}
            </div>
          )}
          {tab === "map" ? (
            <MapTab />
          ) : !answer ? (
            <p className="text-sm text-muted">
              {workspace ? "Ask a question to get a cited answer from your papers." : "Create a workspace and upload papers to begin."}
              {!workspace && (
                <button type="button" className="btn-primary mt-3 !py-2" onClick={() => app.setNewWorkspaceOpen(true)}>
                  + Create your first workspace
                </button>
              )}
            </p>
          ) : tab === "answer" ? (
            <AnswerTab answer={answer} />
          ) : tab === "claims" ? (
            <ClaimsTab answer={answer} />
          ) : (
            <SourcesTab answer={answer} />
          )}
        </div>
      </div>
    </section>
  );
}
