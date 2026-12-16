import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "./App";
import fx from "./test/fixtures.json";
import type { Reference } from "./types";

const ref = (over: Partial<Reference>): Reference => ({
  document_id: "d1", key: "k", entry_type: "article", title: "T", authors: [], year: "", month: "", venue: "",
  fields: {}, arxiv_id: "", note: "", missing: [], authors_error: false, text: "", bibtex: "", ...over,
});
const REFS = {
  entries: [
    ref({ document_id: "d1", text: "Ana Ruiz (2021). Urban Green Spaces and Temperature. Urban Climate, 4(2)." }),
    ref({ document_id: "d2", text: "Climate Change Impacts.", missing: ["year", "venue"], authors_error: true }),
  ],
  bibtex: "% References exported from PaperTrail AI\n\n@article{ruiz2021urban,\n}\n",
};

const RealURL = URL;
const bodies: unknown[] = [];
const files: { name: string; type: string; text: Promise<string> }[] = [];

function readBlob(b: Blob) {
  return new Promise<string>((resolve) => {
    const r = new FileReader(); // jsdom's Blob has no .text()
    r.onload = () => resolve(r.result as string);
    r.readAsText(b);
  });
}

beforeEach(() => {
  localStorage.clear();
  bodies.length = files.length = 0;
  const routes: Record<string, () => unknown> = {
    "GET /health": () => fx.health,
    "GET /workspaces": () => fx.workspaces,
    "GET /workspaces/w1/documents": () => fx.documents,
    "GET /workspaces/w1/runs": () => fx.runs,
    "POST /workspaces/w1/ask": () => fx.answer,
    "POST /workspaces/w1/evidence-map": () => fx.evidence,
    "POST /workspaces/w1/references": () => REFS,
    "GET /workspaces/w1/conversations": () => [
      { id: "old", workspace_id: "w1", title: "Earlier question", created_at: "", updated_at: "2026-12-16T10:00:00Z", n_turns: 2 },
    ],
    "GET /conversations/old": () => ({
      id: "old", workspace_id: "w1", title: "Earlier question", created_at: "", updated_at: "", n_turns: 2,
      turns: [
        { question: "Earlier question", kind: "answer", data: { ...fx.answer, question: "Earlier question" }, created_at: "" },
        { question: "Do urban green spaces lower temperature?", kind: "map", data: fx.evidence, created_at: "" },
      ],
    }),
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? "GET"} ${new RealURL(url, "http://x").pathname}`;
      if (key.endsWith("/references")) bodies.push(JSON.parse(init!.body as string));
      const h = routes[key];
      return h ? new Response(JSON.stringify(h()), { status: 200 }) : new Response("{}", { status: 404 });
    }),
  );
  let last: Blob;
  // jsdom has no object URLs: stand in for them.
  vi.stubGlobal(
    "URL",
    Object.assign(Object.create(URL), URL, {
      createObjectURL: (b: Blob) => ((last = b), "blob:x"),
      revokeObjectURL: () => {},
    }),
  );
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    files.push({ name: this.download, type: last.type, text: readBlob(last) });
  });
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function answered() {
  render(<App />);
  await screen.findByTitle("Papers Analyzed: 3");
  await screen.findByText("Model ready");
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Your question"), "How do urban green spaces affect temperature?");
  await user.click(screen.getByRole("button", { name: "Send question" }));
  await screen.findAllByText("Urban Green Spaces and Temperature");
  return user;
}

it("exports the answer as Markdown with a reference list for the cited papers", async () => {
  const user = await answered();
  await user.click(screen.getAllByRole("button", { name: "Export" })[0]);
  await user.click(screen.getByRole("menuitem", { name: /Answer with quotes and references/ }));

  await waitFor(() => expect(files).toHaveLength(1));
  expect(bodies).toEqual([{ document_ids: ["d1", "d2"] }]); // only the cited papers, in citation order
  expect(files[0].name).toBe("papertrail-answer-how-do-urban-green-spaces-affect.md");
  const text = await files[0].text;
  expect(text).toContain("[Urban Green Spaces and Temperature, p. 4]");
  expect(text).toContain(
    "## References\n\n- Ana Ruiz (2021). Urban Green Spaces and Temperature. Urban Climate, 4(2).\n" +
      "- Climate Change Impacts. *(its first pages do not state its year or venue; its authors could not be read just now)*\n",
  );
  expect(await screen.findByText(/Saved papertrail-answer-how-do-urban-green-spaces-affect\.md\. 1 of 2 papers don’t state everything/)).toBeInTheDocument();
});

it("exports the cited papers as BibTeX", async () => {
  const user = await answered();
  await user.click(screen.getAllByRole("button", { name: "Export" })[0]);
  await user.click(screen.getByRole("menuitem", { name: /BibTeX for the cited papers \(\.bib\) · 2/ }));

  await waitFor(() => expect(files).toHaveLength(1));
  expect(files[0]).toMatchObject({ name: "how-do-urban-green-spaces-affect-references.bib", type: "application/x-bibtex" });
  expect(await files[0].text).toBe(REFS.bibtex);
  expect(await screen.findByText(/export again to retry/)).toBeInTheDocument();
});

it("exports every paper in the workspace as BibTeX from My Papers", async () => {
  render(<App />);
  await screen.findByTitle("Papers Analyzed: 3");
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "My Papers" }));
  await user.click(await screen.findByRole("button", { name: /Export BibTeX/ }));

  await waitFor(() => expect(files).toHaveLength(1));
  expect(bodies).toEqual([{ document_ids: null }]); // the whole workspace
  expect(files[0].name).toBe("climate-research-library-references.bib");
  expect(await screen.findByText(/Saved climate-research-library-references\.bib \(2 papers\)/)).toBeInTheDocument();
});

it("exports the open chat from the reading view as one Markdown file", async () => {
  const user = await answered();
  await user.click(screen.getByRole("button", { name: "Export chat" }));
  await waitFor(() => expect(files).toHaveLength(1));
  expect(files[0].name).toBe("papertrail-chat-how-do-urban-green-spaces-affect.md");
  const md = await files[0].text;
  expect(md).toContain("*A chat of 1 question.*");
  expect(md).toContain("## 1. How do urban green spaces affect temperature?");
  expect(md).toContain("## References");
  expect(bodies).toEqual([{ document_ids: ["d1", "d2"] }]);
  expect(await screen.findByText(/Saved papertrail-chat-how-do-urban-green-spaces-affect\.md/)).toBeInTheDocument();
});

it("exports a saved chat from Chat history, answers and evidence maps alike", async () => {
  render(<App />);
  await screen.findByText("Model ready");
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "History" }));
  await user.click(await screen.findByRole("button", { name: "Export chat Earlier question" }));
  await waitFor(() => expect(files).toHaveLength(1));
  expect(files[0].name).toBe("papertrail-chat-earlier-question.md");
  const md = await files[0].text;
  expect(md).toContain("*A chat of 2 questions.*");
  expect(md).toContain("## 1. Earlier question");
  expect(md).toContain("## 2. Do urban green spaces lower temperature?");
  expect(md).toContain("Supports. The authors report cooling.");
});
