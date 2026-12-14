import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "./App";
import fx from "./test/fixtures.json";

const SCANNED =
  "This PDF has no text layer (it looks scanned). PaperTrail needs text-based PDFs; OCR is not supported.";

function mockFetch(upload: () => Response) {
  const json = (data: unknown) => new Response(JSON.stringify(data), { status: 200 });
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const path = new URL(url, "http://x").pathname;
      const key = `${init?.method ?? "GET"} ${path}`;
      if (key === "POST /workspaces/w1/documents") return upload();
      if (key === "GET /health") return json(fx.health);
      if (key === "GET /workspaces") return json(fx.workspaces);
      if (key === "GET /workspaces/w1/documents") return json(fx.documents);
      if (key === "GET /workspaces/w1/runs") return json(fx.runs);
      return new Response(JSON.stringify({ detail: "not found" }), { status: 404 });
    }),
  );
}

async function uploadFile(name: string) {
  render(<App />);
  await screen.findByText("Model ready");
  const user = userEvent.setup();
  await user.click(screen.getByRole("button", { name: "Upload Papers" }));
  const dialog = screen.getByRole("dialog", { name: "Upload papers" });
  const file = new File(["%PDF-1.7 fake"], name, { type: "application/pdf" });
  await user.upload(within(dialog).getByLabelText("Choose PDF files"), file);
  return dialog;
}

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

it("shows the scanned-PDF message from the API instead of a generic error", async () => {
  mockFetch(() => new Response(JSON.stringify({ detail: SCANNED }), { status: 422 }));
  const dialog = await uploadFile("scan.pdf");
  const alert = await within(dialog).findByRole("alert");
  expect(alert).toHaveTextContent("Scanned PDF, not uploaded");
  expect(alert).toHaveTextContent(SCANNED);
  expect(within(dialog).queryByText("Added")).not.toBeInTheDocument();
});

it("shows other upload errors as plain error text", async () => {
  mockFetch(() => new Response(JSON.stringify({ detail: "The file is larger than 50 MB." }), { status: 422 }));
  const dialog = await uploadFile("big.pdf");
  expect(await within(dialog).findByText("The file is larger than 50 MB.")).toBeInTheDocument();
  expect(within(dialog).queryByText("Scanned PDF, not uploaded")).not.toBeInTheDocument();
});
