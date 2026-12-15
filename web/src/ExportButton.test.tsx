import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, expect, it, vi } from "vitest";
import { ExportButton } from "./components/ExportButton";
import fx from "./test/fixtures.json";
import type { AskResponse } from "./types";

afterEach(() => {
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

it("downloads the answer as papertrail-answer-<slug>.md", async () => {
  const blobs: Blob[] = [];
  // jsdom has no object URLs: stand in for them.
  vi.stubGlobal(
    "URL",
    Object.assign(Object.create(URL), URL, {
      createObjectURL: (b: Blob) => (blobs.push(b), "blob:x"),
      revokeObjectURL: () => {},
    }),
  );
  const names: string[] = [];
  vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
    names.push(this.download);
  });

  render(<ExportButton answer={fx.answer as AskResponse} />);
  await userEvent.setup().click(screen.getByRole("button", { name: "Export answer as Markdown" }));

  expect(names).toEqual(["papertrail-answer-how-do-urban-green-spaces-affect.md"]);
  expect(blobs[0].type).toBe("text/markdown");
  const text = await new Promise<string>((resolve) => {
    const r = new FileReader(); // jsdom's Blob has no .text()
    r.onload = () => resolve(r.result as string);
    r.readAsText(blobs[0]);
  });
  expect(text).toContain("# How do urban green spaces affect temperature?");
  expect(text).toContain("[Urban Green Spaces and Temperature, p. 4]");
  expect(text).toContain("## Sources");
});
