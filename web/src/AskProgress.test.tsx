import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "./App";
import fx from "./test/fixtures.json";

type StreamCtl = { send: (event: string, data: unknown) => void; close: () => void };

/** /ask-stream answers with an SSE body the test pushes events into; /ask is counted to check the fallback. */
function mockFetch(streamMode: "sse" | "missing") {
  const ctl = {} as StreamCtl;
  const calls = { ask: 0, stream: 0 };
  const enc = new TextEncoder();
  const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? "GET"} ${new URL(url, "http://x").pathname}`;
      if (key === "POST /workspaces/w1/ask-stream") {
        calls.stream++;
        if (streamMode === "missing") return json({ detail: "Not Found" }, 404);
        const body = new ReadableStream<Uint8Array>({
          start(c) {
            ctl.send = (event, data) => c.enqueue(enc.encode(`event: ${event}\ndata: ${JSON.stringify(data)}\n\n`));
            ctl.close = () => c.close();
          },
        });
        return new Response(body, { status: 200, headers: { "Content-Type": "text/event-stream" } });
      }
      if (key === "POST /workspaces/w1/ask") return (calls.ask++, json(fx.answer));
      if (key === "GET /health") return json(fx.health);
      if (key === "GET /workspaces") return json(fx.workspaces);
      if (key === "GET /workspaces/w1/documents") return json(fx.documents);
      if (key === "GET /workspaces/w1/runs") return json(fx.runs);
      return json({ detail: "not found" }, 404);
    }),
  );
  return { ctl, calls };
}

async function ask() {
  render(<App />);
  await screen.findByText("Model ready");
  const user = userEvent.setup();
  await user.type(screen.getByLabelText("Your question"), "How do urban green spaces affect temperature?");
  await user.click(screen.getByRole("button", { name: "Send question" }));
}

const stageText = () => screen.getAllByTestId("ask-stage").map((e) => e.textContent);

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

it("shows each streamed stage with elapsed time, then the answer", async () => {
  const { ctl, calls } = mockFetch("sse");
  await ask();
  expect(await screen.findAllByText(/Working on your answer · \d+s/)).not.toHaveLength(0);

  ctl.send("stage", { stage: "searching" });
  await waitFor(() => expect(stageText()).toContain("Now: Searching papers"));

  ctl.send("stage", { stage: "writing" });
  await waitFor(() => expect(stageText()).toContain("Now: Writing answer"));
  const current = screen.getAllByRole("listitem").filter((li) => li.getAttribute("aria-current") === "step");
  expect(current.map((li) => li.textContent)).toContain("Writing answer →");
  expect(screen.getAllByRole("listitem").map((li) => li.textContent)).toContain("✓ Searching papers →");

  ctl.send("stage", { stage: "checking" });
  await waitFor(() => expect(stageText()).toContain("Now: Checking claims"));

  ctl.send("stage", { stage: "done" });
  ctl.send("result", fx.answer);
  ctl.close();
  expect(await screen.findByRole("button", { name: "[Paper 1, p. 4]" })).toBeInTheDocument();
  expect(screen.queryByTestId("ask-stage")).not.toBeInTheDocument();
  expect(calls).toEqual({ ask: 0, stream: 1 });
});

it("shows Refused when retrieval refuses", async () => {
  const { ctl } = mockFetch("sse");
  await ask();
  await screen.findAllByText(/Working on your answer/);
  ctl.send("stage", { stage: "searching" });
  ctl.send("stage", { stage: "refused" });
  await waitFor(() => expect(stageText()).toContain("Now: Refused"));
  expect(screen.queryByText(/Writing answer/)).not.toBeInTheDocument();
  ctl.send("result", { ...fx.answer, refused: true, refusal_reason: "I couldn't find anything relevant to this question in the papers in this workspace.", citations: [], claims: [] });
  ctl.close();
  expect(await screen.findAllByText("No relevant passage found in this workspace")).not.toHaveLength(0);
});

it("falls back to /ask when streaming is unavailable", async () => {
  const { calls } = mockFetch("missing");
  await ask();
  expect(await screen.findByRole("button", { name: "[Paper 1, p. 4]" })).toBeInTheDocument();
  expect(calls).toEqual({ ask: 1, stream: 1 });
});

it("falls back to /ask when the stream ends without a result", async () => {
  const { ctl, calls } = mockFetch("sse");
  await ask();
  await screen.findAllByText(/Working on your answer/);
  ctl.send("stage", { stage: "searching" });
  ctl.close();
  expect(await screen.findByRole("button", { name: "[Paper 1, p. 4]" })).toBeInTheDocument();
  expect(calls).toEqual({ ask: 1, stream: 1 });
});

it("shows a server error from the stream without re-running /ask", async () => {
  const { ctl, calls } = mockFetch("sse");
  await ask();
  await screen.findAllByText(/Working on your answer/);
  ctl.send("stage", { stage: "writing" });
  ctl.send("error", { status: 503, detail: "Ollama is not running" });
  ctl.close();
  expect((await screen.findAllByText("Ollama is not running")).length).toBeGreaterThan(0);
  expect(calls.ask).toBe(0);
});
