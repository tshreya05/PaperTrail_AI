import { describe, expect, it } from "vitest";
import { answerToMarkdown, bibFileName, chatDocumentIds, chatFileName, chatToMarkdown, escapeMarkdown, exportFileName } from "./exportMarkdown";
import fx from "./test/fixtures.json";
import type { AskResponse, EvidenceMap, Reference } from "./types";

const base = fx.answer as AskResponse;

describe("answerToMarkdown", () => {
  it("writes the question, one line per sentence with [title, p. N] citations, and a Sources list", () => {
    const md = answerToMarkdown(base);
    expect(md.startsWith("# How do urban green spaces affect temperature?\n")).toBe(true);
    // The fixture's first sentence has no citation marker, so it stays with the next one, as the UI shows it.
    // "regions [1]. However": the period after the marker ends the cited sentence.
    expect(md).toContain(
      "\n- Urban green spaces are associated with lower summer temperatures, primarily due to increased shade and " +
        "evapotranspiration. Studies show temperature reductions of 1-3°C in greened urban areas compared to " +
        "built-up regions. [Urban Green Spaces and Temperature, p. 4]\n" +
        "- However, the effect can vary based on city design and tree coverage, with some studies reporting minimal " +
        "impact. [Climate Change Impacts, p. 7]\n",
    );
    expect(md).toContain("*Claim check: all 2 claims were supported by the cited passages.*");
    expect(md).toContain(
      "## Sources\n\n1. **Urban Green Spaces and Temperature**, p. 4 (Results)\n\n" +
        "   > Tree cover can lower surface temperatures by 1-3°C through shade and evapotranspiration.\n",
    );
    expect(md).toContain("2. **Climate Change Impacts**, p. 7 (Discussion)\n\n   > In dense cities the reduction in temperature was minimal.");
    expect(md).not.toMatch(/⚠|unverified/);
    expect(md.endsWith("\n") && !md.endsWith("\n\n")).toBe(true);
  });

  it("marks flagged sentences as unverified and lists several citations on one sentence", () => {
    const md = answerToMarkdown({
      ...base,
      final_answer: "Trees cool streets. [1][2] Parks cool cities a lot. [2] [unsupported] Heat rises. [1] [contradicted]",
      verification: { supported: 1, unsupported: 1, contradicted: 1, total: 3, all_supported: false },
    });
    expect(md).toContain("- Trees cool streets. [Urban Green Spaces and Temperature, p. 4] [Climate Change Impacts, p. 7]\n");
    expect(md).toContain(
      "- Parks cool cities a lot. [Climate Change Impacts, p. 7] **⚠ unverified: the cited passage does not support this**",
    );
    expect(md).toContain(
      "- Heat rises. [Urban Green Spaces and Temperature, p. 4] **⚠ unverified: the cited passage contradicts this**",
    );
    expect(md).toContain("*Claim check: 2 of 3 claims could not be verified against the cited passages (marked ⚠ above).*");
  });

  it("says the papers do not answer a refused question, with no Sources", () => {
    const md = answerToMarkdown({
      ...base,
      refused: true,
      refusal_reason: "The retrieved passages don't contain an answer to this question.",
      final_answer: "The retrieved passages don't contain an answer to this question.",
      citations: [],
      claims: [],
      verification: null,
    });
    expect(md).toContain("The papers in this workspace do not answer this question.");
    expect(md).toContain("> The retrieved passages don't contain an answer to this question.");
    expect(md).not.toContain("## Sources");
  });

  it("escapes Markdown in the question, sentences, titles and passages", () => {
    const md = answerToMarkdown({
      ...base,
      question: "# Is *attention* [all] you need? <b>",
      final_answer: "It uses `code` and a_b | c. [1]",
      citations: [{ ...base.citations[0], document_title: "Paper [v2] *draft*", text: "Line one\n# not a heading\n- not a list > quote" }],
      verification: null,
    });
    expect(md.split("\n")[0]).toBe("# \\# Is \\*attention\\* \\[all\\] you need? \\<b\\>");
    expect(md).toContain("- It uses \\`code\\` and a\\_b \\| c. [Paper \\[v2\\] \\*draft\\*, p. 4]");
    expect(md).toContain("1. **Paper \\[v2\\] \\*draft\\***, p. 4 (Results)");
    // The passage stays on one blockquote line: its newlines cannot start a heading or a list.
    expect(md).toContain("   > Line one \\# not a heading - not a list \\> quote\n");
  });
});

describe("escapeMarkdown", () => {
  it("escapes a leading list or numbered-list marker and leaves plain text alone", () => {
    expect(escapeMarkdown("- item")).toBe("\\- item");
    expect(escapeMarkdown("1. first")).toBe("1\\. first");
    expect(escapeMarkdown("28.4 BLEU (Table 2) on WMT 2014.")).toBe("28.4 BLEU (Table 2) on WMT 2014.");
  });
});

describe("exportFileName", () => {
  it("slugs the question", () => {
    expect(exportFileName("How do urban green spaces affect temperature?")).toBe(
      "papertrail-answer-how-do-urban-green-spaces-affect.md",
    );
    expect(exportFileName("Qu'est-ce que l'attention ? Café / naïve")).toBe("papertrail-answer-qu-est-ce-que-l-attention.md");
    expect(exportFileName("?!")).toBe("papertrail-answer-question.md");
    expect(exportFileName("a".repeat(80))).toBe(`papertrail-answer-${"a".repeat(50)}.md`);
  });
});

describe("bibFileName", () => {
  it("names the file after the workspace or question", () => {
    expect(bibFileName("Explainable AI")).toBe("explainable-ai-references.bib");
    expect(bibFileName("?!")).toBe("question-references.bib");
  });
});

describe("chatToMarkdown", () => {
  const map = fx.evidence as unknown as EvidenceMap;
  const refused = { ...base, question: "Who funded it?", refused: true, refusal_reason: "No passage mentions funding.", citations: [] };
  const followUp = { ...base, question: "How much do parks cool cities?", typed_question: "How much?" };
  const items = [
    { question: "How do urban green spaces affect temperature?", answer: base },
    { question: "How much?", answer: followUp },
    { question: "Who funded it?", answer: refused },
    { question: "Do urban green spaces lower temperature?", map },
  ];

  it("numbers each question, keeps each answer's quotes and adds one reference list at the end", () => {
    const refs = [{ text: "Ana Ruiz (2021). Urban Green Spaces and Temperature.", missing: [], authors_error: false }] as unknown as Reference[];
    const md = chatToMarkdown("How do urban green spaces affect temperature?", items, refs);
    expect(md.startsWith("# How do urban green spaces affect temperature?\n\n*A chat of 4 questions.*\n")).toBe(true);
    expect(md).toContain("\n## 1. How do urban green spaces affect temperature?\n\n### Answer\n");
    expect(md).toContain("\n## 2. How much?\n\n*Asked as: How much?*"); // a rewritten follow-up says how it was read
    expect(md.match(/### Sources/g)).toHaveLength(2); // per answer: citation numbers restart in each
    expect(md).toContain("\n## 3. Who funded it?\n\n### Answer\n\nThe papers in this workspace do not answer this question.\n\n> No passage mentions funding.");
    expect(md).toContain("- **Urban Green Spaces and Temperature**, p. 4: Supports. The authors report cooling.");
    expect(md).toContain("- **Climate Change Impacts**, p. 7: Contradicts. The authors report minimal change.");
    expect(md.match(/## References/g)).toHaveLength(1);
    expect(md).toContain("## References\n\n- Ana Ruiz (2021). Urban Green Spaces and Temperature.");
    expect(md.endsWith("\n\n*Exported from PaperTrail AI.*\n")).toBe(true);
  });

  it("lists the cited papers once, in order, skipping refused answers and papers that don't address a map's question", () => {
    expect(chatDocumentIds(items)).toEqual(["d1", "d2", "d4"]); // d3 does not address the map's question
    expect(chatDocumentIds([{ question: "Who funded it?", answer: refused }])).toEqual([]);
    const silent = { ...map, papers: map.papers.map((p) => ({ ...p, stance: "not_addressing" as const })) };
    expect(chatDocumentIds([{ question: "q", map: silent }])).toEqual([]);
  });

  it("names the file after the chat", () => {
    expect(chatFileName("Do parks cool cities?")).toBe("papertrail-chat-do-parks-cool-cities.md");
  });
});
