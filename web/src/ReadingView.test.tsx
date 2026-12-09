import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import App from "./App";
import fx from "./test/fixtures.json";

function mockFetch(ask: (body: { question: string }) => unknown = () => fx.answer) {
  const routes: Record<string, (body: unknown) => unknown> = {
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
