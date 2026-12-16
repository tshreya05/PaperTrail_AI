import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import fx from "./test/fixtures.json";

type Handler = (body: unknown) => unknown | Promise<unknown>;

function mockFetch(overrides: Record<string, Handler> = {}) {
  const calls: { method: string; path: string; body: unknown }[] = [];
  const routes: Record<string, Handler> = {
    "GET /health": () => fx.health,
    "GET /workspaces": () => fx.workspaces,
    "GET /workspaces/w1/documents": () => fx.documents,
    "GET /workspaces/w1/runs": () => fx.runs,
    "POST /workspaces/w1/ask": () => fx.answer,
    "POST /workspaces/w1/evidence-map": () => fx.evidence,
    ...overrides,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = new URL(url, "http://x").pathname;
      const method = init?.method ?? "GET";
      const body = init?.body ? JSON.parse(init.body as string) : undefined;
      calls.push({ method, path, body });
      const h = routes[`${method} ${path}`];
      if (!h) return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
      const data = await h(body);
      return new Response(JSON.stringify(data), { status: 200 });
    }),
  );
  return calls;
}

async function ready() {
  render(<App />);
  await screen.findByTitle("Papers Analyzed: 3"); // the workspace and its papers have loaded
  await screen.findByText("Model ready");
}

async function ask(text = "How do urban green spaces affect temperature?") {
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Your question"), text);
  await user.click(screen.getByRole("button", { name: "Send question" }));
  return user;
}

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

describe("answer", () => {
  it("renders citation links, banner and verified claims", async () => {
    const calls = mockFetch();
    await ready();
    await ask();
    const link = await screen.findByRole("button", { name: "[Paper 1, p. 4]" });
    expect(link).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "[Paper 2, p. 7]" })).toBeInTheDocument();
    expect(screen.getByText(/Answer grounded in 2 sources/)).toBeInTheDocument();
    const takeaways = screen.getByRole("region", { name: "Key takeaways" });
    expect(within(takeaways).getByText("Key Takeaways (verified claims)")).toBeInTheDocument();
    expect(within(takeaways).getByText("Green spaces can reduce urban heat by 1-3°C")).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Urban Green Spaces and Temperature, page 4/ })).toHaveAttribute(
      "src",
      expect.stringContaining("/documents/d1/pages/4.png"),
    );
    const post = calls.find((c) => c.path === "/workspaces/w1/ask")!;
    expect(post.body).toEqual({
      question: "How do urban green spaces affect temperature?",
      verify: true,
      policy: "flag",
      request_id: expect.any(String), // lets the Stop button cancel it on the server
    });
  });

  it("shows an amber banner and tag when claims are unverified", async () => {
    mockFetch({
      "POST /workspaces/w1/ask": () => ({
        ...fx.answer,
        final_answer: "A claim [1] [unsupported] Another [2].",
        claims: [
          { ...fx.answer.claims[0], label: "unsupported" },
          { ...fx.answer.claims[1], label: "supported" },
        ],
        verification: { supported: 1, unsupported: 1, contradicted: 0, total: 2, all_supported: false },
      }),
    });
    await ready();
    await ask();
    expect(await screen.findByText(/1 of 2 claims could not be verified — tagged in the answer/)).toBeInTheDocument();
    expect(screen.getByText("⚠ unsupported")).toBeInTheDocument();
  });

  it("shows a neutral card instead of an answer on refusal", async () => {
    mockFetch({
      "POST /workspaces/w1/ask": () => ({
        ...fx.answer,
        refused: true,
        refusal_reason: "I couldn't find anything relevant to this question in the papers in this workspace.",
        citations: [],
        claims: [],
        final_answer: "I couldn't find anything relevant to this question in the papers in this workspace.",
      }),
    });
    await ready();
    await ask("What is the capital of France?");
    expect(await screen.findByText("No relevant passage found in this workspace")).toBeInTheDocument();
    expect(screen.queryByText(/Answer grounded/)).not.toBeInTheDocument();
  });

  it("shows progress and offers Stop instead of send while a request is pending, keeping the previous result", async () => {
    let release: (v: unknown) => void = () => {};
    let n = 0;
    mockFetch({
      "POST /workspaces/w1/ask": () => (n++ === 0 ? fx.answer : new Promise((r) => (release = r))),
    });
    await ready();
    const user = await ask();
    await screen.findByRole("button", { name: "[Paper 1, p. 4]" });
    await user.clear(screen.getByLabelText("Your question"));
    await user.type(screen.getByLabelText("Your question"), "Second question");
    await user.click(screen.getByRole("button", { name: "Send question" }));
    expect(await screen.findByText(/Working on your answer/)).toBeInTheDocument();
    expect(screen.getByText(/Retrieving passages → Drafting answer → Checking claims/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Send question" })).not.toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: "Stop" }).length).toBeGreaterThan(0);
    expect(screen.getByText("Busy")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "[Paper 1, p. 4]" })).toBeInTheDocument(); // previous result stays
    release(fx.answer);
    await waitFor(() => expect(screen.queryByText(/Working on your answer/)).not.toBeInTheDocument());
  });
});

describe("evidence map card", () => {
  it("shows donut percentage and stance rows", async () => {
    mockFetch();
    await ready();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Your question"), "Do urban green spaces lower temperature?");
    await user.click(screen.getByRole("button", { name: "Compare findings across papers" }));
    const card = await screen.findByRole("region", { name: "Cross-Paper Evidence Map" });
    await within(card).findByText("67%");
    expect(within(card).getByText("Support among papers that address it")).toBeInTheDocument();
    expect(within(card).getAllByText("Supports").length).toBe(2); // legend + first paper pill (card shows three rows)
    expect(within(card).getAllByText("Contradicts").length).toBeGreaterThan(0);
    expect(within(card).getByText("Paper 1")).toBeInTheDocument();
    expect(within(card).getByText(/Tree cover can lower surface temperatures/)).toBeInTheDocument();
    expect(within(card).getByText("Not Addressed", { selector: "span.rounded-full" })).toBeInTheDocument();
  });

  it("shows a dash when no paper addresses the question", async () => {
    mockFetch({
      "POST /workspaces/w1/evidence-map": () => ({
        ...fx.evidence,
        papers: fx.evidence.papers.slice(2, 3),
        counts: { supporting: 0, contradicting: 0, not_addressing: 1 },
      }),
    });
    await ready();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Your question"), "Anything?");
    await user.click(screen.getByRole("button", { name: "Compare findings across papers" }));
    const card = await screen.findByRole("region", { name: "Cross-Paper Evidence Map" });
    await within(card).findByText("Sustainable Cities");
    expect(within(card).getByText("—")).toBeInTheDocument();
  });

  it("greys rule-labelled rows and explains them in plain words", async () => {
    mockFetch({
      "POST /workspaces/w1/evidence-map": () => ({
        ...fx.evidence,
        papers: [{ ...fx.evidence.papers[2], source: "rule:below_threshold", quote: "" }],
        counts: { supporting: 0, contradicting: 0, not_addressing: 1 },
      }),
    });
    await ready();
    const user = userEvent.setup();
    await user.type(screen.getByLabelText("Your question"), "Anything?");
    await user.click(screen.getByRole("button", { name: "Compare findings across papers" }));
    expect((await screen.findAllByText("Rule-based result")).length).toBeGreaterThan(0);
    expect(screen.getByText("No paper was relevant enough to take a stance")).toBeInTheDocument();
  });
});

describe("content rules", () => {
  it("has no paid-tier wording, accuracy figure or hardcoded person", async () => {
    mockFetch();
    await ready();
    expect(document.body.textContent).toContain("Welcome back, Researcher!"); // the dashboard greeting
    await ask();
    await screen.findByRole("button", { name: "[Paper 1, p. 4]" });
    const text = document.body.textContent ?? "";
    expect(text).not.toMatch(/\bPro\b/);
    expect(text).not.toMatch(/Upgrade/i);
    expect(text).not.toMatch(/accuracy/i);
    expect(text).not.toMatch(/92\s?%/);
    expect(text).not.toMatch(/Shreya|@email\.com/);
  });
});

describe("workspaces", () => {
  it("offers to create a first workspace and creates it", async () => {
    let created: unknown;
    mockFetch({
      "GET /workspaces": () => [],
      "POST /workspaces": (b) => {
        created = b;
        return { id: "w9", name: (b as { name: string }).name, created_at: "2026-11-30T00:00:00Z" };
      },
      "GET /workspaces/w9/documents": () => [],
      "GET /workspaces/w9/runs": () => [],
    });
    render(<App />);
    const user = userEvent.setup();
    await user.click(await screen.findByRole("button", { name: "+ Create your first workspace" }));
    await user.type(screen.getByLabelText("Workspace name"), "My Library");
    await user.click(screen.getByRole("button", { name: "Create workspace" }));
    await waitFor(() => expect(created).toEqual({ name: "My Library" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
    expect(screen.getAllByText("My Library").length).toBeGreaterThan(0);
  });

  it("has a New workspace item in the Ask card dropdown", async () => {
    mockFetch();
    await ready();
    const user = userEvent.setup();
    await user.click(screen.getByRole("button", { name: "Select workspace" }));
    await user.click(screen.getByRole("menuitem", { name: "+ New workspace" }));
    expect(screen.getByRole("dialog", { name: "New workspace" })).toBeInTheDocument();
  });
});
