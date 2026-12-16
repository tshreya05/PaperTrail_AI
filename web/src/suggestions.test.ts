import { describe, expect, it } from "vitest";
import { shortTitle, suggestedQuestions } from "./suggestions";
import type { Doc } from "./types";

const doc = (title: string): Doc => ({ id: title, workspace_id: "w", filename: `${title}.pdf`, title, n_pages: 1, n_chunks: 1, created_at: "" }) as Doc;

describe("shortTitle (matches the server's named-paper rule)", () => {
  it("takes the part before a colon, or a title of at most six words", () => {
    expect(shortTitle("BERT: Pre-training of Deep Bidirectional Transformers")).toBe("BERT");
    expect(shortTitle("Attention is All you Need")).toBe("Attention is All you Need");
    expect(shortTitle("Explainable AI Methods - A Brief Overview")).toBeNull(); // 7 words, no colon
    expect(shortTitle("AI: x")).toBeNull(); // too short to name a paper
  });
});

describe("suggestedQuestions", () => {
  it("asks about the papers themselves and names papers by their short titles", () => {
    expect(suggestedQuestions([doc("Attention is All you Need"), doc("BERT: Pre-training of Transformers")])).toEqual([
      "When were these papers published?",
      "Who wrote these papers?",
      "What is the main contribution of “Attention is All you Need”?",
      "How does “Attention is All you Need” differ from “BERT”?",
    ]);
  });
  it("names one paper by title, and makes capitals readable", () => {
    expect(suggestedQuestions([doc("NEURAL MACHINE TRANSLATION")])).toEqual([
      "When was “Neural Machine Translation” published?",
      "Who wrote “Neural Machine Translation”?",
      "What is the main contribution of “Neural Machine Translation”?",
    ]);
  });
  it("falls back to general questions when no title is short enough to name", () => {
    const long = doc("A Very Long Title Without Any Colon In It");
    expect(suggestedQuestions([long])[0]).toBe("When was this paper published?");
    expect(suggestedQuestions([long, long]).slice(2)).toEqual(["What do these papers have in common?"]);
    expect(suggestedQuestions([])).toEqual([]);
  });
});
