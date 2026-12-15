import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "./App";
import { AppProvider } from "./state";
import { RefusalCard } from "./components/AnswerTab";
import fx from "./test/fixtures.json";
import type { AskResponse } from "./types";

const CLOSEST = [
  { chunk_id: "d2:0007", document_id: "d2", document_title: "Climate Change Impacts", page: 7, section: "4 Results > 4.2 Cities", text: "In dense cities the reduction in temperature was minimal.", score: 0.58 },
  { chunk_id: "d1:0004", document_id: "d1", document_title: "Urban Green Spaces and Temperature", page: 4, section: "", text: "Tree cover can lower surface temperatures.", score: 0.55 },
];

const refused = (extra: Partial<AskResponse> = {}): AskResponse => ({
  ...(fx.answer as AskResponse),
  refused: true,
  refusal_reason: "I couldn't find anything relevant to this question in the papers in this workspace.",
  final_answer: "I couldn't find anything relevant to this question in the papers in this workspace.",
  citations: [],
  claims: [],
  verification: null,
  closest_passages: CLOSEST,
  ...extra,
});

function mockFetch(answer: AskResponse) {
  const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? "GET"} ${new URL(url, "http://x").pathname}`;
      if (key === "POST /workspaces/w1/ask") return json(answer);
      if (key === "GET /health") return json(fx.health);
      if (key === "GET /workspaces") return json(fx.workspaces);
      if (key === "GET /workspaces/w1/documents") return json(fx.documents);
      if (key === "GET /workspaces/w1/runs") return json(fx.runs);
      return json({ detail: "not found" }, 404);
    }),
  );
}

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

it("lists the closest passages under a refusal, with paper, page and section", () => {
  mockFetch(refused());
  render(<AppProvider><RefusalCard answer={refused()} /></AppProvider>);  // the card's "Answer anyway" button uses the app state
  expect(screen.getByText("No relevant passage found in this workspace")).toBeInTheDocument();
  const list = screen.getByRole("region", { name: "Closest passages found" });
  expect(within(list).getByText("Closest passages found (these did not answer the question)")).toBeInTheDocument();
  const items = within(list).getAllByRole("listitem");
  expect(items).toHaveLength(2);
  expect(items[0]).toHaveTextContent("Climate Change Impacts · p. 7 · 4.2 Cities");
  expect(items[0]).toHaveTextContent("In dense cities the reduction in temperature was minimal.");
  expect(items[1]).toHaveTextContent("Urban Green Spaces and Temperature · p. 4");
  expect(items[1]).not.toHaveTextContent("· p. 4 ·"); // no section shown when unknown
  expect(within(list).queryByRole("button")).not.toBeInTheDocument(); // no pane to jump to here
});

it("shows nothing extra when no passage was retrieved", () => {
  mockFetch(refused());
  render(<AppProvider><RefusalCard answer={refused({ closest_passages: [] })} /></AppProvider>);  // the card's "Answer anyway" button uses the app state
  expect(screen.queryByRole("region", { name: "Closest passages found" })).not.toBeInTheDocument();
});

it("opens a closest passage's page in the reading view", async () => {
  mockFetch(refused());
  render(<App />);
  await screen.findByText("Model ready");
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Your question"), "Do parks cool cities?");
  await user.click(screen.getByRole("button", { name: "Send question" }));

  const list = await screen.findByRole("region", { name: "Closest passages found" });
  await user.click(within(list).getByRole("button", { name: "Open Climate Change Impacts, page 7" }));
  const pane = screen.getByRole("region", { name: "Paper" });
  expect(within(pane).getByRole("img", { name: "Climate Change Impacts, page 7" })).toHaveAttribute(
    "src",
    expect.stringContaining("/documents/d2/pages/7.png"),
  );
  expect(within(pane).getAllByText("Closest 1").length).toBeGreaterThan(0); // pane header and switcher
});
