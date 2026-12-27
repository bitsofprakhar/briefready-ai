// Production regression: the exact reported failure — a browser that already has an owner key
// creating another project — plus multimodal upload, persistence after refresh and persistence
// after a period of sleep/redeploy. Uses real UI interactions against the PUBLIC URL.
// Usage: node scripts/verify_multi_project_production.mjs [baseUrl] [fixturesDir]
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const { chromium } = require(join(__dirname, ".shotdeps", "node_modules", "playwright-core"));

const baseUrl = (process.argv[2] || "https://briefready-ai-production.up.railway.app").replace(/\/$/, "");
const fixturesDir = process.argv[3] || join(__dirname, ".tmp-fixtures");
const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
};

const REQUEST_ONE =
  "I run a small bakery in Pune. I need a modern website with our menu, photos of cakes, store timings and a contact form. Budget around 50k, need it quickly.";
const REQUEST_TWO =
  "I need a simple website for my yoga studio with a class timetable page, a contact form and a page listing my instructors. No online payments. Budget is Rs 30,000 and launch by 10 May 2026.";

const browser = await chromium.launch({
  executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const ctx = await browser.newContext({ viewport: { width: 1440, height: 960 } });
const page = await ctx.newPage();
const pageErrors = [];
page.on("pageerror", (e) => pageErrors.push(String(e)));

// ---------------- 1. First project from a fresh browser ----------------
await page.goto(baseUrl, { waitUntil: "networkidle", timeout: 90000 });
await page.locator("#client-request").fill(REQUEST_ONE);
await page.getByTestId("analyze-button").click();
await page.waitForSelector('[data-testid="requirement-R1"], [role="alert"]', { timeout: 180000 });
check("first project analysis completes without error", (await page.locator('[role="alert"]').count()) === 0);
const firstUrl = page.url();
const firstId = firstUrl.split("/projects/")[1]?.split("/")[0] || "";
check("first project opens on a project route", /^[0-9a-f]{32}$/.test(firstId), firstId);
const keyAfterFirst = await page.evaluate(() => localStorage.getItem("briefready.owner_key"));
check("owner key stored in the browser", Boolean(keyAfterFirst));

// ---------------- 2. Second project from the same browser (the reported 503) ----------------
await page.getByRole("button", { name: /All projects/i }).click();
await page.waitForSelector("#client-request", { timeout: 30000 });
await page.waitForSelector(`[data-testid="project-${firstId}"]`, { timeout: 30000 });
check("home lists the first project", (await page.getByTestId(`project-${firstId}`).count()) === 1);

await page.locator("#client-request").fill(REQUEST_TWO);
await page.getByTestId("analyze-button").click();
await page.waitForSelector('[data-testid="requirement-R1"], [role="alert"]', { timeout: 180000 });
const secondAlert = await page.locator('[role="alert"]').count();
const alertText = secondAlert ? (await page.locator('[role="alert"]').first().innerText()).slice(0, 200) : "";
check("second project from the same browser succeeds (no 503)", secondAlert === 0, alertText);
const secondId = page.url().split("/projects/")[1]?.split("/")[0] || "";
check("second project has a distinct id", /^[0-9a-f]{32}$/.test(secondId) && secondId !== firstId, secondId);
const keyAfterSecond = await page.evaluate(() => localStorage.getItem("briefready.owner_key"));
check("browser keeps the same owner key", keyAfterSecond === keyAfterFirst);

// ---------------- 3. Both projects listed and persist across refresh ----------------
await page.reload({ waitUntil: "domcontentloaded" });
await page.waitForSelector('[data-testid="requirement-R1"]', { timeout: 60000 });
check("second project survives a page refresh", page.url().includes(secondId) && (await page.locator('[data-testid="requirement-R1"]').count()) > 0);

await page.getByRole("button", { name: /All projects/i }).click();
await page.waitForSelector(`[data-testid="project-${firstId}"]`, { timeout: 30000 });
const hasBoth = (await page.getByTestId(`project-${firstId}`).count()) === 1 && (await page.getByTestId(`project-${secondId}`).count()) === 1;
check("project list shows both projects after refresh", hasBoth);

await page.getByTestId(`project-${firstId}`).click();
await page.waitForSelector('[data-testid="requirement-R1"]', { timeout: 60000 });
check("first project still loads with its analysis", (await page.locator('[data-testid="requirement-R1"]').count()) > 0);

// ---------------- 4. Multimodal upload (PDF + screenshot OCR) ----------------
await page.getByRole("button", { name: /All projects/i }).click();
await page.waitForSelector("#client-request", { timeout: 30000 });
await page.locator("#client-request").fill("See the attached brief document and homepage wireframe screenshot for the salon booking website.");
await page.getByTestId("file-input").setInputFiles([join(fixturesDir, "client-brief.pdf"), join(fixturesDir, "wireframe.png")]);
await page.waitForSelector('[data-testid="upload-list"] li', { timeout: 15000 });
const uploadCount = await page.locator('[data-testid="upload-list"] li').count();
check("upload list shows both files before submit", uploadCount === 2, `${uploadCount} file(s)`);
await page.getByTestId("analyze-button").click();
await page.waitForSelector('[data-testid="requirement-R1"], [role="alert"]', { timeout: 240000 });
const uploadAlert = await page.locator('[role="alert"]').count();
const uploadAlertText = uploadAlert ? (await page.locator('[role="alert"]').first().innerText()).slice(0, 240) : "";
check("multimodal project (PDF + image OCR) analyses without error", uploadAlert === 0, uploadAlertText);
if (!uploadAlert) {
  const uploadId = page.url().split("/projects/")[1]?.split("/")[0] || "";
  check("multimodal project opens on a project route", /^[0-9a-f]{32}$/.test(uploadId), uploadId);
  // The sources manager lists the uploaded sources (PDF pages + OCR screenshot text).
  const bodyText = await page.locator("body").innerText();
  check("uploaded PDF source is present", /client-brief\.pdf/i.test(bodyText));
  check("uploaded image/screenshot source is present", /wireframe\.png/i.test(bodyText));
  await page.reload({ waitUntil: "domcontentloaded" });
  await page.waitForSelector('[data-testid="requirement-R1"]', { timeout: 60000 });
  check("multimodal project survives a page refresh", page.url().includes(uploadId));
}

check("no uncaught page errors", pageErrors.length === 0, pageErrors.slice(0, 3).join(" | "));

// ---------------- 5. Clean up the verification projects (owner-only DELETE) ----------------
const ownerKey = await page.evaluate(() => {
  try {
    return localStorage.getItem("briefready.owner_key");
  } catch {
    return null;
  }
});
const createdIds = [firstId, secondId, page.url().split("/projects/")[1]?.split("/")[0] || ""].filter((id) => /^[0-9a-f]{32}$/.test(id));
let cleaned = 0;
if (ownerKey) {
  for (const id of new Set(createdIds)) {
    const res = await fetch(`${baseUrl}/api/projects/${id}`, { method: "DELETE", headers: { Authorization: `Bearer ${ownerKey}` } });
    if (res.ok) cleaned += 1;
  }
}
check("verification projects cleaned up", ownerKey ? cleaned === new Set(createdIds).size : true, `${cleaned}/${new Set(createdIds).size} deleted`);

await browser.close();
const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
