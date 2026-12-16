/** Export an answer and its citations as Markdown. Pure functions: built from the /ask response the UI already has. */
import { parseAnswer } from "./lib";
import type { AskResponse, Citation, EvidenceMap, Reference, Stance } from "./types";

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

/** "<slug>-references.bib" from a workspace name or question. */
export function bibFileName(name: string): string {
  const slug = exportFileName(name).replace(/^papertrail-answer-/, "").replace(/\.md$/, "");
  return `${slug}-references.bib`;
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

/** Papers cited by an answer, in the order they are first cited. */
export function citedDocumentIds(a: AskResponse): string[] {
  return [...new Set([...a.citations].sort((x, y) => x.n - y.n).map((c) => c.document_id))];
}

function referenceLine(r: Reference): string {
  const gaps = r.missing.filter((m) => !(m === "authors" && r.authors_error));
  const notes = [
    gaps.length ? `its first pages do not state its ${gaps.join(", ").replace(/, (?=[^,]*$)/, " or ")}` : "",
    r.authors_error ? "its authors could not be read just now" : "",
  ].filter(Boolean);
  return `- ${escapeMarkdown(r.text)}${notes.length ? ` *(${notes.join("; ")})*` : ""}`;
}

/** The answer's sections under headings of level `h` (2 for a single answer, 3 inside a chat). */
function answerSections(a: AskResponse, h: number): string[] {
  const head = (t: string) => `${"#".repeat(h)} ${t}`;
  const lines: string[] = [];
  if (a.refused) {
    lines.push(head("Answer"), "", "The papers in this workspace do not answer this question.");
    if (a.refusal_reason) lines.push("", `> ${escapeMarkdown(a.refusal_reason)}`);
    return lines;
  }

  const byN = new Map(a.citations.map((c) => [c.n, c]));
  if (a.typed_question && a.typed_question !== a.question) {
    lines.push(`*Asked as: ${escapeMarkdown(a.typed_question)}*`, "");
  }
  lines.push(head("Answer"), "");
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
        : v.total === 1
          ? "*Claim check: the claim was supported by its cited passage.*"
          : `*Claim check: all ${v.total} claims were supported by the cited passages.*`,
    );
  }

  lines.push("", head("Sources"), "");
  if (a.citations.length === 0) lines.push("No sources were cited.");
  for (const c of [...a.citations].sort((x, y) => x.n - y.n)) {
    const section = c.section ? ` (${escapeMarkdown(c.section.split(" > ").slice(-1)[0])})` : "";
    lines.push(`${c.n}. **${escapeMarkdown(c.document_title)}**, p. ${c.page}${section}`, "", `   > ${escapeMarkdown(c.text)}`, "");
  }
  return trimEnd(lines);
}

function trimEnd(lines: string[]): string[] {
  while (lines.length && lines[lines.length - 1] === "") lines.pop();
  return lines;
}

function referenceSection(references?: Reference[]): string[] {
  return references && references.length > 0 ? ["", "## References", "", ...references.map(referenceLine)] : [];
}

const FOOTER = "*Exported from PaperTrail AI.*";

/** The answer as Markdown. `references`, when given, adds a reference list for the cited papers. */
export function answerToMarkdown(a: AskResponse, references?: Reference[]): string {
  const lines = [`# ${escapeMarkdown(a.question)}`, "", ...answerSections(a, 2)];
  if (a.refused) lines.push("", FOOTER);
  else lines.push(...referenceSection(references));
  return lines.join("\n") + "\n";
}

// --- Whole chats -------------------------------------------------------------

/** One question of a chat: an answer, or an evidence map. */
export interface ChatItem {
  question: string;
  answer?: AskResponse | null;
  map?: EvidenceMap | null;
}

const STANCE_TEXT: Record<Stance, string> = {
  supporting: "Supports",
  contradicting: "Contradicts",
  not_addressing: "Does not address it",
};

/** Papers a stance was given for, from their own passage (not "doesn't address it"). */
function mapPaperIds(m: EvidenceMap): string[] {
  return m.papers.filter((p) => p.stance !== "not_addressing").map((p) => p.document_id);
}

function mapSections(m: EvidenceMap): string[] {
  const lines = ["*Evidence map: how each paper stands on this question.*", ""];
  const order: Stance[] = ["supporting", "contradicting", "not_addressing"];
  for (const p of [...m.papers].sort((x, y) => order.indexOf(x.stance) - order.indexOf(y.stance))) {
    const where = p.passage ? `, p. ${p.passage.page}` : "";
    lines.push(`- **${escapeMarkdown(p.title)}**${where}: ${STANCE_TEXT[p.stance]}. ${escapeMarkdown(p.reason)}`);
    if (p.quote && p.stance !== "not_addressing") lines.push(`  > ${escapeMarkdown(p.quote)}`);
  }
  if (m.papers.length === 0) lines.push("No papers to compare.");
  return lines;
}

/** Papers cited anywhere in the chat, in the order they first appear. */
export function chatDocumentIds(items: ChatItem[]): string[] {
  const ids: string[] = [];
  for (const it of items) {
    if (it.answer && !it.answer.refused) ids.push(...citedDocumentIds(it.answer));
    if (it.map) ids.push(...mapPaperIds(it.map));
  }
  return [...new Set(ids)];
}

/** "papertrail-chat-<slug>.md" from the chat's title (its first question). */
export function chatFileName(title: string): string {
  return exportFileName(title).replace(/^papertrail-answer-/, "papertrail-chat-");
}

/** A whole chat as Markdown: each question with its answer or evidence map, then one reference list. */
export function chatToMarkdown(title: string, items: ChatItem[], references?: Reference[]): string {
  const n = items.length;
  const lines = [`# ${escapeMarkdown(title)}`, "", `*A chat of ${n} ${n === 1 ? "question" : "questions"}.*`];
  items.forEach((it, i) => {
    lines.push("", `## ${i + 1}. ${escapeMarkdown(it.question)}`, "");
    if (it.answer) lines.push(...answerSections(it.answer, 3));
    else if (it.map) lines.push(...mapSections(it.map));
    else lines.push("*No answer was saved for this question.*");
  });
  lines.push(...referenceSection(references), "", FOOTER);
  return lines.join("\n") + "\n";
}
