// Screenshot capture using the system Chrome through playwright-core.
// Usage: node scripts/capture.mjs <baseUrl> <outDir> [mode]
//   mode "input" -> captures Screen 1 only
//   mode "full"  -> drives the full flow (needs a working backend, or the mock API server on :8000)
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
import { join, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const { chromium } = require(join(__dirname, ".shotdeps", "node_modules", "playwright-core"));

const baseUrl = process.argv[2] || "http://localhost:5173";
const outDir = process.argv[3] || "docs/screenshots";
const mode = process.argv[4] || "input";
mkdirSync(outDir, { recursive: true });

const browser = await chromium.launch({
  executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const ctx = await browser.newContext({ viewport: { width: 1440, height: 960 }, deviceScaleFactor: 1 });
const page = await ctx.newPage();
const errors = [];
page.on("pageerror", (e) => errors.push(String(e)));
page.on("console", (m) => {
  if (m.type() === "error") errors.push(m.text());
});

await page.goto(baseUrl, { waitUntil: "networkidle" });
await page.waitForTimeout(800);
await page.screenshot({ path: join(outDir, "01-request-workspace.png") });
console.log("saved 01-request-workspace.png");

if (mode === "full") {
  await page.getByRole("button", { name: /Bakery website/i }).click();
  await page.waitForTimeout(400);
  await page.screenshot({ path: join(outDir, "02-request-workspace-filled.png") });
  console.log("saved 02-request-workspace-filled.png");

  await page.getByTestId("analyze-button").click();

  // Wait until the workspace or an error state appears
  await page.waitForSelector('[data-testid="requirement-R1"], [role="alert"]', { timeout: 90000 });
  await page.waitForTimeout(900);
  await page.screenshot({ path: join(outDir, "04-analysis-workspace.png"), fullPage: true });
  console.log("saved 04-analysis-workspace.png");

  if (await page.locator('[data-testid="requirement-R1"]').count()) {
    await page.locator('[data-testid="requirement-R1"] button').first().click();
    await page.waitForTimeout(600);
    await page.screenshot({ path: join(outDir, "05-evidence-linked.png") });
    console.log("saved 05-evidence-linked.png");

    const why = page.locator('[data-testid="requirement-R1"] button', { hasText: /Why this classification/i }).first();
    if (await why.count()) {
      await why.click();
      await page.waitForTimeout(500);
      await page.screenshot({ path: join(outDir, "06-classification-details.png") });
      console.log("saved 06-classification-details.png");
    }

    await page.locator("#decision-centre").scrollIntoViewIfNeeded();
    await page.waitForTimeout(500);
    await page.screenshot({ path: join(outDir, "07-decision-centre.png") });
    console.log("saved 07-decision-centre.png");

    await page.getByRole("button", { name: /Open brief editor/i }).first().click();
    await page.waitForTimeout(1400);
    await page.screenshot({ path: join(outDir, "08-brief-editor.png") });
    console.log("saved 08-brief-editor.png");
  }
}

if (errors.length) {
  console.log("CONSOLE ERRORS:", errors.slice(0, 8).join(" | "));
}
await browser.close();
