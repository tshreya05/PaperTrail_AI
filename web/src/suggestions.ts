/** Suggested questions for the current workspace, built from its papers' titles (no model call).
 *  Paper names use the short title the server recognises when a question names a paper
 *  (papertrail/retrieval/named.py rule 1: the part before a colon, or a title of at most six words). */
import type { Doc } from "./types";

const MAX_TITLE_WORDS = 6;

/** The server's short title, or null when the title is long and has no colon. */
export function shortTitle(title: string): string | null {
  const t = title.split(/\s+/).filter(Boolean).join(" ");
  const head = t.includes(":") ? t.split(":", 1)[0].trim() : t.split(" ").length <= MAX_TITLE_WORDS ? t : "";
  return head.length >= 3 ? head : null;
}

/** "NEURAL MACHINE TRANSLATION" reads as "Neural Machine Translation"; mixed case is left as it is. */
function readable(title: string): string {
  if (title !== title.toUpperCase()) return title;
  return title.toLowerCase().replace(/\b[a-z]/g, (c) => c.toUpperCase());
}

/** Up to four questions: two about the papers themselves (answered instantly from their first
 *  pages) and two about their content, naming papers by their short titles. */
export function suggestedQuestions(docs: Doc[]): string[] {
  const named = docs
    .map((d) => shortTitle(readable(d.title || "")))
    .filter((t): t is string => t !== null);
  if (docs.length === 0) return [];
  if (docs.length === 1) {
    const t = named[0];
    return t
      ? [`When was “${t}” published?`, `Who wrote “${t}”?`, `What is the main contribution of “${t}”?`]
      : ["When was this paper published?", "Who wrote this paper?", "What is the main contribution of this paper?"];
  }
  const out = ["When were these papers published?", "Who wrote these papers?"];
  if (named[0]) out.push(`What is the main contribution of “${named[0]}”?`);
  if (named.length >= 2) out.push(`How does “${named[0]}” differ from “${named[1]}”?`);
  else out.push("What do these papers have in common?");
  return out;
}
