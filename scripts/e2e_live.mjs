// Live end-to-end verification against the running stack (frontend :5173 -> backend :8001 -> real Gemini).
// Exercises: analyze -> workspace highlights -> select -> decision centre -> brief editor -> edit -> copy.
// Usage: node scripts/e2e_live.mjs [baseUrl]
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const { chromium } = require(join(__dirname, ".shotdeps", "node_modules", "playwright-core"));

const baseUrl = process.argv[2] || "http://localhost:5173";
const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
};

const browser = await chromium.launch({
  executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
const ctx = await browser.newContext({
  viewport: { width: 1440, height: 960 },
  permissions: ["clipboard-read", "clipboard-write"],
});
const page = await ctx.newPage();
const pageErrors = [];
page.on("pageerror", (e) => pageErrors.push(String(e)));

// Round 3: the default UI is the persistent project flow. This script verifies the Round 2
// stateless flow (POST /api/analyze), which remains available at /?legacy=1.
await page.goto(`${baseUrl}/?legacy=1`, { waitUntil: "networkidle" });

// 1. Load a sample and analyze
await page.getByRole("button", { name: /Bakery website/i }).click();
await page.waitForTimeout(300);
const textLen = await page.locator("#client-request").inputValue();
check("sample loaded into input", textLen.length > 100, `${textLen.length} chars`);

const t0 = Date.now();
await page.getByTestId("analyze-button").click();
await page.waitForSelector('[data-testid="requirement-R1"], [role="alert"]', { timeout: 120000 });
const elapsed = ((Date.now() - t0) / 1000).toFixed(1);

const errorShown = await page.locator('[role="alert"]').count();
check("analysis completed without error state", errorShown === 0, `${elapsed}s`);
if (errorShown) {
  console.log("ERROR TEXT:", (await page.locator('[role="alert"]').first().innerText()).slice(0, 400));
  await browser.close();
  process.exit(1);
}

// 2. Workspace structure
check("heading shows project title", (await page.locator("h1").first().innerText()).length > 3, await page.locator("h1").first().innerText());
check("Confirmed scope section", (await page.getByRole("heading", { name: "Confirmed scope" }).count()) === 1);
check("Needs clarification section", (await page.getByRole("heading", { name: "Needs clarification" }).count()) === 1);
check("Missing decisions section", (await page.getByRole("heading", { name: "Missing decisions" }).count()) === 1);
check("Contradictions shown", (await page.getByRole("heading", { name: "Contradictions in the request" }).count()) === 1);
check("Decision centre present", (await page.locator("#decision-centre").count()) === 1);

// 3. Real highlights anchored to original text
const hl = await page.locator('[data-testid="evidence-R1"]').first();
const hlText = await hl.innerText();
const start = Number(await hl.getAttribute("data-span-start"));
const end = Number(await hl.getAttribute("data-span-end"));
const orig = await page.evaluate(() => {
  const el = document.querySelector('[data-testid="evidence-R1"]');
  return el ? el.closest("p").innerText : "";
});
check("highlight R1 visible with real text", hlText.length > 2, `"${hlText}" @ ${start}-${end}`);
check("highlight positions are consistent", end - start === hlText.length, `${end - start} vs ${hlText.length}`);

// 4. Select requirement -> highlight becomes active
await page.locator('[data-testid="requirement-R1"] button').first().click();
await page.waitForTimeout(300);
const active = await hl.getAttribute("data-active");
check("selecting requirement activates its highlight", active === "true");

// Click another highlight -> selects that requirement
const hl2 = page.locator('[data-testid="evidence-R2"]').first();
if (await hl2.count()) {
  await hl2.click();
  await page.waitForTimeout(300);
  const cls = await page.locator('[data-testid="requirement-R2"]').getAttribute("class");
  check("clicking highlight selects matching requirement", (cls || "").includes("border-teal"));
}

// 5. Expand classification details
const why = page.locator('[data-testid="requirement-R1"] button', { hasText: /Why this classification/i }).first();
await why.click();
await page.waitForTimeout(300);
const detailsVisible = await page.locator('[data-testid="details-R1"]').isVisible();
check("classification details expand", detailsVisible);
const detailsText = await page.locator('[data-testid="details-R1"]').innerText();
check("details include evidence match", /Exact match|spacing\/case|characters/i.test(detailsText));

// 6. Decision centre: Copy questions writes to clipboard
const copyQ = page.getByTestId("copy-questions");
const qCount = await page.locator("#decision-centre ol li").count();
check("questions listed in decision centre", qCount > 0, `${qCount} questions`);
await copyQ.click();
await page.waitForTimeout(400);
const clipQ = await page.evaluate(() => navigator.clipboard.readText()).catch(() => "");
check("Copy questions writes prioritised list to clipboard", clipQ.includes("Clarification questions") && /\b(BLOCKER|HIGH|MEDIUM)\b/.test(clipQ), `${clipQ.length} chars`);

// 7. Brief editor
await page.getByRole("button", { name: /Open brief editor/i }).first().click();
await page.waitForSelector('[data-testid="brief-preview"]', { timeout: 15000 });
check("brief editor opens", true);

const titleInput = page.locator("#brief-title");
const originalTitle = await titleInput.inputValue();
await titleInput.fill("Pune Bakery — Agreed Scope v2");
const editor = page.getByLabel("Brief markdown");
const originalMd = await editor.inputValue();
await editor.press("End");
await editor.type("\n\n## Delivery note\nReviewed with the client on 20 December 2026. Launch after written sign-off.");
await page.waitForTimeout(400);
const previewText = await page.getByTestId("brief-preview").innerText();
check("preview reflects edited title", previewText.includes("Pune Bakery — Agreed Scope v2"));
check("preview reflects edited body", previewText.includes("Reviewed with the client on 20 December 2026"));
check("original generated brief was non-trivial", originalMd.length > 1000, `${originalMd.length} chars`);

// 8. Tick a deliverable -> markdown updates
const cb = page.locator('[data-testid="deliverables-list"] input[type="checkbox"]').first();
if (await cb.count()) {
  await cb.check();
  await page.waitForTimeout(300);
  const mdAfter = await editor.inputValue();
  check("ticking deliverable updates markdown checklist", /- \[x\]/i.test(mdAfter));
}

// 9. Copy brief -> clipboard contains latest edited version
await page.getByTestId("copy-brief").first().click();
await page.waitForTimeout(400);
const clipBrief = await page.evaluate(() => navigator.clipboard.readText()).catch(() => "");
check("Copy brief copies edited title", clipBrief.startsWith("# Pune Bakery — Agreed Scope v2"));
check("Copy brief includes edited note", clipBrief.includes("Reviewed with the client on 20 December 2026"));
check("Copy brief includes confirmed scope", clipBrief.includes("## Confirmed requirements"));
check("Copy brief excludes stale original title heading", !clipBrief.includes("# Bakery Website Pune"));
check("copied brief length", clipBrief.length > 800, `${clipBrief.length} chars`);

// 10. Draft persistence across reload
await page.reload({ waitUntil: "networkidle" });
await page.getByRole("button", { name: /Bakery website/i }).click();
await page.getByTestId("analyze-button").click();
await page.waitForSelector('[data-testid="requirement-R1"], [role="alert"]', { timeout: 120000 });
if (await page.locator('[role="alert"]').count()) {
  console.log("ERROR TEXT (re-analysis):", (await page.locator('[role="alert"]').first().innerText()).slice(0, 300));
  check("re-analysis after reload completed", false, "AI provider returned an error during the provider demand spike");
  await browser.close();
  process.exit(1);
}
await page.getByRole("button", { name: /Open brief editor/i }).first().click();
await page.waitForSelector('[data-testid="brief-preview"]', { timeout: 15000 });
await page.waitForTimeout(400);
const restoredBefore = await page.locator("#brief-title").inputValue();
const notice = await page.locator('text=/saved draft from this browser was restored/i').count();
const restoredBody = await page.getByLabel("Brief markdown").inputValue();
check(
  "draft persists in localStorage after reload + re-analysis (keyed by request text)",
  notice === 1 && restoredBefore === "Pune Bakery — Agreed Scope v2" && restoredBody.includes("Reviewed with the client on 20 December 2026"),
  `title="${restoredBefore}", notice=${notice}`,
);

// 11. New request flow resets
await page.getByRole("button", { name: /New request/i }).first().click();
await page.waitForTimeout(500);
check("New request returns to workspace", (await page.locator("#client-request").count()) === 1);

const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
if (pageErrors.length) console.log("PAGE ERRORS:", pageErrors.slice(0, 5).join(" | "));
await browser.close();
process.exit(failed.length ? 1 : 0);
