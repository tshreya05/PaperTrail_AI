// Screenshot the dashboard at 1536x1024 with a mocked API, then build docs/design/comparison.png
// (mockup on the left, screenshot on the right).  Run after `npm run build`:  npm run screenshot
import { spawn } from "node:child_process";
import { readFileSync, writeFileSync, mkdirSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { chromium } from "@playwright/test";

const here = dirname(fileURLToPath(import.meta.url));
const root = resolve(here, "..", "..");
const fx = JSON.parse(readFileSync(resolve(here, "../src/test/fixtures.json"), "utf8"));
const out = resolve(root, "docs/design");
mkdirSync(out, { recursive: true });

const PORT = 4173;
const server = spawn(process.execPath, [resolve(here, "../node_modules/vite/bin/vite.js"), "preview", "--port", String(PORT), "--strictPort"], {
  cwd: resolve(here, ".."),
  stdio: "ignore",
});
const stop = () => server.kill();
process.on("exit", stop);

async function waitForServer() {
  for (let i = 0; i < 50; i++) {
    try {
      if ((await fetch(`http://localhost:${PORT}/`)).ok) return;
    } catch {}
    await new Promise((r) => setTimeout(r, 200));
  }
  throw new Error("preview server did not start");
}

const pageSvg = `<svg xmlns="http://www.w3.org/2000/svg" width="400" height="520"><rect width="400" height="520" fill="#fff"/>
<rect x="40" y="40" width="200" height="14" fill="#333"/>${Array.from({ length: 22 }, (_, i) => `<rect x="40" y="${80 + i * 18}" width="${i % 5 === 4 ? 180 : 320}" height="7" fill="#bbb"/>`).join("")}</svg>`;

try {
  await waitForServer();
  const browser = await chromium.launch();
  const page = await browser.newPage({ viewport: { width: 1536, height: 1024 } });
  const json = (data) => ({ status: 200, contentType: "application/json", body: JSON.stringify(data) });
  await page.route(/\/(health|workspaces.*|documents\/.*)$/, (route) => {
    const u = new URL(route.request().url());
    const m = route.request().method();
    if (u.port !== String(PORT)) return route.continue();
    const p = u.pathname;
    if (p === "/health") return route.fulfill(json(fx.health));
    if (p === "/workspaces") return route.fulfill(json(fx.workspaces));
    if (p === "/workspaces/w1/documents") return route.fulfill(json(fx.documents));
    if (p === "/workspaces/w1/runs") return route.fulfill(json(fx.runs));
    if (p === "/workspaces/w1/ask" && m === "POST") return route.fulfill(json(fx.answer));
    if (p === "/workspaces/w1/evidence-map" && m === "POST") return route.fulfill(json(fx.evidence));
    if (p.startsWith("/documents/")) return route.fulfill({ status: 200, contentType: "image/svg+xml", body: pageSvg });
    return route.continue();
  });
  await page.goto(`http://localhost:${PORT}/`);
  await page.getByText("Urban Green Spaces and Temperature.pdf").first().waitFor();
  await page.getByLabel("Your question").fill("How do urban green spaces affect temperature?");
  await page.getByRole("button", { name: "Send question" }).click();
  await page.getByRole("button", { name: "[Paper 1, p. 4]" }).waitFor();
  await page.getByRole("button", { name: "Compare findings across papers" }).click();
  await page.getByText("67%").waitFor();
  await page.getByRole("tab", { name: "Answer" }).click();
  await page.getByLabel("Your question").evaluate((el) => el.blur());
  await page.waitForTimeout(500);
  await page.screenshot({ path: resolve(out, "dashboard.png") });

  // Side-by-side: mockup left, screenshot right.
  const mock = readFileSync(resolve(out, "ui-mockup.webp")).toString("base64");
  const shot = readFileSync(resolve(out, "dashboard.png")).toString("base64");
  const cmp = await browser.newPage({ viewport: { width: 3092, height: 1060 } });
  await cmp.setContent(`<body style="margin:0;background:#222;font:600 16px sans-serif;color:#fff">
    <div style="display:flex;gap:20px;padding:10px">
      <div><div style="padding:4px">Design mockup</div><img src="data:image/webp;base64,${mock}" width="1536"></div>
      <div><div style="padding:4px">Implementation</div><img src="data:image/png;base64,${shot}" width="1536"></div>
    </div></body>`);
  await cmp.waitForTimeout(300);
  await cmp.screenshot({ path: resolve(out, "comparison.png"), fullPage: true });
  await browser.close();
  console.log("wrote", resolve(out, "dashboard.png"), "and", resolve(out, "comparison.png"));
} finally {
  stop();
}
writeFileSync;
