import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "./App";
import { historyFrom } from "./state";
import fx from "./test/fixtures.json";
import type { AskResponse } from "./types";

const asks: { question: string; history?: unknown }[] = [];

beforeEach(() => {
  localStorage.clear();
  asks.length = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? "GET"} ${new URL(url, "http://x").pathname}`;
      const routes: Record<string, () => unknown> = {
        "GET /health": () => fx.health,
        "GET /workspaces": () => fx.workspaces,
        "GET /workspaces/w1/documents": () => fx.documents,
        "GET /workspaces/w1/runs": () => fx.runs,
        "POST /workspaces/w1/ask": () => {
          const body = JSON.parse(init!.body as string);
          asks.push(body);
          // The second question is a follow-up the server rewrote.
          return asks.length === 1
            ? fx.answer
            : { ...fx.answer, question: "Who wrote Urban Green Spaces and Temperature?", typed_question: body.question };
        },
      };
      const h = routes[key];
      return h ? new Response(JSON.stringify(h()), { status: 200 }) : new Response("{}", { status: 404 });
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

it("sends the previous turn with a follow-up and shows the question that was answered", async () => {
  render(<App />);
  await screen.findByTitle("Papers Analyzed: 3");
  await screen.findByText("Model ready");
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Your question"), "How do urban green spaces affect temperature?");
  await user.click(screen.getByRole("button", { name: "Send question" }));
  await waitFor(() => expect(asks).toHaveLength(1));
  expect(asks[0].history).toBeUndefined(); // the first question has no conversation before it

  const box = await screen.findByLabelText("Your question"); // the reading view's follow-up box
  await user.type(box, "Who wrote it?");
  await user.click(screen.getByRole("button", { name: "Send question" }));
  await waitFor(() => expect(asks).toHaveLength(2));
  expect(asks[1].history).toEqual([
    {
      question: "How do urban green spaces affect temperature?",
      answer: expect.stringContaining("Urban green spaces are associated with lower summer temperatures"),
      papers: ["Urban Green Spaces and Temperature", "Climate Change Impacts"],
    },
  ]);
  expect((asks[1].history as { answer: string }[])[0].answer).not.toMatch(/\[\d+\]/); // citation markers removed

  const turn = (await screen.findByText("Who wrote it?")).closest("article")!;
  expect(await within(turn).findByText("“Who wrote Urban Green Spaces and Temperature?”")).toBeInTheDocument();
});

it("leaves out evidence maps and failed questions, and keeps the last three answered turns", () => {
  const a = (q: string) => ({ ...(fx.answer as AskResponse), question: q });
  const turns = [
    { id: 1, question: "q1", answer: a("q1"), error: null },
    { id: 2, question: "q2", answer: null, error: "down" },
    { id: 3, question: "q3", answer: a("q3"), error: null },
    { id: 4, question: "map", answer: null, error: null, map: fx.evidence as never },
    { id: 5, question: "q5", answer: a("q5"), error: null },
    { id: 6, question: "q6", answer: { ...a("q6"), refused: true, refusal_reason: "No match." }, error: null },
  ];
  const h = historyFrom(turns);
  expect(h.map((t) => t.question)).toEqual(["q3", "q5", "q6"]);
  expect(h[2].answer).toBe("(Not answered: No match.)");
});
