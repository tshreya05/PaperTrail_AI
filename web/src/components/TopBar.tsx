import { BarChart3, BookOpen, ChevronDown, FileText, Home, Info, Network, Plus, Search, Settings, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useApp, type Page } from "../state";
import type { SearchHit } from "../types";
import { Dropdown, Modal } from "../ui";
import { PassageView } from "./PassageView";

const NAV: { page: Page; label: string; icon: typeof Home }[] = [
  { page: "workspace", label: "Workspace", icon: Home },
  { page: "papers", label: "My Papers", icon: FileText },
  { page: "map", label: "Evidence Map", icon: Network },
  { page: "settings", label: "Settings", icon: Settings },
];

export function Avatar({ name, size = 40 }: { name: string; size?: number }) {
  return (
    <span
      aria-hidden
      className="flex shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-primary to-primary-dark font-semibold text-white shadow-md"
      style={{ width: size, height: size, fontSize: size * 0.4 }}
    >
      {(name.trim()[0] ?? "R").toUpperCase()}
    </span>
  );
}

function useStatus() {
  const { health, healthDown, busy } = useApp();
  if (healthDown) return { dot: "bg-contradicts", text: "API offline" };
  if (health?.index?.state === "reindexing")
    return {
      dot: "bg-unaddressed",
      text: health.index.total ? `Re-indexing papers ${health.index.done}/${health.index.total}` : "Re-indexing papers",
    };
  if (busy) return { dot: "bg-unaddressed", text: "Busy" };
  if (!health) return { dot: "bg-slate-300", text: "Connecting" };
  return { dot: "bg-supports", text: "Model ready" };
}

/** Model status; its menu names the model and opens "How it works". */
function StatusMenu() {
  const app = useApp();
  const { dot, text } = useStatus();
  return (
    <Dropdown
      label="Model status"
      align="right"
      buttonClass="flex items-center gap-2 rounded-full border border-white/80 bg-white/80 px-3.5 py-2 text-sm font-medium text-ink shadow-card backdrop-blur hover:bg-white"
      button={
        <>
          <span className={`h-2.5 w-2.5 shrink-0 rounded-full ${dot}`} />
          <span role="status" className="whitespace-nowrap">{text}</span>
          <ChevronDown size={15} className="text-muted" />
        </>
      }
      items={[
        ...(app.health
          ? [{ key: "model", label: <span className="text-muted">Answers: {app.health.llm_model}</span>, onSelect: () => {} },
             { key: "embed", label: <span className="text-muted">Search: {app.health.embedding_model}</span>, onSelect: () => {} }]
          : []),
        { key: "about", label: <span className="flex items-center gap-2"><Info size={14} /> How it works</span>, onSelect: () => app.setAboutOpen(true) },
        // Measured results, for the presentation and reviewers rather than everyday use.
        { key: "eval", label: <span className="flex items-center gap-2"><BarChart3 size={14} /> Evaluation results</span>, onSelect: () => app.setPage("eval") },
      ]}
    />
  );
}

/** Top navigation: brand, pages, model status, user. Labels give way to icons when space is short. */
export function TopBar() {
  const app = useApp();
  return (
    <header className="topnav sticky top-3 z-20 flex items-center gap-2 rounded-[28px] border border-white/70 bg-white/60 px-3 py-2.5 shadow-card backdrop-blur-xl">
      <button type="button" onClick={() => app.setPage("workspace")} className="flex shrink-0 items-center gap-3 rounded-2xl px-1.5" aria-label="PaperTrail home">
        <span className="flex h-11 w-11 items-center justify-center rounded-2xl bg-gradient-to-br from-violet-400 to-primary text-white shadow-md">
          <BookOpen size={22} />
        </span>
        <span className="nav-brand text-left leading-tight">
          <span className="block text-[19px] font-bold">PaperTrail</span>
          <span className="block text-[12px] text-muted">Research Assistant</span>
        </span>
      </button>

      <nav aria-label="Main" className="mx-auto flex min-w-0 items-center gap-1">
        {NAV.map(({ page, label, icon: Icon }) => {
          const active = app.page === page;
          return (
            <button
              key={page}
              type="button"
              aria-current={active ? "page" : undefined}
              aria-label={label}
              title={label}
              onClick={() => app.setPage(page)}
              className={`flex items-center gap-2 rounded-2xl px-3.5 py-2.5 text-[15px] transition ${
                active ? "bg-white font-semibold text-primary-dark shadow-card" : "text-ink/80 hover:bg-white/60"
              }`}
            >
              <Icon size={19} className={active ? "text-primary" : ""} />
              <span className="nav-label whitespace-nowrap">{label}</span>
            </button>
          );
        })}
      </nav>

      <div className="flex shrink-0 items-center gap-3 border-l border-ink/10 pl-3">
        <StatusMenu />
        <span title={app.displayName}>
          <Avatar name={app.displayName} size={42} />
        </span>
      </div>
    </header>
  );
}

/** Workspace the search and questions use; also creates and deletes workspaces. */
export function WorkspacePill({ label = "Current workspace", className = "max-w-[190px] bg-violet-50 hover:bg-violet-100" }: { label?: string; className?: string }) {
  const app = useApp();
  return (
    <Dropdown
      label={label}
      align="right"
      buttonClass={`flex items-center gap-2 rounded-full px-3.5 py-2 text-sm font-medium text-ink ${className}`}
      button={
        <>
          <span className="h-2.5 w-2.5 shrink-0 rounded-full bg-supports" />
          <span className="truncate">{app.workspace?.name ?? "No workspace"}</span>
          <ChevronDown size={15} className="shrink-0 text-muted" />
        </>
      }
      items={[
        ...app.workspaces.map((w) => ({
          key: w.id,
          label: w.name,
          selected: w.id === app.workspace?.id,
          onSelect: () => app.selectWorkspace(w.id),
        })),
        { key: "__new", label: <span className="flex items-center gap-2 text-primary"><Plus size={14} /> New workspace</span>, onSelect: () => app.setNewWorkspaceOpen(true) },
        ...(app.workspace
          ? [{ key: "__delete", label: <span className="flex items-center gap-2 text-red-700"><Trash2 size={14} /> Delete this workspace…</span>, onSelect: () => app.setDeleteWorkspaceOpen(true) }]
          : []),
      ]}
    />
  );
}

/** Passage search over the current workspace (Ctrl/⌘ K focuses it). */
export function PassageSearch() {
  const { workspace } = useApp();
  const wsId = workspace?.id;
  const [q, setQ] = useState("");
  const [hits, setHits] = useState<SearchHit[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [open, setOpen] = useState<SearchHit | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const box = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === "k") {
        e.preventDefault();
        input.current?.focus();
      }
    };
    const onDoc = (e: MouseEvent) => !box.current?.contains(e.target as Node) && setHits(null);
    document.addEventListener("keydown", onKey);
    document.addEventListener("mousedown", onDoc);
    return () => {
      document.removeEventListener("keydown", onKey);
      document.removeEventListener("mousedown", onDoc);
    };
  }, []);

  const run = (text: string) => {
    if (!wsId || text.trim().length < 3) return setHits(null);
    api
      .search(wsId, text.trim())
      .then((h) => (setHits(h), setErr(null)))
      .catch((e: Error) => (setErr(e.message), setHits([])));
  };

  useEffect(() => {
    if (!wsId || q.trim().length < 3) return setHits(null);
    let live = true;
    const t = setTimeout(() => {
      api
        .search(wsId, q.trim())
        .then((h) => live && (setHits(h), setErr(null)))
        .catch((e: Error) => live && (setErr(e.message), setHits([])));
    }, 400);
    return () => {
      live = false;
      clearTimeout(t);
    };
  }, [q, wsId]);

  return (
    <div className="relative" ref={box}>
      <form
        role="search"
        onSubmit={(e) => {
          e.preventDefault();
          run(q);
        }}
        className="flex items-center gap-2 rounded-full border border-white/80 bg-white/85 py-1.5 pl-5 pr-1.5 shadow-card backdrop-blur"
      >
        <Search size={20} className="shrink-0 text-ink" />
        <input
          ref={input}
          value={q}
          onChange={(e) => setQ(e.target.value)}
          aria-label="Search passages"
          placeholder='Search anything... (e.g. "attention", "position encoding")'
          className="min-w-0 flex-1 bg-transparent py-2 text-[15px] placeholder:text-muted"
        />
        <span className="search-scope">
          <WorkspacePill />
        </span>
        <button
          type="submit"
          aria-label="Search"
          className="flex h-11 w-11 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-primary to-primary-dark text-white shadow-lg hover:opacity-95"
        >
          <Search size={19} />
        </button>
      </form>
      {hits && (
        <div className="absolute left-0 right-0 z-30 mt-2 max-h-[60vh] overflow-y-auto rounded-2xl border border-line bg-white p-2 shadow-xl" role="listbox" aria-label="Search results">
          {err && <div className="px-3 py-2 text-sm text-contradicts">{err}</div>}
          {!err && hits.length === 0 && <div className="px-3 py-2 text-sm text-muted">No passages found.</div>}
          {hits.map((h) => (
            <button
              key={h.id}
              role="option"
              aria-selected={false}
              onClick={() => {
                setOpen(h);
                setHits(null);
              }}
              className="block w-full rounded-xl px-3 py-2 text-left hover:bg-canvas"
            >
              <div className="truncate text-sm font-semibold">
                {h.document_title} <span className="font-normal text-muted">· p. {h.page}</span>
              </div>
              <div className="line-clamp-2 text-xs text-muted">{h.text}</div>
            </button>
          ))}
        </div>
      )}
      {open && (
        <Modal title="Passage" onClose={() => setOpen(null)}>
          <PassageView documentId={open.document_id} title={open.document_title} page={open.page} text={open.text} />
        </Modal>
      )}
    </div>
  );
}
