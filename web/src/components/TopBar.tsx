import { Search } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useApp } from "../state";
import type { SearchHit } from "../types";
import { Modal } from "../ui";
import { Avatar } from "./Sidebar";
import { PassageView } from "./PassageView";

function StatusIndicator() {
  const { health, healthDown, busy } = useApp();
  let dot = "bg-supports";
  let text = "Model ready";
  if (healthDown) {
    dot = "bg-contradicts";
    text = "API offline";
  } else if (health?.index?.state === "reindexing") {
    dot = "bg-unaddressed";
    text = health.index.total ? `Re-indexing papers ${health.index.done}/${health.index.total}` : "Re-indexing papers";
  } else if (busy) {
    dot = "bg-unaddressed";
    text = "Busy";
  } else if (!health) {
    dot = "bg-slate-300";
    text = "Connecting";
  }
  return (
    <div
      role="status"
      title={health ? `Model: ${health.llm_model}` : undefined}
      className="flex items-center gap-2 rounded-full border border-line bg-white px-3 py-2 text-xs font-medium text-ink shadow-card"
    >
      <span className={`h-2.5 w-2.5 rounded-full ${dot}`} />
      {text}
    </div>
  );
}

export function TopBar() {
  const { displayName, workspace, reading, page } = useApp();
  const compact = reading && page === "workspace"; // reading view: give the space to the paper and the conversation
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
    <header className={`flex flex-wrap justify-between gap-4 ${compact ? "items-center" : "items-start"}`}>
      <div>
        <h1 className={`font-bold leading-tight transition-all duration-300 ${compact ? "text-lg" : "text-[28px]"}`}>
          Welcome back, {displayName}! 👋
        </h1>
        {!compact && <p className="text-sm text-ink/80">Turn your research papers into verified insights.</p>}
      </div>
      <div className="flex items-center gap-3">
        <div className="relative" ref={box}>
          <div className="flex w-[360px] max-w-full items-center gap-2 rounded-full border border-line bg-white px-4 py-2.5 shadow-card">
            <Search size={18} className="text-ink" />
            <input
              ref={input}
              value={q}
              onChange={(e) => setQ(e.target.value)}
              aria-label="Search passages"
              placeholder='Search anything... (e.g. "climate change trends")'
              className="min-w-0 flex-1 bg-transparent text-sm placeholder:text-muted"
            />
            <kbd className="rounded-md bg-canvas px-2 py-0.5 text-xs font-medium text-muted">⌘ K</kbd>
          </div>
          {hits && (
            <div className="absolute right-0 z-30 mt-2 w-[440px] max-w-[90vw] rounded-2xl border border-line bg-white p-2 shadow-xl" role="listbox" aria-label="Search results">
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
        </div>
        <StatusIndicator />
        <Avatar name={displayName} size={44} />
      </div>
      {open && (
        <Modal title="Passage" onClose={() => setOpen(null)}>
          <PassageView documentId={open.document_id} title={open.document_title} page={open.page} text={open.text} />
        </Modal>
      )}
    </header>
  );
}
