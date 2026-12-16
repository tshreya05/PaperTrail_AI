import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "./App";
import fx from "./test/fixtures.json";
import type { Health } from "./types";

function serve(health: Health) {
  const routes: Record<string, unknown> = {
    "GET /health": health,
    "GET /workspaces": fx.workspaces,
    "GET /workspaces/w1/documents": fx.documents,
    "GET /workspaces/w1/runs": fx.runs,
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const h = routes[`${init?.method ?? "GET"} ${new URL(url, "http://x").pathname}`];
      return h ? new Response(JSON.stringify(h), { status: 200 }) : new Response("{}", { status: 404 });
    }),
  );
}

async function openMenu() {
  render(<App />);
  await screen.findByText("Model ready");
  await userEvent.setup().click(screen.getByRole("button", { name: "Model status" }));
}

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

it("shows background reading of paper details in the status menu", async () => {
  serve({ ...(fx.health as Health), details: { state: "reading", done: 1, total: 3 } });
  await openMenu();
  expect(screen.getByRole("menuitem", { name: /Reading paper details in the background: 2 of 3$/ })).toBeInTheDocument();
});

it("says when reading is paused while the app is in use", async () => {
  serve({ ...(fx.health as Health), details: { state: "waiting", done: 0, total: 2 } });
  await openMenu();
  expect(screen.getByRole("menuitem", { name: /1 of 2 \(paused while you work\)/ })).toBeInTheDocument();
});

it("says when the model did not respond", async () => {
  serve({ ...(fx.health as Health), details: { state: "model_down", done: 0, total: 0 } });
  await openMenu();
  expect(screen.getByRole("menuitem", { name: /the model didn’t respond; they’ll be read when you ask/ })).toBeInTheDocument();
});

it("adds nothing when there is nothing to read", async () => {
  serve({ ...(fx.health as Health), details: { state: "idle", done: 0, total: 0 } });
  await openMenu();
  expect(screen.queryByRole("menuitem", { name: /paper details/i })).not.toBeInTheDocument();
});
