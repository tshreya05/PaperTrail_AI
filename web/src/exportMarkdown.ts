/** Export an answer and its citations as Markdown. Pure functions: built from the /ask response the UI already has. */
import { parseAnswer } from "./lib";
import type { AskResponse, Citation } from "./types";

const FLAG_TEXT = {
  unsupported: "unverified: the cited passage does not support this",
  contradicted: "unverified: the cited passage contradicts this",
} as const;

/** Escape text so Markdown shows it literally. Line breaks become spaces, so each value stays on its line. */
export function escapeMarkdown(text: string): string {
  return text
    .replace(/\s+/g, " ")
    .trim()
    // Brackets are escaped, so "(...)" can never complete a link and stays readable unescaped.
    .replace(/[\\`*_[\]<>#|~!]/g, "\\$&")
    .replace(/^([-+])(?=\s|$)/, "\\$1") // a leading "-" or "+" would start a list
    .replace(/^(\d+)([.)])(?=\s|$)/, "$1\\$2"); // so would "1." or "1)"
}

/** "papertrail-answer-<slug>.md": up to six words / 50 characters of the question, ASCII letters and digits only. */
export function exportFileName(question: string): string {
  const words = question
    .normalize("NFKD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLowerCase()
    .match(/[a-z0-9]+/g);
  const slug = (words ?? []).slice(0, 6).join("-").slice(0, 50).replace(/-+$/, "");
  return `papertrail-answer-${slug || "question"}.md`;
}

function citationRef(c: Citation | undefined, n: number): string {
  return c ? `[${escapeMarkdown(c.document_title)}, p. ${c.page}]` : `[source ${n}]`;
}

interface ExportSentence {
  text: string;
  cites: number[];
  flag?: keyof typeof FLAG_TEXT;
}

/** Split the displayed answer into sentences. Each sentence is text followed by its [n] markers and, when
 *  claim verification flagged it, an [unsupported] / [contradicted] tag (the format of final_answer). */
function sentences(finalAnswer: string): ExportSentence[] {
  const out: ExportSentence[] = [];
  let cur: ExportSentence | null = null;
  for (const seg of parseAnswer(finalAnswer)) {
    if (seg.kind === "text") {
      let text = seg.text;
      if (cur && (cur.cites.length > 0 || cur.flag)) {
        // "regions [1]. However": punctuation right after a marker ends the previous sentence.
        const punct = text.match(/^[.,;:!?]+/)?.[0];
        if (punct) {
          cur.text = cur.text.trimEnd() + punct;
          text = text.slice(punct.length);
        }
      }
      if (!text.trim()) continue;
      if (!cur || cur.cites.length > 0 || cur.flag) {
        cur = { text: "", cites: [] };
        out.push(cur);
      }
      cur.text += text;
    } else if (cur) {
      if (seg.kind === "cite") cur.cites.push(seg.n);
      else cur.flag = seg.label;
    }
  }
  return out;
}

export function answerToMarkdown(a: AskResponse): string {
  const lines = [`# ${escapeMarkdown(a.question)}`, ""];

  if (a.refused) {
    lines.push("## Answer", "", "The papers in this workspace do not answer this question.");
    if (a.refusal_reason) lines.push("", `> ${escapeMarkdown(a.refusal_reason)}`);
    lines.push("", "*Exported from PaperTrail AI.*");
    return lines.join("\n") + "\n";
  }

  const byN = new Map(a.citations.map((c) => [c.n, c]));
  lines.push("## Answer", "");
  for (const s of sentences(a.final_answer)) {
    const refs = s.cites.map((n) => citationRef(byN.get(n), n)).join(" ");
    const flag = s.flag ? ` **⚠ ${FLAG_TEXT[s.flag]}**` : "";
    lines.push(`- ${escapeMarkdown(s.text)}${refs ? ` ${refs}` : ""}${flag}`);
  }

  const v = a.verification;
  if (v && v.total > 0) {
    const flagged = v.unsupported + v.contradicted;
    lines.push(
      "",
      flagged > 0
        ? `*Claim check: ${flagged} of ${v.total} claims could not be verified against the cited passages (marked ⚠ above).*`
        : `*Claim check: all ${v.total} claims were supported by the cited passages.*`,
    );
  }

  lines.push("", "## Sources", "");
  if (a.citations.length === 0) lines.push("No sources were cited.");
  for (const c of [...a.citations].sort((x, y) => x.n - y.n)) {
    const section = c.section ? ` (${escapeMarkdown(c.section.split(" > ").slice(-1)[0])})` : "";
    lines.push(`${c.n}. **${escapeMarkdown(c.document_title)}**, p. ${c.page}${section}`, "", `   > ${escapeMarkdown(c.text)}`, "");
  }
  return lines.join("\n").replace(/\n+$/, "") + "\n";
}
