import { Download } from "lucide-react";
import { answerToMarkdown, exportFileName } from "../exportMarkdown";
import { download } from "../lib";
import type { AskResponse } from "../types";

export function exportAnswer(answer: AskResponse) {
  download(exportFileName(answer.question), answerToMarkdown(answer));
}

/** Downloads the answer, its citations and claim flags as a Markdown file. */
export function ExportButton({ answer }: { answer: AskResponse }) {
  return (
    <button
      type="button"
      onClick={() => exportAnswer(answer)}
      title="Download this answer with its citations as Markdown"
      aria-label="Export answer as Markdown"
      className="inline-flex items-center gap-1 rounded-lg border border-line bg-white px-2.5 py-1 text-xs font-medium text-ink hover:bg-canvas"
    >
      <Download size={13} /> Export
    </button>
  );
}
