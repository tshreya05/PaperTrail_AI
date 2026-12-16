import { ChevronDown, Download } from "lucide-react";
import { useState } from "react";
import { api } from "../api";
import { answerToMarkdown, bibFileName, chatDocumentIds, chatFileName, chatToMarkdown, citedDocumentIds, exportFileName, type ChatItem } from "../exportMarkdown";
import { download } from "../lib";
import { useApp } from "../state";
import type { AskResponse, Reference } from "../types";
import { Dropdown } from "../ui";

const SLOW_NOTE = "Reading the papers' authors… the first time takes about 15 seconds a paper.";

/** What the saved references leave out, in one sentence; "" when every entry is complete. */
function gapsNote(entries: Reference[]): string {
  const outage = entries.filter((e) => e.authors_error).length;
  const gaps = entries.filter((e) => e.missing.some((m) => !(m === "authors" && e.authors_error))).length;
  const parts = [];
  if (gaps) parts.push(`${gaps} of ${entries.length} ${entries.length === 1 ? "paper doesn’t" : "papers don’t"} state everything on their first pages; the file marks what is missing`);
  if (outage) parts.push(`the authors of ${outage} could not be read just now (is the model running?); export again to retry`);
  return parts.length ? parts.join(", and ") + "." : "";
}

/** Exports with a progress / result message: Markdown answers and BibTeX reference files. */
export function useExport() {
  const { workspace } = useApp();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  async function run(work: () => Promise<string>) {
    setBusy(true);
    setMessage(SLOW_NOTE);
    try {
      setMessage(await work());
    } catch (e) {
      setMessage(`Export failed: ${(e as Error).message}`);
    } finally {
      setBusy(false);
    }
  }

  /** The answer, its quotes and, for the cited papers, a reference list. */
  const markdown = (answer: AskResponse) =>
    run(async () => {
      const ids = citedDocumentIds(answer);
      let refs: Reference[] | undefined;
      let note = "";
      if (workspace && !answer.refused && ids.length > 0) {
        try {
          refs = (await api.references(workspace.id, ids)).entries;
          note = gapsNote(refs);
        } catch (e) {
          note = `Saved without the reference list: ${(e as Error).message}`;
        }
      }
      const name = exportFileName(answer.question);
      download(name, answerToMarkdown(answer, refs));
      return [`Saved ${name}.`, note].filter(Boolean).join(" ");
    });

  /** BibTeX for the given papers (all of the workspace's when `ids` is undefined). */
  const bibtex = (ids: string[] | undefined, nameFrom: string) =>
    run(async () => {
      if (!workspace) throw new Error("No workspace is selected.");
      const r = await api.references(workspace.id, ids);
      if (r.entries.length === 0) return "There are no papers to export.";
      const name = bibFileName(nameFrom);
      download(name, r.bibtex, "application/x-bibtex");
      const n = r.entries.length;
      return [`Saved ${name} (${n} ${n === 1 ? "paper" : "papers"}).`, gapsNote(r.entries)].filter(Boolean).join(" ");
    });

  /** A whole chat: every question with its answer or evidence map, and one reference list. */
  const chat = (title: string, items: ChatItem[] | (() => Promise<ChatItem[]>)) =>
    run(async () => {
      const list = typeof items === "function" ? await items() : items;
      const ids = chatDocumentIds(list);
      let refs: Reference[] | undefined;
      let note = "";
      if (workspace && ids.length > 0) {
        try {
          refs = (await api.references(workspace.id, ids)).entries;
          note = gapsNote(refs);
        } catch (e) {
          note = `Saved without the reference list: ${(e as Error).message}`;
        }
      }
      const name = chatFileName(title);
      download(name, chatToMarkdown(title, list, refs));
      return [`Saved ${name}.`, note].filter(Boolean).join(" ");
    });

  return { busy, message, markdown, bibtex, chat };
}

export function ExportStatus({ message, className = "" }: { message: string | null; className?: string }) {
  return (
    <p role="status" className={`text-[11px] text-muted ${className}`}>
      {message}
    </p>
  );
}

/** "Export ▾": the answer as Markdown, or the cited papers as BibTeX. */
export function ExportMenu({
  answer,
  buttonClass = "inline-flex items-center gap-1 rounded-lg border border-line bg-white px-2.5 py-1 text-xs font-medium text-ink hover:bg-canvas",
}: {
  answer: AskResponse | null;
  buttonClass?: string;
}) {
  const ex = useExport();
  const cited = answer && !answer.refused ? citedDocumentIds(answer) : [];
  return (
    <div className="flex flex-col items-end gap-1">
      <Dropdown
        label="Export"
        align="right"
        buttonClass={`${buttonClass} ${ex.busy ? "opacity-60" : ""}`}
        button={
          <>
            <Download size={13} /> {ex.busy ? "Exporting…" : "Export"} <ChevronDown size={13} />
          </>
        }
        items={[
          {
            key: "md",
            label: "Answer with quotes and references (.md)",
            onSelect: () => {
              if (answer && !ex.busy) void ex.markdown(answer);
            },
          },
          {
            key: "bib",
            label: `BibTeX for the cited papers (.bib)${cited.length ? ` · ${cited.length}` : ""}`,
            onSelect: () => {
              if (answer && cited.length > 0 && !ex.busy) void ex.bibtex(cited, answer.question);
            },
          },
        ]}
      />
      {ex.message && <ExportStatus message={ex.message} className="max-w-[340px] text-right" />}
    </div>
  );
}
