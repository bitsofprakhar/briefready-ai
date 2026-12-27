// UX audit screenshots (before/after). Uses the real local server (or any baseUrl).
// Usage: node scripts/ux_shots.mjs <baseUrl> <outDir>
import { createRequire } from "node:module";
import { mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const { chromium } = require(join(__dirname, ".shotdeps", "node_modules", "playwright-core"));

const baseUrl = (process.argv[2] || "http://127.0.0.1:8021").replace(/\/$/, "");
const outDir = process.argv[3] || join(__dirname, "..", "docs", "screenshots-ux-audit", "before");
mkdirSync(outDir, { recursive: true });

const SAMPLE = "Bakery website";
const browser = await chromium.launch({ executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe", headless: true });

async function shot(page, name, opts = {}) {
  await page.waitForTimeout(500);
  await page.screenshot({ path: join(outDir, name), fullPage: opts.fullPage !== false });
  console.log("saved", name);
}

// 1. Home at three widths
for (const [w, h, label] of [[1440, 960, "desktop"], [768, 1024, "tablet"], [390, 844, "mobile"]]) {
  const ctx = await browser.newContext({ viewport: { width: w, height: h }, isMobile: w < 500, hasTouch: w < 500 });
  const page = await ctx.newPage();
  await page.goto(baseUrl, { waitUntil: "domcontentloaded" });
  await page.waitForSelector("#client-request", { timeout: 30000 });
  await shot(page, `home-${label}.png`);
  await ctx.close();
}

// 2. Project workspace + brief + client page (desktop)
const ctx = await browser.newContext({ viewport: { width: 1440, height: 960 }, permissions: ["clipboard-read", "clipboard-write"] });
const page = await ctx.newPage();
await page.goto(baseUrl, { waitUntil: "domcontentloaded" });
await page.waitForSelector("#client-request", { timeout: 30000 });
await page.getByRole("button", { name: /Bakery website/i }).click();
await page.waitForTimeout(300);
await shot(page, "home-desktop-filled.png", { fullPage: false });
await page.getByTestId("analyze-button").click();
await page.waitForSelector('[data-testid="requirement-R1"], [role="alert"]', { timeout: 180000 });
await page.waitForTimeout(1200);
await shot(page, "workspace-desktop.png");
await shot(page, "workspace-desktop-viewport.png", { fullPage: false });

// expand a requirement's details
const detailsBtn = page.locator('[data-testid="requirement-R1"] button', { hasText: /Why this classification|details/i }).first();
if (await detailsBtn.count()) {
  await detailsBtn.click();
  await page.waitForTimeout(400);
  await shot(page, "workspace-desktop-details.png", { fullPage: false });
}

// share with client
const share = page.getByTestId("share-with-client");
if (await share.count()) {
  await page.locator("#decision-centre").scrollIntoViewIfNeeded();
  await page.waitForTimeout(300);
  await shot(page, "workspace-desktop-decision-centre.png", { fullPage: false });
  await share.click();
  await page.waitForSelector('[data-testid="created-link"]', { timeout: 15000 });
  await page.waitForTimeout(800);
  await shot(page, "workspace-desktop-share-panel.png", { fullPage: false });
  const shareUrl = (await page.getByTestId("share-link-url").innerText()).trim();
  // client page on mobile
  const cctx = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const cpage = await cctx.newPage();
  await cpage.goto(shareUrl, { waitUntil: "domcontentloaded" });
  await cpage.waitForSelector('[data-testid="client-progress"]', { timeout: 30000 });
  await shot(cpage, "client-mobile.png");
  await cpage.locator('[data-testid="client-answer-1"]').fill("Customers only submit orders and pay outside the website. No online payments on the site.");
  await cpage.waitForTimeout(300);
  await shot(cpage, "client-mobile-filled.png", { fullPage: false });
  await cctx.close();
}

// brief editor
await page.getByRole("button", { name: /Open brief editor/i }).first().click();
await page.waitForSelector('[data-testid="brief-preview"]', { timeout: 15000 });
await page.waitForTimeout(600);
await shot(page, "brief-desktop.png");
await shot(page, "brief-desktop-viewport.png", { fullPage: false });

// project workspace at tablet + mobile
const projectUrl = page.url().replace(/\/brief$/, "");
for (const [w, h, label] of [[768, 1024, "tablet"], [390, 844, "mobile"]]) {
  const mctx = await browser.newContext({ viewport: { width: w, height: h }, isMobile: w < 500, hasTouch: w < 500 });
  // reuse the same browser storage state (owner key)
  await mctx.addInitScript((key) => { try { localStorage.setItem("briefready.owner_key", key); } catch {} }, await page.evaluate(() => localStorage.getItem("briefready.owner_key") || ""));
  const mp = await mctx.newPage();
  await mp.goto(projectUrl, { waitUntil: "domcontentloaded" });
  await mp.waitForSelector('[data-testid="requirement-R1"]', { timeout: 30000 });
  await shot(mp, `workspace-${label}.png`);
  const overflow = await mp.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  console.log(`overflow ${label}: ${overflow}px`);
  await mctx.close();
}

await browser.close();
