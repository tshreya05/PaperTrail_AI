import { CheckCircle2, UploadCloud, XCircle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { api } from "../api";
import { useApp } from "../state";
import type { EvaluationLatest } from "../types";
import { Modal, Spinner } from "../ui";

interface UploadItem {
  id: number;
  name: string;
  state: "uploading" | "done" | "duplicate" | "error";
  message?: string;
}

/** The API's 422 for a PDF without a text layer (papertrail/ingest/service.py, SCANNED_PDF_MESSAGE). */
const isScannedRejection = (message?: string) => !!message && message.includes("has no text layer");

function UploadDialog() {
  const app = useApp();
  const [items, setItems] = useState<UploadItem[]>([]);
  const [over, setOver] = useState(false);
  const picker = useRef<HTMLInputElement>(null);
  const counter = useRef(0);
  const ws = app.workspace;

  async function handle(files: File[]) {
    if (!ws) return;
    for (const file of files) {
      const id = ++counter.current;
      const set = (patch: Partial<UploadItem>) => setItems((l) => l.map((x) => (x.id === id ? { ...x, ...patch } : x)));
      setItems((l) => [...l, { id, name: file.name, state: "uploading" }]);
      if (!file.name.toLowerCase().endsWith(".pdf") && file.type !== "application/pdf") {
        set({ state: "error", message: "Only PDF files are supported." }); // same wording as the API's 415
        continue;
      }
      try {
        const doc = await api.uploadDocument(ws.id, file);
        set(doc.duplicate ? { state: "duplicate", message: "Already in this workspace." } : { state: "done" });
        await app.refreshDocs();
      } catch (e) {
        set({ state: "error", message: (e as Error).message });
      }
    }
  }

  return (
    <Modal title="Upload papers" onClose={() => app.setUploadOpen(false)}>
      {!ws && <p className="mb-3 text-sm text-contradicts">Create or select a workspace first.</p>}
      <div
        onDragOver={(e) => {
          e.preventDefault();
          setOver(true);
        }}
        onDragLeave={() => setOver(false)}
        onDrop={(e) => {
          e.preventDefault();
          setOver(false);
          void handle(Array.from(e.dataTransfer.files));
        }}
        className={`flex flex-col items-center gap-2 rounded-2xl border-2 border-dashed p-8 text-center ${
          over ? "border-primary bg-violet-50" : "border-line"
        }`}
      >
        <UploadCloud size={32} className="text-primary" />
        <p className="text-sm">Drag PDFs here, or</p>
        <button type="button" className="btn-primary !py-2" disabled={!ws} onClick={() => picker.current?.click()}>
          Choose files
        </button>
        <input
          ref={picker}
          type="file"
          accept="application/pdf,.pdf"
          multiple
          className="hidden"
          aria-label="Choose PDF files"
          onChange={(e) => {
            void handle(Array.from(e.target.files ?? []));
            e.target.value = "";
          }}
        />
        <p className="text-xs text-muted">PDF only, text-based (scanned PDFs are rejected), up to 50 MB.</p>
      </div>
      <ul className="mt-4 space-y-2" aria-live="polite">
        {items.map((it) => (
          <li key={it.id} className="flex items-start gap-3 rounded-xl bg-canvas p-3 text-sm">
            {it.state === "uploading" && <Spinner />}
            {(it.state === "done" || it.state === "duplicate") && <CheckCircle2 size={18} className="text-supports" />}
            {it.state === "error" && <XCircle size={18} className="text-contradicts" />}
            <div className="min-w-0">
              <div className="truncate font-medium">{it.name}</div>
              {it.state === "error" && isScannedRejection(it.message) ? (
                <div role="alert" className="mt-1 rounded-lg bg-unaddressed-bg px-3 py-2 text-xs text-amber-900">
                  <div className="font-semibold">Scanned PDF, not uploaded</div>
                  {it.message}
                </div>
              ) : (
                <div role={it.state === "error" ? "alert" : undefined} className={`text-xs ${it.state === "error" ? "text-red-700" : "text-muted"}`}>
                  {it.state === "uploading" && "Reading and indexing… this can take a minute"}
                  {it.state === "done" && "Added"}
                  {(it.state === "error" || it.state === "duplicate") && it.message}
                </div>
              )}
            </div>
          </li>
        ))}
      </ul>
    </Modal>
  );
}

function NewWorkspaceDialog() {
  const app = useApp();
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  async function submit() {
    const n = name.trim();
    if (!n || busy) return;
    setBusy(true);
    setErr(null);
    try {
      await app.createWorkspace(n);
      app.setNewWorkspaceOpen(false);
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <Modal title="New workspace" onClose={() => app.setNewWorkspaceOpen(false)}>
      <form
        onSubmit={(e) => {
          e.preventDefault();
          void submit();
        }}
        className="space-y-4"
      >
        <label className="block text-sm font-medium">
          Workspace name
          <input
            autoFocus
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="e.g. Climate Research Library"
            className="mt-1 block w-full rounded-xl border border-line px-4 py-2.5 text-sm"
          />
        </label>
        {err && <p role="alert" className="text-sm text-red-700">{err}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" onClick={() => app.setNewWorkspaceOpen(false)} className="rounded-xl px-4 py-2 text-sm text-muted hover:bg-canvas">
            Cancel
          </button>
          <button type="submit" className="btn-primary !py-2" disabled={!name.trim() || busy}>
            {busy ? "Creating…" : "Create workspace"}
          </button>
        </div>
      </form>
    </Modal>
  );
}

/** Confirm deleting the current workspace, naming it and how many papers it holds. */
function DeleteWorkspaceDialog() {
  const app = useApp();
  const ws = app.workspace;
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const close = () => app.setDeleteWorkspaceOpen(false);
  if (!ws) return null;
  const n = app.docs.length;
  const papers = `${n} ${n === 1 ? "paper" : "papers"}`;
  async function confirm() {
    if (!ws || busy) return;
    setBusy(true);
    setErr(null);
    try {
      await app.deleteWorkspace(ws.id);
      close();
    } catch (e) {
      setErr((e as Error).message);
      setBusy(false);
    }
  }
  return (
    <Modal title="Delete workspace" onClose={close}>
      <div className="space-y-4 text-sm">
        <p>
          Delete <span className="font-semibold">“{ws.name}”</span>? It holds <span className="font-semibold">{papers}</span>.
        </p>
        <p className="text-muted">
          This removes its papers, their passages and stored PDFs, and its saved questions. It cannot be undone.
        </p>
        {app.busy && <p className="text-amber-800">Wait for the running request to finish before deleting.</p>}
        {err && <p role="alert" className="text-red-700">{err}</p>}
        <div className="flex justify-end gap-2">
          <button type="button" onClick={close} className="rounded-xl px-4 py-2 text-sm text-muted hover:bg-canvas">
            Cancel
          </button>
          <button
            type="button"
            onClick={() => void confirm()}
            disabled={busy || !!app.busy}
            className="rounded-xl bg-red-600 px-4 py-2 text-sm font-semibold text-white hover:bg-red-700 disabled:opacity-50"
          >
            {busy ? "Deleting…" : "Delete workspace"}
          </button>
        </div>
      </div>
    </Modal>
  );
}

function AboutPanel() {
  const app = useApp();
  return (
    <Modal title="How PaperTrail works" onClose={() => app.setAboutOpen(false)}>
      <ul className="list-disc space-y-2 pl-5 text-sm leading-relaxed">
        <li>Everything runs on your computer. Papers, questions and the language model stay local.</li>
        <li>Answers cite the page they came from. A second pass checks each claim against the passage it cites and tags the ones it cannot confirm.</li>
        <li>A verified answer takes about 2–5 minutes. An evidence map takes about 2 minutes per paper.</li>
        <li>Only text PDFs work. Scanned or image-only PDFs are rejected.</li>
        <li>The checker is a small local model and can be wrong. Treat tags as a prompt to look, not a verdict.</li>
      </ul>
    </Modal>
  );
}

function LimitationsPanel() {
  const app = useApp();
  const [data, setData] = useState<EvaluationLatest | null>(null);
  const [err, setErr] = useState<string | null>(null);
  useEffect(() => {
    api.evaluation().then(setData).catch((e: Error) => setErr(e.message));
  }, []);
  return (
    <Modal title="Known limitations" onClose={() => app.setLimitationsOpen(false)}>
      <p className="mb-3 text-sm text-muted">Taken from the project's failure log (eval/FAILURES.md).</p>
      {err && <p className="text-sm text-muted">The failure log is not available: {err}</p>}
      {!data && !err && <Spinner />}
      <ul className="space-y-2">
        {data?.failures.map((f) => (
          <li key={f.id} className="rounded-xl bg-canvas p-3 text-sm">
            <span className="font-semibold">{f.id}</span> — {f.title}
          </li>
        ))}
      </ul>
      <button className="mt-4 text-sm font-semibold text-primary hover:underline" onClick={() => { app.setLimitationsOpen(false); app.setPage("eval"); }}>
        See details on the Evaluation page →
      </button>
    </Modal>
  );
}

export function Modals() {
  const app = useApp();
  return (
    <>
      {app.newWorkspaceOpen && <NewWorkspaceDialog />}
      {app.deleteWorkspaceOpen && <DeleteWorkspaceDialog />}
      {app.uploadOpen && <UploadDialog />}
      {app.aboutOpen && <AboutPanel />}
      {app.limitationsOpen && <LimitationsPanel />}
    </>
  );
}
