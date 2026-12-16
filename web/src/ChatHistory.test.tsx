import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "./App";
import { chatTime } from "./pages/Pages";
import fx from "./test/fixtures.json";

type Call = { key: string; body: { question?: string; kind?: string; data?: { question?: string } } | undefined };
const calls: Call[] = [];
let chats: { id: string; workspace_id: string; title: string; created_at: string; updated_at: string; n_turns: number }[];

beforeEach(() => {
  localStorage.clear();
  calls.length = 0;
  chats = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? "GET"} ${new URL(url, "http://x").pathname}`;
      const body = init?.body ? JSON.parse(init.body as string) : undefined;
      calls.push({ key, body });
      const ok = (data: unknown, status = 200) => new Response(status === 204 ? null : JSON.stringify(data), { status });
      if (key === "GET /health") return ok(fx.health);
      if (key === "GET /workspaces") return ok(fx.workspaces);
      if (key === "GET /workspaces/w1/documents") return ok(fx.documents);
      if (key === "GET /workspaces/w1/runs") return ok(fx.runs);
      if (key === "POST /workspaces/w1/ask") return ok({ ...fx.answer, question: body.question });
      if (key === "GET /workspaces/w1/conversations") return ok(chats);
      if (key === "POST /workspaces/w1/conversations") {
        const c = { id: "c1", workspace_id: "w1", title: body.question, created_at: "2026-12-16T10:00:00Z", updated_at: "2026-12-16T10:00:00Z", n_turns: 1 };
        chats = [c];
        return ok(c, 201);
      }
      if (key === "POST /conversations/c1/turns") {
        chats = [{ ...chats[0], n_turns: chats[0].n_turns + 1 }];
        return ok({ ok: true }, 201);
      }
      if (key === "GET /conversations/old") {
        return ok({
          id: "old", workspace_id: "w1", title: "Earlier question", created_at: "", updated_at: "", n_turns: 1,
          turns: [{ question: "Earlier question", kind: "answer", data: { ...fx.answer, question: "Earlier question" }, created_at: "" }],
        });
      }
      if (key === "DELETE /conversations/old") return ok(null, 204);
      return ok({ detail: "not found" }, 404);
    }),
  );
});
afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

async function start() {
  render(<App />);
  await screen.findByTitle("Papers Analyzed: 3");
  await screen.findByText("Model ready");
  return userEvent.setup();
}

async function ask(user: ReturnType<typeof userEvent.setup>, q: string) {
  await user.type(await screen.findByLabelText("Your question"), q);
  await user.click(screen.getByRole("button", { name: "Send question" }));
}

it("saves each answered question: the first starts a chat, the next ones join it", async () => {
  const user = await start();
  await ask(user, "Do parks cool cities?");
  await waitFor(() => expect(calls.some((c) => c.key === "POST /workspaces/w1/conversations")).toBe(true));
  const created = calls.find((c) => c.key === "POST /workspaces/w1/conversations")!;
  expect(created.body).toMatchObject({ question: "Do parks cool cities?", kind: "answer", data: { question: "Do parks cool cities?" } });

  await ask(user, "Why?");
  await waitFor(() => expect(calls.some((c) => c.key === "POST /conversations/c1/turns")).toBe(true));
  expect(calls.find((c) => c.key === "POST /conversations/c1/turns")!.body).toMatchObject({ question: "Why?", kind: "answer" });

  // "New chat" starts over: the next question starts another saved chat.
  await user.click(screen.getByRole("button", { name: /New chat/ }));
  expect(screen.queryByText("Do parks cool cities?")).not.toBeInTheDocument();
  await ask(user, "What is a heat island?");
  await waitFor(() => expect(calls.filter((c) => c.key === "POST /workspaces/w1/conversations")).toHaveLength(2));
});

it("lists saved chats, reopens one in the reading view, and deletes one after confirming", async () => {
  chats = [{ id: "old", workspace_id: "w1", title: "Earlier question", created_at: "2026-12-15T09:00:00Z", updated_at: "2026-12-15T09:00:00Z", n_turns: 1 }];
  const user = await start();
  await user.click(screen.getByRole("button", { name: "History" }));
  const list = await screen.findByRole("list", { name: "Saved chats" });
  expect(within(list).getByText("Earlier question")).toBeInTheDocument();
  expect(within(list).getByText(/1 question ·/)).toBeInTheDocument();

  await user.click(within(list).getByText("Earlier question"));
  expect(await screen.findByText("Reading mode · Climate Research Library")).toBeInTheDocument();
  const turn = screen.getByText("Earlier question").closest("article")!;
  expect(within(turn).getAllByText(/Urban green spaces/).length).toBeGreaterThan(0); // the saved answer, not asked again
  expect(calls.some((c) => c.key === "POST /workspaces/w1/ask")).toBe(false);

  await user.click(screen.getByRole("button", { name: "Chat history" })); // the reading view's own button
  vi.spyOn(window, "confirm").mockReturnValue(true);
  await user.click(await screen.findByRole("button", { name: "Delete chat Earlier question" }));
  await waitFor(() => expect(calls.some((c) => c.key === "DELETE /conversations/old")).toBe(true));
});

it("formats when a chat was last used", () => {
  const now = new Date(2026, 11, 16, 15, 0);
  expect(chatTime(new Date(2026, 11, 16, 9, 5).toISOString(), now)).toMatch(/^Today /);
  expect(chatTime(new Date(2026, 11, 15, 9, 5).toISOString(), now)).toMatch(/^Yesterday /);
  expect(chatTime(new Date(2026, 10, 2).toISOString(), now)).toMatch(/2026/);
});
