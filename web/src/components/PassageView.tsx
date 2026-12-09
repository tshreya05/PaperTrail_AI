import { useState } from "react";
import { pageImageUrl } from "../api";
import { Spinner } from "../ui";

/** A cited passage: the rendered PDF page next to the passage text. */
export function PassageView({
  documentId,
  title,
  page,
  section,
  text,
  paperLabel,
}: {
  documentId: string;
  title: string;
  page: number;
  section?: string | null;
  text: string;
  paperLabel?: string;
}) {
  const [state, setState] = useState<"loading" | "ok" | "error">("loading");
  return (
    <div className="grid gap-4 sm:grid-cols-[180px_1fr]">
      <div className="relative flex h-[220px] w-[180px] items-center justify-center overflow-hidden rounded-xl border border-line bg-canvas">
        {state === "loading" && (
          <span className="absolute">
            <Spinner />
          </span>
        )}
        {state === "error" ? (
          <span className="px-3 text-center text-xs text-muted">Page image unavailable</span>
        ) : (
          <img
            src={pageImageUrl(documentId, page, 1.2)}
            alt={`${title}, page ${page}`}
            className="h-full w-full object-cover object-top"
            onLoad={() => setState("ok")}
            onError={() => setState("error")}
          />
        )}
      </div>
      <div className="min-w-0">
        <div className="text-sm font-semibold text-ink">
          {paperLabel ? `${paperLabel} · ` : ""}
          {title}
        </div>
        <div className="mb-2 text-xs text-muted">
          Page {page}
          {section ? ` · ${section.split(" > ").slice(-1)[0]}` : ""}
        </div>
        <p className="max-h-[170px] overflow-auto whitespace-pre-line text-sm leading-relaxed text-ink/90">{text}</p>
      </div>
    </div>
  );
}
