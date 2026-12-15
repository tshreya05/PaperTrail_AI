import { render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "./App";
import fx from "./test/fixtures.json";

function mockFetch(health: unknown) {
  const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? "GET"} ${new URL(url, "http://x").pathname}`;
      if (key === "GET /health") return json(health);
      if (key === "GET /workspaces") return json(fx.workspaces);
      if (key === "GET /workspaces/w1/documents") return json(fx.documents);
      if (key === "GET /workspaces/w1/runs") return json(fx.runs);
      return json({ detail: "not found" }, 404);
    }),
  );
}

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

it("shows re-indexing progress after the search model changed", async () => {
  mockFetch({ ...fx.health, index: { state: "reindexing", done: 3, total: 25, error: null } });
  render(<App />);
  expect(await screen.findByText(/your papers are being re-indexed \(3\/25 done\)/)).toBeInTheDocument();
  expect(screen.getByText("Re-indexing papers 3/25")).toBeInTheDocument();
});

it("says nothing about the index when it is ready", async () => {
  mockFetch({ ...fx.health, index: { state: "ready", done: 0, total: 0, error: null } });
  render(<App />);
  expect(await screen.findByText("Model ready")).toBeInTheDocument();
  expect(screen.queryByText(/re-indexed/)).not.toBeInTheDocument();
});

it("reports a failed re-index", async () => {
  mockFetch({ ...fx.health, index: { state: "error", done: 2, total: 25, error: "disk full" } });
  render(<App />);
  expect(await screen.findByText(/Re-indexing for the new search model failed: disk full/)).toBeInTheDocument();
});

it("says 'starting' before the papers are counted", async () => {
  mockFetch({ ...fx.health, index: { state: "reindexing", done: 0, total: 0, error: null } });
  render(<App />);
  expect(await screen.findByText(/being re-indexed \(starting\)/)).toBeInTheDocument();
});
