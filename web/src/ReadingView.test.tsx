import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import fx from "./test/fixtures.json";

function mockFetch(
  ask: (body: { question: string }) => unknown = () => fx.answer,
  extra: Record<string, (body: unknown) => unknown> = {},
) {
  const routes: Record<string, (body: unknown) => unknown> = {
    ...extra,
    "GET /health": () => fx.health,
    "GET /workspaces": () => fx.workspaces,
    "GET /workspaces/w1/documents": () => fx.documents,
    "GET /workspaces/w1/runs": () => fx.runs,
    "POST /workspaces/w1/ask": (b) => ask(b as { question: string }),
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = new URL(url, "http://x").pathname;
      const h = routes[`${init?.method ?? "GET"} ${path}`];
      if (!h) return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
      return new Response(JSON.stringify(await h(init?.body ? JSON.parse(init.body as string) : undefined)), { status: 200 });
    }),
  );
}

async function askFromDashboard(text = "How do urban green spaces affect temperature?") {
  render(<App />);
  await screen.findByText("Model ready");
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Your question"), text);
  await user.click(screen.getByRole("button", { name: "Send question" }));
  await screen.findByRole("button", { name: "[Paper 1, p. 4]" });
  return user;
}

const paper = () => screen.getByRole("region", { name: "Paper" });
const conversation = () => screen.getByRole("region", { name: "Conversation" });

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

describe("reading view", () => {
  it("opens a split view with the cited page beside the conversation", async () => {
    mockFetch();
    await askFromDashboard();
    expect(screen.queryByText("Ask. Verify.")).not.toBeInTheDocument(); // dashboard hero replaced
    expect(within(paper()).getByRole("img", { name: "Urban Green Spaces and Temperature, page 4" })).toHaveAttribute(
      "src",
      expect.stringContaining("/documents/d1/pages/4.png"),
    );
    expect(within(paper()).getByText("Page 4 of 12")).toBeInTheDocument();
    expect(within(paper()).queryByText(/Tree cover can lower surface temperature/)).not.toBeInTheDocument();
    const passage = within(conversation()).getByRole("region", { name: "Cited passage" });
    expect(within(passage).getByText(/Tree cover can lower surface temperature/)).toBeInTheDocument();
    expect(within(passage).getByText(/Paper 1, p\. 4/)).toBeInTheDocument();
    expect(within(conversation()).getByText("How do urban green spaces affect temperature?")).toBeInTheDocument();
  });

  it("turns the paper pane to a citation when it is clicked", async () => {
    mockFetch();
    const user = await askFromDashboard();
    await user.click(within(conversation()).getByRole("button", { name: "[Paper 2, p. 7]" }));
    expect(within(paper()).getByRole("img", { name: "Climate Change Impacts, page 7" })).toBeInTheDocument();
    expect(within(paper()).getByText("Page 7 of 18")).toBeInTheDocument();
    expect(within(paper()).getByRole("tab", { name: /Paper 2/ })).toHaveAttribute("aria-selected", "true");
    const passage = within(conversation()).getByRole("region", { name: "Cited passage" });
    expect(within(passage).getByText(/In dense cities the reduction in tempera/)).toBeInTheDocument();
  });

  it("browses neighbouring pages and returns to the cited one", async () => {
    mockFetch();
    const user = await askFromDashboard();
    await user.click(within(paper()).getByRole("button", { name: "Next page" }));
    expect(within(paper()).getByRole("img", { name: "Urban Green Spaces and Temperature, page 5" })).toBeInTheDocument();
    await user.click(within(paper()).getByRole("button", { name: /Back to the cited page/ }));
    expect(within(paper()).getByText("Page 4 of 12")).toBeInTheDocument();
  });

  it("zooms the page in and out, rendered at high resolution", async () => {
    mockFetch();
    const user = await askFromDashboard();
    const img = within(paper()).getByRole("img", { name: "Urban Green Spaces and Temperature, page 4" });
    expect(img).toHaveAttribute("src", expect.stringContaining("zoom=2.5"));
    expect(img.parentElement).toHaveStyle({ width: "100%" });
    await user.click(within(paper()).getByRole("button", { name: "Zoom in" }));
    expect(within(paper()).getByText("125%")).toBeInTheDocument();
    expect(within(paper()).getByRole("img", { name: /page 4/ }).parentElement).toHaveStyle({ width: "125%" });
    await user.click(within(paper()).getByRole("button", { name: "Zoom out" }));
    await user.click(within(paper()).getByRole("button", { name: "Zoom out" }));
    expect(within(paper()).getByText("75%")).toBeInTheDocument();
    await user.click(within(paper()).getByTitle("Fit to width"));
    expect(within(paper()).getByText("100%")).toBeInTheDocument();
  });

  it("goes back to the dashboard and can return to the conversation", async () => {
    mockFetch();
    const user = await askFromDashboard();
    await user.click(screen.getByRole("button", { name: "Back to dashboard" }));
    expect(screen.queryByRole("region", { name: "Conversation" })).not.toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /Return to reading mode \(1 question\)/ }));
    expect(within(conversation()).getByText("How do urban green spaces affect temperature?")).toBeInTheDocument();
  });

  it("keeps earlier questions when a follow-up is asked", async () => {
    mockFetch((b) => ({ ...fx.answer, question: b.question }));
    const user = await askFromDashboard();
    await user.type(screen.getByLabelText("Your question"), "What about dense cities?");
    await user.click(screen.getByRole("button", { name: "Send question" }));
    await waitFor(() => expect(within(conversation()).getByText("2 questions")).toBeInTheDocument());
    expect(within(conversation()).getByText("How do urban green spaces affect temperature?")).toBeInTheDocument();
    expect(within(conversation()).getByText("What about dense cities?")).toBeInTheDocument();
    await waitFor(() => expect(within(conversation()).getAllByRole("button", { name: "[Paper 1, p. 4]" }).length).toBe(2));
  });
});

describe("highlighting", () => {
  const answerWithQuote = {
    ...fx.answer,
    sentences: [
      { text: "Trees cool cities.", citations: [1], quote: "Tree cover can lower surface temperatures", quote_found: true, citation_repaired: false },
      { text: "Not found.", citations: [1], quote: "a phrase the matcher did not find", quote_found: false, citation_repaired: false },
    ],
  };
  const spans = {
    page: 4,
    spans: [
      { kind: "passage", match: 1, rects: [[0.1, 0.2, 0.9, 0.22], [0.1, 0.22, 0.6, 0.24]] },
      { kind: "quote", match: 1, rects: [[0.1, 0.2, 0.5, 0.22]] },
    ],
  };

  async function openWithHighlights() {
    const requests: unknown[] = [];
    mockFetch(() => answerWithQuote, {
      "POST /documents/d1/pages/4/highlights": (b) => (requests.push(b), spans),
    });
    const user = await askFromDashboard();
    fireEvent.load(within(paper()).getByRole("img", { name: /page 4/ }));
    return { user, requests };
  }

  it("asks for the cited passage and the quoted phrase, and draws both", async () => {
    const { requests } = await openWithHighlights();
    const group = await within(paper()).findByRole("group", { name: "Highlights" });
    const boxes = group.querySelectorAll("[data-kind]");
    expect(boxes).toHaveLength(3);
    const quote = group.querySelector('[data-kind="quote"]') as HTMLElement;
    expect(quote).toHaveClass("bg-yellow-300/70");
    expect(quote.style.left).toBe("9.7%");
    expect(group.querySelectorAll('[data-kind="passage"]')[0]).toHaveClass("bg-yellow-200/40");
    expect(requests).toEqual([
      {
        texts: [
          { kind: "passage", text: fx.answer.citations[0].text },
          { kind: "quote", text: "Tree cover can lower surface temperatures" }, // unfound quote left out
        ],
      },
    ]);
  });

  it("can be switched off, and is not drawn on other pages", async () => {
    const { user } = await openWithHighlights();
    await within(paper()).findByRole("group", { name: "Highlights" });
    await user.click(within(paper()).getByRole("button", { name: /Highlight/ }));
    expect(within(paper()).queryByRole("group", { name: "Highlights" })).not.toBeInTheDocument();
    await user.click(within(paper()).getByRole("button", { name: /Highlight/ }));
    await within(paper()).findByRole("group", { name: "Highlights" });
    await user.click(within(paper()).getByRole("button", { name: "Next page" }));
    fireEvent.load(within(paper()).getByRole("img", { name: /page 5/ }));
    expect(within(paper()).queryByRole("group", { name: "Highlights" })).not.toBeInTheDocument();
  });

  it("shows the page without highlights if they cannot be fetched", async () => {
    mockFetch(() => answerWithQuote); // highlights route missing -> 404
    await askFromDashboard();
    fireEvent.load(within(paper()).getByRole("img", { name: /page 4/ }));
    await waitFor(() => expect(within(paper()).getByRole("img", { name: /page 4/ })).toHaveClass("opacity-100"));
    expect(within(paper()).queryByRole("group", { name: "Highlights" })).not.toBeInTheDocument();
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });
});

describe("evidence map in the reading view", () => {
  async function mapFromDashboard(extra: Record<string, (body: unknown) => unknown> = {}) {
    mockFetch(undefined, { "POST /workspaces/w1/evidence-map": () => fx.evidence, ...extra });
    render(<App />);
    await screen.findByText("Model ready");
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Your question"), "Do urban green spaces lower temperature?");
    await user.click(screen.getByRole("button", { name: "Compare findings across papers" }));
    const card = await screen.findByRole("region", { name: "Cross-Paper Evidence Map" });
    await within(card).findByText(fx.evidence.papers[0].title);
    return { user, card };
  }

  it("opens a paper's deciding page from the dashboard card, with its quote highlighted", async () => {
    const requests: unknown[] = [];
    const { user, card } = await mapFromDashboard({
      "POST /documents/d2/pages/7/highlights": (b) => (
        requests.push(b),
        { page: 7, spans: [{ kind: "quote", match: 1, rects: [[0.1, 0.3, 0.6, 0.32]] }] }
      ),
    });
    await user.click(within(card).getByRole("button", { name: /Paper 2/ }));
    expect(within(paper()).getByRole("img", { name: "Climate Change Impacts, page 7" })).toBeInTheDocument();
    expect(within(paper()).getByText(/deciding passage/)).toBeInTheDocument();
    fireEvent.load(within(paper()).getByRole("img", { name: /page 7/ }));
    const group = await within(paper()).findByRole("group", { name: "Highlights" });
    expect(group.querySelector('[data-kind="quote"]')).not.toBeNull();
    expect(requests[0]).toEqual({
      texts: [
        { kind: "passage", text: fx.evidence.papers[1].passage!.text },
        { kind: "quote", text: fx.evidence.papers[1].quote },
      ],
    });
    // The conversation lists every paper's stance; the opened one is selected.
    const stances = within(conversation()).getByRole("list", { name: "Paper stances" });
    expect(within(stances).getAllByRole("button")).toHaveLength(fx.evidence.papers.length);
    expect(within(stances).getByRole("button", { name: /Paper 2/ })).toHaveAttribute("aria-pressed", "true");
  });

  it("switches papers from the conversation and keeps a paper without a deciding passage closed", async () => {
    const { user, card } = await mapFromDashboard();
    await user.click(within(card).getByRole("button", { name: /Paper 1/ }));
    const stances = within(conversation()).getByRole("list", { name: "Paper stances" });
    await user.click(within(stances).getByRole("button", { name: /Paper 3/ }));
    expect(within(paper()).getByRole("img", { name: "Sustainable Cities, page 10" })).toBeInTheDocument();
    expect(within(paper()).getByRole("tab", { name: /Paper 3/ })).toHaveAttribute("aria-selected", "true");
  });

  it("does not offer to open a rule-labelled paper", async () => {
    const { user } = await mapFromDashboard({
      "POST /workspaces/w1/evidence-map": () => ({
        ...fx.evidence,
        papers: [fx.evidence.papers[0], { ...fx.evidence.papers[2], source: "rule:below_threshold", quote: "" }],
        counts: { supporting: 1, contradicting: 0, not_addressing: 1 },
      }),
    });
    await user.click(screen.getByRole("tab", { name: "Cross-Paper Evidence Map" }));
    const rows = screen.getAllByRole("button", { expanded: false });
    await user.click(rows[rows.length - 1]); // expand the rule-labelled row
    expect(screen.queryByRole("button", { name: /Open in paper/ })).toBeNull();
    await user.click(rows[rows.length - 2]); // expand the judged row
    await user.click(screen.getByRole("button", { name: "Open in paper (p. 4)" }));
    expect(within(paper()).getByRole("img", { name: "Urban Green Spaces and Temperature, page 4" })).toBeInTheDocument();
  });
});
