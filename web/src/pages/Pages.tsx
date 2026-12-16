import { BookMarked, Download, MessageSquare, MessageSquarePlus, Trash2, Upload } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import { api } from "../api";
import { Donut } from "../components/EvidenceCard";
import { EvidenceRow, NothingMatchedHint, nothingMatched } from "../components/EvidenceRows";
import { Progress } from "../components/AskCard";
import { ExportStatus, useExport } from "../components/ExportButton";
import { WorkspacePill } from "../components/TopBar";
import { useApp } from "../state";
import type { AskResponse, EvalRate, EvaluationLatest, EvidenceMap } from "../types";
import { PdfIcon, STANCE_STYLE, Spinner } from "../ui";

function PageTitle({ title, sub, action }: { title: string; sub?: string; action?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="text-[28px] font-bold">{title}</h1>
        {sub && <p className="text-sm text-muted">{sub}</p>}
      </div>
      {action}
    </div>
  );
}

export function PapersPage() {
  const app = useApp();
  const exporter = useExport();
  const [err, setErr] = useState<string | null>(null);
  async function remove(id: string, name: string) {
    if (!window.confirm(`Remove "${name}" from this workspace?`)) return;
    try {
      await api.deleteDocument(id);
      await app.refreshDocs();
    } catch (e) {
      setErr((e as Error).message);
    }
  }
  return (
    <div>
      <PageTitle
        title="My Papers"
        sub={app.workspace ? `Papers in “${app.workspace.name}”` : "No workspace selected"}
        action={
          <div className="flex flex-wrap items-center gap-3">
            <WorkspacePill
              label="Workspace for My Papers"
              className="max-w-[260px] border border-line bg-white py-2.5 shadow-card hover:bg-violet-50"
            />
            <button
              type="button"
              disabled={exporter.busy || app.docs.length === 0}
              onClick={() => app.workspace && void exporter.bibtex(undefined, app.workspace.name)}
              title="Download a BibTeX entry for every paper in this workspace"
              className="inline-flex items-center gap-2 rounded-xl border border-line bg-white px-4 py-2.5 text-sm font-medium text-ink shadow-card hover:bg-violet-50 disabled:opacity-50"
            >
              <BookMarked size={16} /> {exporter.busy ? "Exporting…" : "Export BibTeX"}
            </button>
            <button className="btn-primary" onClick={() => app.setUploadOpen(true)}>
              <Upload size={16} /> Upload papers
            </button>
          </div>
        }
      />
      {err && <div role="alert" className="mb-4 rounded-lg bg-contradicts-bg px-4 py-2 text-sm text-red-800">{err}</div>}
      {exporter.message && <ExportStatus message={exporter.message} className="-mt-2 mb-3 text-right text-xs" />}
      <div className="card !p-2">
        {app.docs.length === 0 && <p className="p-4 text-sm text-muted">No papers yet. Upload a PDF to start.</p>}
        <ul className="divide-y divide-line">
          {app.docs.map((d) => (
            <li key={d.id} className="flex items-center gap-4 p-4">
              <PdfIcon />
              <div className="min-w-0 flex-1">
                <div className="truncate font-semibold">{d.title || d.filename}</div>
                <div className="truncate text-xs text-muted">
                  {d.filename} · {d.n_pages} pages · {d.n_chunks} passages
                </div>
              </div>
              <button
                aria-label={`Remove ${d.title || d.filename}`}
                className="rounded-lg p-2 text-muted hover:bg-canvas hover:text-contradicts"
                onClick={() => void remove(d.id, d.title || d.filename)}
              >
                <Trash2 size={18} />
              </button>
            </li>
          ))}
        </ul>
      </div>
    </div>
  );
}

/** "Today 14:05", "Yesterday 09:12", "12 Dec 2026". */
export function chatTime(iso: string, now = new Date()): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "";
  const time = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const day = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((day(now) - day(d)) / 86_400_000);
  if (diff === 0) return `Today ${time}`;
  if (diff === 1) return `Yesterday ${time}`;
  return d.toLocaleDateString([], { day: "numeric", month: "short", year: "numeric" });
}

export function HistoryPage() {
  const app = useApp();
  const ex = useExport();
  const [err, setErr] = useState<string | null>(null);
  const exportChat = (id: string, title: string) => {
    if (ex.busy) return;
    void ex.chat(title, async () => {
      const chat = await api.conversation(id);
      return chat.turns.map((t) =>
        t.kind === "map" ? { question: t.question, map: t.data as EvidenceMap } : { question: t.question, answer: t.data as AskResponse },
      );
    });
  };
  const startNew = () => {
    app.newChat();
    app.setPage("workspace");
    app.closeReading();
    setTimeout(() => app.focusQuestion(), 0);
  };
  async function remove(id: string, title: string) {
    if (!window.confirm(`Delete the chat "${title}"? Its questions and answers cannot be recovered.`)) return;
    try {
      await app.deleteChat(id);
      setErr(null);
    } catch (e) {
      setErr((e as Error).message);
    }
  }
  return (
    <div>
      <PageTitle
        title="Chat history"
        sub={app.workspace ? `Saved chats in “${app.workspace.name}”` : "No workspace selected"}
        action={
          <div className="flex flex-wrap items-center gap-3">
            <WorkspacePill
              label="Workspace for Chat history"
              className="max-w-[260px] border border-line bg-white py-2.5 shadow-card hover:bg-violet-50"
            />
            <button className="btn-primary" onClick={startNew} disabled={!app.workspace}>
              <MessageSquarePlus size={16} /> New chat
            </button>
          </div>
        }
      />
      {err && <div role="alert" className="mb-4 rounded-lg bg-contradicts-bg px-4 py-2 text-sm text-red-800">{err}</div>}
      {ex.message && <ExportStatus message={ex.message} className="mb-3 text-sm" />}
      <div className="card !p-2">
        {app.chats.length === 0 && (
          <p className="p-4 text-sm text-muted">No saved chats yet. Every question you ask is saved here, with its answer, as you go.</p>
        )}
        <ul className="divide-y divide-line" aria-label="Saved chats">
          {app.chats.map((c) => {
            const current = c.id === app.chatId;
            return (
              <li key={c.id} className="flex items-center gap-3 p-2">
                <button
                  type="button"
                  onClick={() => void app.openChat(c.id)}
                  disabled={!!app.busy}
                  title={app.busy ? "A request is already running" : "Open this chat"}
                  className="flex min-w-0 flex-1 items-center gap-4 rounded-xl p-2 text-left hover:bg-canvas disabled:opacity-60"
                >
                  <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-xl bg-violet-100 text-primary">
                    <MessageSquare size={18} />
                  </span>
                  <span className="min-w-0 flex-1">
                    <span className="block truncate font-semibold">{c.title}</span>
                    <span className="block truncate text-xs text-muted">
                      {c.n_turns} {c.n_turns === 1 ? "question" : "questions"} · {chatTime(c.updated_at)}
                    </span>
                  </span>
                  {current && <span className="shrink-0 rounded-full bg-violet-100 px-2.5 py-0.5 text-xs font-medium text-primary-dark">Open now</span>}
                </button>
                <button
                  type="button"
                  aria-label={`Export chat ${c.title}`}
                  title="Save this chat as Markdown, with its quotes and a reference list"
                  disabled={ex.busy}
                  className="rounded-lg p-2 text-muted hover:bg-canvas hover:text-primary disabled:opacity-50"
                  onClick={() => exportChat(c.id, c.title)}
                >
                  <Download size={18} />
                </button>
                <button
                  type="button"
                  aria-label={`Delete chat ${c.title}`}
                  className="rounded-lg p-2 text-muted hover:bg-canvas hover:text-contradicts"
                  onClick={() => void remove(c.id, c.title)}
                >
                  <Trash2 size={18} />
                </button>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}

export function EvidencePage() {
  const app = useApp();
  const { evidence, mapFilter, busy } = app;
  const [filter, setFilter] = useState<"all" | "contradicting">("all");
  useEffect(() => setFilter(mapFilter ?? "all"), [mapFilter, evidence]);
  const rows = (evidence?.papers ?? []).map((p, i) => ({ p, i })).filter(({ p }) => filter === "all" || p.stance === filter);
  const q = app.question.trim();
  return (
    <div>
      <PageTitle title="Evidence Map" sub="How each paper in the workspace stands on a question." />
      <form
        className="card mb-5 flex flex-wrap items-center gap-3"
        onSubmit={(e) => {
          e.preventDefault();
          void app.runMap(app.question);
        }}
      >
        <input
          aria-label="Question for the evidence map"
          value={app.question}
          onChange={(e) => app.setQuestion(e.target.value)}
          placeholder="Write a yes/no question or a claim, e.g. Is attention enough for translation?"
          className="min-w-[240px] flex-1 rounded-xl border border-line px-4 py-3 text-sm"
        />
        <button type="submit" className="btn-primary" disabled={!!busy || !q || !app.workspace}>
          Build evidence map
        </button>
      </form>
      <Progress />
      {app.error && <div role="alert" className="mb-4 rounded-lg bg-contradicts-bg px-4 py-2 text-sm text-red-800">{app.error}</div>}
      {!evidence ? (
        <p className="text-sm text-muted">No map yet. Enter a question above.</p>
      ) : (
        <div className="grid gap-5 min-[1100px]:grid-cols-[320px_1fr]">
          <div className="card flex flex-col items-center gap-4">
            <Donut map={evidence} size={180} />
            <ul className="w-full space-y-2 text-sm">
              {(["supporting", "contradicting", "not_addressing"] as const).map((k) => (
                <li key={k} className="flex items-center gap-3">
                  <span className={`h-2.5 w-2.5 rounded-full ${STANCE_STYLE[k].dot}`} />
                  <span className="flex-1">{STANCE_STYLE[k].label}</span>
                  <span className="font-semibold">{evidence.counts[k]}</span>
                </li>
              ))}
            </ul>
            <p className="text-xs text-muted">Computed in {Math.round(evidence.latency_ms / 1000)} s.</p>
          </div>
          <div className="card">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm">
                <span className="text-muted">{evidence.asClaim ? "Claim: " : "Question: "}</span>
                {evidence.question}
              </p>
              <div className="flex gap-2" role="group" aria-label="Filter papers">
                {(["all", "contradicting"] as const).map((f) => (
                  <button
                    key={f}
                    aria-pressed={filter === f}
                    onClick={() => setFilter(f)}
                    className={`rounded-lg px-3 py-1.5 text-xs font-medium ${filter === f ? "bg-primary text-white" : "bg-violet-50 text-primary-dark"}`}
                  >
                    {f === "all" ? "All papers" : "Contradicting only"}
                  </button>
                ))}
              </div>
            </div>
            {nothingMatched(evidence) && <NothingMatchedHint />}
            <div className="space-y-3">
              {rows.length === 0 && <p className="text-sm text-muted">No paper contradicts this.</p>}
              {rows.map(({ p, i }) => (
                <EvidenceRow key={p.document_id} paper={p} index={i} expandable onOpenInPaper={() => app.openStance(evidence, evidence.papers.indexOf(p))} />
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

const pct = (r: EvalRate) => (r.rate === null || r.of === 0 ? "—" : `${Math.round(r.rate * 100)}%`);
const isRate = (v: unknown): v is EvalRate => !!v && typeof v === "object" && "n" in v && "of" in v && "rate" in v;
const humanize = (k: string) => k.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

function MetricGroup({ title, data }: { title: string; data: Record<string, unknown> }) {
  const rates = Object.entries(data).filter(([, v]) => isRate(v)) as [string, EvalRate][];
  if (rates.length === 0) return null;
  return (
    <section className="card">
      <h3 className="mb-3 text-base font-bold">{title}</h3>
      <dl className="space-y-2 text-sm">
        {rates.map(([k, v]) => (
          <div key={k} className="flex items-baseline justify-between gap-4">
            <dt className="text-muted">{humanize(k)}</dt>
            <dd className="whitespace-nowrap font-semibold">
              {pct(v)} <span className="font-normal text-muted">({v.n}/{v.of})</span>
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export function EvaluationPage() {
  const [data, setData] = useState<EvaluationLatest | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  useEffect(() => {
    api.evaluation().then(setData).catch((e: Error) => setErr(e.message));
  }, []);
  const m = data?.metrics;
  return (
    <div>
      <PageTitle title="Evaluation" sub="Official results from the frozen question set, made with the app’s current settings." />
      {err && <div role="alert" className="rounded-lg bg-canvas p-4 text-sm text-muted">No official evaluation run is available. ({err})</div>}
      {!data && !err && <Spinner />}
      {data && m && (
        <>
          {data.matches_app === false && (
            <div role="note" className="mb-4 rounded-lg bg-unaddressed-bg px-4 py-2 text-sm text-ink">
              No official run used the app's current settings, so these results describe an earlier configuration.
            </div>
          )}
          <p className="mb-4 text-sm text-muted">
            Run <code className="rounded bg-white px-1.5 py-0.5 text-ink">{data.run}</code> · model {data.model ?? "unknown"} · {m.questions_scored} questions scored
          </p>
          <div className="grid gap-5 min-[1100px]:grid-cols-2">
            <MetricGroup title="Refusals" data={m.refusal} />
            <MetricGroup title="Retrieval" data={m.retrieval} />
            <MetricGroup title="Citations (proxy)" data={m.citations} />
            <MetricGroup title="Verifier (its own labels, not correctness)" data={m.verifier} />
            <MetricGroup title="Evidence-map stances" data={m.stances} />
          </div>
          <p className="mt-3 text-xs text-muted">
            Citation numbers are a proxy; the verifier's labels describe its own output and are not a measure of correctness.
          </p>
          <h2 className="mb-3 mt-8 text-lg font-bold">Known limitations</h2>
          <ul className="space-y-2">
            {data.failures.map((f) => (
              <li key={f.id} className="card !p-4">
                <button className="flex w-full items-center justify-between text-left text-sm font-semibold" aria-expanded={open === f.id} onClick={() => setOpen(open === f.id ? null : f.id)}>
                  <span>{f.id} — {f.title}</span>
                  <span aria-hidden>{open === f.id ? "−" : "+"}</span>
                </button>
                {open === f.id && <div className="mt-3 whitespace-pre-line text-sm leading-relaxed text-ink/85">{f.body}</div>}
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}

export function SettingsPage() {
  const app = useApp();
  const [name, setName] = useState(app.displayName);
  return (
    <div>
      <PageTitle title="Settings" />
      <div className="card max-w-lg space-y-4">
        <label className="block text-sm font-medium">
          Display name
          <input
            value={name}
            onChange={(e) => setName(e.target.value)}
            className="mt-1 block w-full rounded-xl border border-line px-4 py-2.5 text-sm"
          />
        </label>
        <button className="btn-primary" onClick={() => app.setDisplayName(name)}>Save</button>
        <p className="text-xs text-muted">Stored only in this browser. There are no accounts.</p>
        <dl className="space-y-1 border-t border-line pt-4 text-sm">
          <div className="flex justify-between"><dt className="text-muted">Language model</dt><dd>{app.health?.llm_model ?? "unknown"}</dd></div>
          <div className="flex justify-between"><dt className="text-muted">Embedding model</dt><dd>{app.health?.embedding_model ?? "unknown"}</dd></div>
        </dl>
      </div>
    </div>
  );
}
