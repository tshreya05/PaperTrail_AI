import type { AskResponse, Citation, EvidenceMap, RunSummary } from "./types";

/** Paper numbers follow the order in which papers are first cited. */
export function paperNumbers(citations: Citation[]): Map<string, number> {
  const map = new Map<string, number>();
  [...citations]
    .sort((a, b) => a.n - b.n)
    .forEach((c) => {
      if (!map.has(c.document_id)) map.set(c.document_id, map.size + 1);
    });
  return map;
}

export type Segment =
  | { kind: "text"; text: string }
  | { kind: "cite"; n: number }
  | { kind: "tag"; label: "unsupported" | "contradicted" };

/** Split the answer into text, [n] citation markers and the [unsupported]/[contradicted] tags the API adds. */
export function parseAnswer(text: string): Segment[] {
  const out: Segment[] = [];
  const re = /\[(\d+)\]|\[(unsupported|contradicted)\]/g;
  let last = 0;
  for (const m of text.matchAll(re)) {
    const idx = m.index ?? 0;
    if (idx > last) out.push({ kind: "text", text: text.slice(last, idx) });
    if (m[1]) out.push({ kind: "cite", n: Number(m[1]) });
    else out.push({ kind: "tag", label: m[2] as "unsupported" | "contradicted" });
    last = idx + m[0].length;
  }
  if (last < text.length) out.push({ kind: "text", text: text.slice(last) });
  return out;
}

export function citationLabel(c: Citation, papers: Map<string, number>): string {
  return `Paper ${papers.get(c.document_id) ?? "?"}, p. ${c.page}`;
}

export interface Unverified {
  count: number;
  total: number;
}

export function unverified(a: AskResponse): Unverified | null {
  const v = a.verification;
  if (!v) return null;
  const count = v.unsupported + v.contradicted;
  return count > 0 ? { count, total: v.total } : null;
}

/** Share of papers that answer the question and support it. Null when no paper addresses it. */
export function supportShare(m: EvidenceMap): number | null {
  const s = m.counts.supporting;
  const c = m.counts.contradicting;
  return s + c === 0 ? null : Math.round((100 * s) / (s + c));
}

export function questionsPerDay(runs: RunSummary[], days = 14, today = new Date()): { day: string; n: number }[] {
  const out: { day: string; n: number }[] = [];
  for (let i = days - 1; i >= 0; i--) {
    const d = new Date(today);
    d.setDate(d.getDate() - i);
    const key = d.toISOString().slice(0, 10);
    out.push({
      day: key,
      n: runs.filter((r) => r.mode.startsWith("answer") && r.created_at.slice(0, 10) === key).length,
    });
  }
  return out;
}

export function formatElapsed(s: number): string {
  const m = Math.floor(s / 60);
  return m > 0 ? `${m}m ${String(s % 60).padStart(2, "0")}s` : `${s}s`;
}

export function exportMarkdown(a: AskResponse, papers: Map<string, number>): string {
  const lines = [`# ${a.question}`, "", "## Answer", ""];
  const body = parseAnswer(a.final_answer)
    .map((s) => {
      if (s.kind === "text") return s.text;
      if (s.kind === "tag") return `[${s.label}]`;
      const c = a.citations.find((x) => x.n === s.n);
      return c ? `[${citationLabel(c, papers)}]` : `[${s.n}]`;
    })
    .join("");
  lines.push(body, "", "## Sources", "");
  for (const c of a.citations) {
    lines.push(`- **${citationLabel(c, papers)}** — ${c.document_title}${c.section ? ` (${c.section})` : ""}`);
    lines.push(`  > ${c.text.replace(/\s+/g, " ").trim()}`);
  }
  return lines.join("\n") + "\n";
}

export function download(filename: string, text: string, type = "text/markdown") {
  const url = URL.createObjectURL(new Blob([text], { type }));
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  a.click();
  URL.revokeObjectURL(url);
}
