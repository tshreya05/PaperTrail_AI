import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "./App";
import fx from "./test/fixtures.json";

const calls: { key: string; body: { question?: string; request_id?: string } | undefined }[] = [];

/** /ask answers the first question at once and holds the next until aborted (as a slow model would). */
beforeEach(() => {
  localStorage.clear();
  calls.length = 0;
  let asks = 0;
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? "GET"} ${new URL(url, "http://x").pathname}`;
      const body = init?.body ? JSON.parse(init.body as string) : undefined;
      calls.push({ key, body });
      const ok = (d: unknown) => new Response(JSON.stringify(d), { status: 200 });
      if (key === "GET /health") return ok(fx.health);
      if (key === "GET /workspaces") return ok(fx.workspaces);
      if (key === "GET /workspaces/w1/documents") return ok(fx.documents);
      if (key === "GET /workspaces/w1/runs") return ok(fx.runs);
      if (key.startsWith("POST /requests/")) return ok({ running: true });
      if (key === "POST /workspaces/w1/ask" || key === "POST /workspaces/w1/evidence-map") {
        if (key.endsWith("/ask") && asks++ === 0) return ok(fx.answer);
        return new Promise<Response>((_, reject) =>
          init!.signal!.addEventListener("abort", () => reject(new DOMException("Aborted", "AbortError"))),
        );
      }
      return new Response("{}", { status: 404 });
    }),
  );
});
afterEach(() => vi.unstubAllGlobals());

async function start() {
  render(<App />);
  await screen.findByTitle("Papers Analyzed: 3");
  await screen.findByText("Model ready");
  return userEvent.setup();
}

it("stops a question from the dashboard: cancelled on the server, back in the box to edit, no error", async () => {
  const user = await start();
  await user.click(screen.getByRole("button", { name: "Send question" })); // empty: nothing happens
  const answered = await (async () => {
    await user.type(screen.getByLabelText("Your question"), "First question");
    await user.click(screen.getByRole("button", { name: "Send question" }));
    return screen.findAllByText("Urban Green Spaces and Temperature");
  })();
  expect(answered.length).toBeGreaterThan(0);

  const box = screen.getByLabelText("Your question");
  await user.type(box, "Typo questoin");
  await user.click(screen.getByRole("button", { name: "Send question" }));
  await user.click(await screen.findByRole("button", { name: "Stop" }));

  const ask = calls.filter((c) => c.key === "POST /workspaces/w1/ask")[1];
  await waitFor(() => expect(calls.some((c) => c.key === `POST /requests/${ask.body!.request_id}/cancel`)).toBe(true));
  expect(await screen.findByDisplayValue("Typo questoin")).toBeInTheDocument(); // ready to edit
  expect(screen.queryByText("Typo questoin", { selector: "p" })).not.toBeInTheDocument(); // left the conversation
  expect(screen.queryByRole("alert")).not.toBeInTheDocument(); // a stop is not an error
  expect(screen.getByRole("button", { name: "Send question" })).toBeInTheDocument();
  expect(screen.getByText("First question")).toBeInTheDocument(); // the earlier answer stays
});

it("stops the only question and returns to the Ask box with it", async () => {
  const user = await start();
  await user.type(screen.getByLabelText("Your question"), "First question");
  await user.click(screen.getByRole("button", { name: "Send question" }));
  await screen.findAllByText("Urban Green Spaces and Temperature");
  await user.click(screen.getByRole("button", { name: /New chat/ }));

  await user.type(screen.getByLabelText("Your question"), "Wrong question");
  await user.click(screen.getByRole("button", { name: "Send question" }));
  await user.click(await screen.findByRole("button", { name: "Stop" }));
  expect(await screen.findByRole("heading", { name: /Ask a Question/ })).toBeInTheDocument(); // the dashboard's Ask box
  expect(screen.getByLabelText("Your question")).toHaveValue("Wrong question");
});

it("stops an evidence map", async () => {
  const user = await start();
  await user.type(screen.getByLabelText("Your question"), "Do parks cool cities?");
  await user.click(screen.getByRole("button", { name: "Compare findings across papers" }));
  await user.click(await screen.findByRole("button", { name: "Stop" }));
  await waitFor(() => expect(calls.some((c) => c.key.startsWith("POST /requests/"))).toBe(true));
  expect(await screen.findByRole("button", { name: "Send question" })).toBeInTheDocument();
  expect(screen.queryByRole("alert")).not.toBeInTheDocument();
});
