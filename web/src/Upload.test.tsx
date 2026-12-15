import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import App from "./App";
import fx from "./test/fixtures.json";

const SCANNED =
  "This PDF has no text layer (it looks scanned). PaperTrail needs text-based PDFs; OCR is not supported.";

/** The upload endpoint answers with `upload()`; everything else serves the fixture workspace. */
function mockFetch(upload: () => Response) {
  const json = (d: unknown, status = 200) => new Response(JSON.stringify(d), { status });
  const calls = { upload: 0 };
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const key = `${init?.method ?? "GET"} ${new URL(url, "http://x").pathname}`;
      if (key === "POST /workspaces/w1/documents") return (calls.upload++, upload());
      if (key === "GET /health") return json(fx.health);
      if (key === "GET /workspaces") return json(fx.workspaces);
      if (key === "GET /workspaces/w1/documents") return json(fx.documents);
      if (key === "GET /workspaces/w1/runs") return json(fx.runs);
      return json({ detail: "not found" }, 404);
    }),
  );
  return calls;
}

async function uploadFile(name: string, type = "application/pdf") {
  render(<App />);
  await screen.findByText("Model ready");
  const user = userEvent.setup({ applyAccept: false });
  await user.click(screen.getByRole("button", { name: "Upload Papers" }));
  const dialog = screen.getByRole("dialog", { name: "Upload papers" });
  await user.upload(within(dialog).getByLabelText("Choose PDF files"), new File(["%PDF-1.7 fake"], name, { type }));
  return dialog;
}

beforeEach(() => localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

it("shows the API's 413 message for a file over the size limit", async () => {
  mockFetch(() => new Response(JSON.stringify({ detail: "This file is larger than the 50 MB upload limit." }), { status: 413 }));
  const dialog = await uploadFile("huge.pdf");
  expect(await within(dialog).findByRole("alert")).toHaveTextContent("This file is larger than the 50 MB upload limit.");
  expect(within(dialog).queryByText("Added")).not.toBeInTheDocument();
});

it("shows the API's 415 message for a .pdf that is not a PDF", async () => {
  mockFetch(() => new Response(JSON.stringify({ detail: "Only PDF files are supported." }), { status: 415 }));
  const dialog = await uploadFile("fake.pdf");
  expect(await within(dialog).findByRole("alert")).toHaveTextContent("Only PDF files are supported.");
});

it("rejects a non-PDF file name in the browser with the same message, without uploading", async () => {
  const calls = mockFetch(() => new Response("{}", { status: 201 }));
  const dialog = await uploadFile("notes.txt", "text/plain");
  expect(await within(dialog).findByRole("alert")).toHaveTextContent("Only PDF files are supported.");
  expect(calls.upload).toBe(0);
});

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
