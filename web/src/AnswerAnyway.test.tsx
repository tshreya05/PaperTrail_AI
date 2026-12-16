import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "./App";
import fx from "./test/fixtures.json";
import type { AskResponse } from "./types";

const base = fx.answer as AskResponse;
const thresholdRefusal: AskResponse = {
  ...base,
  refused: true,
  refusal_reason: "I couldn't find anything relevant to this question in the papers in this workspace.",
  final_answer: "I couldn't find anything relevant to this question in the papers in this workspace.",
  citations: [],
  claims: [],
  verification: null,
  top_score: 0.55,
};
const forcedAnswer: AskResponse = {
  ...base,
  low_confidence: true,
  low_confidence_reason: "best passage scored 0.550, below the threshold 0.61",
};
const modelRefusal: AskResponse = {
  ...thresholdRefusal,
  refusal_reason: "The retrieved passages don't contain an answer to this question.",
  final_answer: "The retrieved passages don't contain an answer to this question.",
};

/** Answers /ask with `reply(body)`; records every request body. */
function mockFetch(reply: (body: Record<string, unknown>) => AskResponse) {
  const bodies: Record<string, unknown>[] = [];
  const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? "GET"} ${new URL(url, "http://x").pathname}`;
      if (key === "POST /workspaces/w1/ask") {
        const body = JSON.parse(init!.body as string);
        bodies.push(body);
        return json({ ...reply(body), question: body.question }); // the API echoes the question asked
      }
      if (key === "GET /health") return json(fx.health);
      if (key === "GET /workspaces") return json(fx.workspaces);
      if (key === "GET /workspaces/w1/documents") return json(fx.documents);
      if (key === "GET /workspaces/w1/runs") return json(fx.runs);
      return json({ detail: "not found" }, 404);
    }),
  );
  return bodies;
}

async function ask(text = "Do parks cool cities?") {
  render(<App />);
  await screen.findByText("Model ready");
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Your question"), text);
  await user.click(screen.getByRole("button", { name: "Send question" }));
  return user;
}

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

it("re-asks with force=true from a threshold refusal and shows a low-confidence banner", async () => {
  const bodies = mockFetch((b) => (b.force ? forcedAnswer : thresholdRefusal));
  const user = await ask();
  const button = (await screen.findAllByRole("button", { name: "Answer anyway" }))[0];
  expect(screen.queryByText(/Low confidence/)).not.toBeInTheDocument();

  await user.click(button);
  await waitFor(() => expect(bodies).toHaveLength(2));
  const id = { request_id: expect.any(String) }; // every question can be stopped
  expect(bodies[0]).toEqual({ question: "Do parks cool cities?", verify: true, policy: "flag", ...id }); // default request unchanged
  expect(bodies[1]).toEqual({ question: "Do parks cool cities?", verify: true, policy: "flag", force: true, ...id });

  const banners = await screen.findAllByRole("alert");
  const low = banners.find((b) => b.textContent?.includes("Low confidence"));
  expect(low).toHaveTextContent("Low confidence: answered anyway.");
  expect(low).toHaveTextContent("best passage scored 0.550, below the threshold 0.61");
  expect(screen.getAllByRole("button", { name: "[Paper 1, p. 4]" }).length).toBeGreaterThan(0); // the answer itself
});

it("offers no button for a model refusal", async () => {
  mockFetch(() => modelRefusal);
  await ask();
  expect((await screen.findAllByText("The passages found don't answer this")).length).toBeGreaterThan(0);
  expect(screen.queryByRole("button", { name: "Answer anyway" })).not.toBeInTheDocument();
});

it("offers no button when nothing was retrieved at all", async () => {
  mockFetch(() => ({ ...thresholdRefusal, top_score: null }));
  await ask();
  expect((await screen.findAllByText("No relevant passage found in this workspace")).length).toBeGreaterThan(0);
  expect(screen.queryByRole("button", { name: "Answer anyway" })).not.toBeInTheDocument();
});

it("shows no low-confidence banner on a normal answer", async () => {
  mockFetch(() => base);
  await ask();
  expect((await screen.findAllByRole("button", { name: "[Paper 1, p. 4]" })).length).toBeGreaterThan(0);
  expect(screen.queryByText(/Low confidence/)).not.toBeInTheDocument();
});
