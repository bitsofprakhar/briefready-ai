// Production verification: fresh browser session (no login), mobile + desktop responsive UI,
// loading/error handling, on the PUBLIC Railway URL.
// Usage: node scripts/e2e_public_responsive.mjs [baseUrl]
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const { chromium } = require(join(__dirname, ".shotdeps", "node_modules", "playwright-core"));

const baseUrl = process.argv[2] || "https://briefready-ai-production.up.railway.app";
const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
};

const browser = await chromium.launch({
  executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});

// ---------- Mobile, fresh context (no cookies / storage / login) ----------
const mobile = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
const mpage = await mobile.newPage();
const mErrors = [];
mpage.on("pageerror", (e) => mErrors.push(String(e)));
await mpage.goto(baseUrl, { waitUntil: "networkidle", timeout: 90000 });

check("mobile: fresh session loads without login or registration",
  (await mpage.locator("#client-request").count()) === 1 && (await mpage.locator('input[type="password"]').count()) === 0);
check("mobile: no horizontal overflow on input screen",
  await mpage.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1),
  await mpage.evaluate(() => `${document.documentElement.scrollWidth}px vs ${window.innerWidth}px`));
check("mobile: health check passes (no 'AI key not configured' or 'service unreachable' warning)",
  (await mpage.getByText(/AI key is not configured/i).count()) === 0 &&
  (await mpage.getByText(/cannot be reached right now/i).count()) === 0);
await mpage.screenshot({ path: join(__dirname, "..", "docs", "screenshots-production", "mobile-01-request.png"), fullPage: true });

// Error handling: too-short input
await mpage.locator("#client-request").fill("hi");
await mpage.getByTestId("analyze-button").click();
await mpage.waitForTimeout(800);
const shortErr = await mpage.locator('[role="alert"]').count();
check("mobile: short-input validation error shown, input preserved", shortErr > 0 && (await mpage.locator("#client-request").inputValue()) === "hi");

// Real analysis on mobile
await mpage.locator("#client-request").fill(
  "I need a simple website for my yoga studio with a class timetable page, a contact form and a page listing my instructors. No online payments. Budget is Rs 30,000 and launch by 10 May 2026.",
);
const t0 = Date.now();
await mpage.getByTestId("analyze-button").click();
await mpage.waitForSelector('[data-testid="requirement-R1"], [role="alert"]', { timeout: 180000 });
const elapsed = ((Date.now() - t0) / 1000).toFixed(1);
check("mobile: live analysis completes without error", (await mpage.locator('[role="alert"]').count()) === 0, `${elapsed}s`);
if (await mpage.locator('[role="alert"]').count()) {
  console.log("ERROR:", (await mpage.locator('[role="alert"]').first().innerText()).slice(0, 300));
} else {
  check("mobile: analysis workspace shows all three classification sections",
    (await mpage.getByRole("heading", { name: "Confirmed scope" }).count()) === 1 &&
    (await mpage.getByRole("heading", { name: "Needs clarification" }).count()) === 1 &&
    (await mpage.getByRole("heading", { name: "Missing decisions" }).count()) === 1);
  check("mobile: no horizontal overflow on analysis screen",
    await mpage.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1),
    await mpage.evaluate(() => `${document.documentElement.scrollWidth}px vs ${window.innerWidth}px`));
  check("mobile: evidence highlight rendered with real text",
    (await mpage.locator('[data-testid^="evidence-"]').count()) > 0,
    await mpage.locator('[data-testid^="evidence-"]').first().innerText());
  check("mobile: Decision centre present", (await mpage.locator("#decision-centre").count()) === 1);
  await mpage.screenshot({ path: join(__dirname, "..", "docs", "screenshots-production", "mobile-02-analysis.png"), fullPage: true });

  // Brief editor on mobile
  await mpage.getByRole("button", { name: /Open brief editor/i }).first().click();
  await mpage.waitForSelector('[data-testid="brief-preview"]', { timeout: 20000 });
  check("mobile: brief editor opens",
    (await mpage.locator("#brief-title").count()) === 1 && (await mpage.getByTestId("copy-brief").count()) > 0);
  check("mobile: no horizontal overflow on brief editor",
    await mpage.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1),
    await mpage.evaluate(() => `${document.documentElement.scrollWidth}px vs ${window.innerWidth}px`));
  await mpage.screenshot({ path: join(__dirname, "..", "docs", "screenshots-production", "mobile-03-brief.png"), fullPage: true });
}
check("mobile: no uncaught page errors", mErrors.length === 0, mErrors.slice(0, 3).join(" | "));
await mobile.close();

// ---------- Desktop, fresh context ----------
const desktop = await browser.newContext({ viewport: { width: 1440, height: 960 } });
const dpage = await desktop.newPage();
const dErrors = [];
dpage.on("pageerror", (e) => dErrors.push(String(e)));
await dpage.goto(baseUrl, { waitUntil: "networkidle", timeout: 90000 });
check("desktop: fresh session loads without login", (await dpage.locator("#client-request").count()) === 1);
check("desktop: no horizontal overflow on input screen",
  await dpage.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1));
await dpage.screenshot({ path: join(__dirname, "..", "docs", "screenshots-production", "desktop-01-request.png"), fullPage: true });
await dpage.getByRole("button", { name: /Bakery website/i }).click();
await dpage.waitForTimeout(300);
const td0 = Date.now();
await dpage.getByTestId("analyze-button").click();
await dpage.waitForSelector('[data-testid="requirement-R1"], [role="alert"]', { timeout: 180000 });
const dErr = await dpage.locator('[role="alert"]').count();
check("desktop: live analysis completes", dErr === 0, `${((Date.now() - td0) / 1000).toFixed(1)}s`);
if (!dErr) {
  await dpage.screenshot({ path: join(__dirname, "..", "docs", "screenshots-production", "desktop-02-analysis.png"), fullPage: true });
  await dpage.getByRole("button", { name: /Open brief editor/i }).first().click();
  await dpage.waitForSelector('[data-testid="brief-preview"]', { timeout: 20000 });
  await dpage.screenshot({ path: join(__dirname, "..", "docs", "screenshots-production", "desktop-03-brief.png"), fullPage: true });
}
check("desktop: no uncaught page errors", dErrors.length === 0, dErrors.slice(0, 3).join(" | "));
await desktop.close();
await browser.close();

const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
process.exit(failed.length ? 1 : 0);
