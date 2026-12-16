import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "./App";
import fx from "./test/fixtures.json";

const W2 = { id: "w2", name: "Second Library", created_at: "2026-11-05T00:00:00Z" };

function mockFetch(deleteStatus = 204) {
  const deletes: string[] = [];
  const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = new URL(url, "http://x").pathname;
      const key = `${init?.method ?? "GET"} ${path}`;
      if (init?.method === "DELETE" && path.startsWith("/workspaces/")) {
        deletes.push(path);
        return deleteStatus === 204 ? new Response(null, { status: 204 }) : json({ detail: "Database is locked" }, deleteStatus);
      }
      if (key === "GET /health") return json(fx.health);
      if (key === "GET /workspaces") return json([...fx.workspaces, W2]);
      if (key === "GET /workspaces/w1/documents") return json(fx.documents);
      if (key === "GET /workspaces/w2/documents") return json([]);
      if (key === "GET /workspaces/w1/runs" || key === "GET /workspaces/w2/runs") return json([]);
      return json({ detail: "not found" }, 404);
    }),
  );
  return deletes;
}

async function openDeleteDialog() {
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Current workspace" }));
  await user.click(screen.getByRole("menuitem", { name: "Delete this workspace…" }));
  return { user, dialog: screen.getByRole("dialog", { name: "Delete workspace" }) };
}

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

it("names the workspace and its paper count, and deletes only after confirming", async () => {
  const deletes = mockFetch();
  render(<App />);
  await screen.findByTitle("Papers Analyzed: 3"); // the workspace and its papers have loaded

  let { user, dialog } = await openDeleteDialog();
  expect(dialog).toHaveTextContent("Delete “Climate Research Library”? It holds 3 papers.");
  expect(dialog).toHaveTextContent("cannot be undone");

  await user.click(within(dialog).getByRole("button", { name: "Cancel" }));
  expect(screen.queryByRole("dialog")).not.toBeInTheDocument();
  expect(deletes).toEqual([]); // cancelling deletes nothing

  ({ user, dialog } = await openDeleteDialog());
  await user.click(within(dialog).getByRole("button", { name: "Delete workspace" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  expect(deletes).toEqual(["/workspaces/w1"]);
  // The app moves to the remaining workspace.
  expect(await screen.findAllByText("Second Library")).not.toHaveLength(0);
  expect(screen.queryByText("Climate Research Library")).not.toBeInTheDocument();
});

it("keeps the dialog open and shows the error if deleting fails", async () => {
  mockFetch(500);
  render(<App />);
  await screen.findByTitle("Papers Analyzed: 3"); // the workspace and its papers have loaded
  const { user, dialog } = await openDeleteDialog();
  await user.click(within(dialog).getByRole("button", { name: "Delete workspace" }));
  expect(await within(dialog).findByRole("alert")).toHaveTextContent("Database is locked");
  expect(screen.getAllByText("Climate Research Library").length).toBeGreaterThan(0);
});
