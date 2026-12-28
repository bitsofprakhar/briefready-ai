// Round 3 browser end-to-end: two independent browser contexts (freelancer + client).
// Usage: node scripts/e2e_clarification.mjs [baseUrl]
import { createRequire } from "node:module";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = dirname(fileURLToPath(import.meta.url));
const require = createRequire(import.meta.url);
const { chromium } = require(join(__dirname, ".shotdeps", "node_modules", "playwright-core"));

const baseUrl = (process.argv[2] || "http://127.0.0.1:8011").replace(/\/$/, "");
const results = [];
const check = (name, ok, detail = "") => {
  results.push({ name, ok, detail });
  console.log(`${ok ? "PASS" : "FAIL"}  ${name}${detail ? " — " + detail : ""}`);
};

const browser = await chromium.launch({
  executablePath: "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});

// ---------------- freelancer session ----------------
const freeCtx = await browser.newContext({ viewport: { width: 1440, height: 960 }, permissions: ["clipboard-read", "clipboard-write"] });
const freePage = await freeCtx.newPage();
const freeErrors = [];
freePage.on("pageerror", (e) => freeErrors.push(String(e)));

await freePage.goto(baseUrl, { waitUntil: "networkidle" });
await freePage.getByRole("button", { name: /Bakery website/i }).click();
await freePage.waitForTimeout(300);
const t0 = Date.now();
await freePage.getByTestId("analyze-button").click();
await freePage.waitForSelector('[data-testid="requirement-R1"], [role="alert"]', { timeout: 150000 });
check("freelancer: analysis completes and opens project workspace", (await freePage.locator('[role="alert"]').count()) === 0, `${((Date.now() - t0) / 1000).toFixed(1)}s`);
check("freelancer: URL is a project route", /\/projects\/[0-9a-f]{32}/.test(freePage.url()), freePage.url());
check("freelancer: confirmed scope + decision centre rendered", (await freePage.getByRole("heading", { name: "Confirmed scope" }).count()) === 1 && (await freePage.locator("#decision-centre").count()) === 1);
check("freelancer: live connection badge shown", (await freePage.getByTestId("connection-state").count()) === 1, await freePage.getByTestId("connection-state").getAttribute("data-state"));

// Refresh recovery: reload keeps the project
// The SSE stream keeps a connection open, so "networkidle" never fires; wait for the DOM + content.
await freePage.reload({ waitUntil: "domcontentloaded" });
await freePage.waitForSelector('[data-testid="requirement-R1"]', { timeout: 60000 });
check("freelancer: refresh recovers the project from the server", (await freePage.getByRole("heading", { name: "Confirmed scope" }).count()) === 1);

// Share with client (blocker question preselected)
const selectedCount = await freePage.getByTestId("selected-question-count").innerText();
check("freelancer: blocker/high questions preselected for sharing", /\d+ selected/.test(selectedCount) && !selectedCount.startsWith("0"), selectedCount);
await freePage.getByTestId("share-with-client").click();
await freePage.waitForSelector('[data-testid="created-link"]', { timeout: 15000 });
const shareUrl = (await freePage.getByTestId("share-link-url").innerText()).trim();
check("freelancer: secure clarification link created", /\/c\/[A-Za-z0-9_-]{30,}/.test(shareUrl), shareUrl.replace(/\/c\/.*/, "/c/<token>"));
// The round history is populated by the project refresh triggered when the round is created.
await freePage.waitForSelector('[data-testid="round-1"]', { timeout: 15000 }).catch(() => null);
check("freelancer: round 1 appears in history", (await freePage.getByTestId("round-1").count()) === 1);

// ---------------- client session (separate browser context, no login, mobile viewport) ----------------
const clientCtx = await browser.newContext({ viewport: { width: 390, height: 844 } });
const clientPage = await clientCtx.newPage();
const clientErrors = [];
clientPage.on("pageerror", (e) => clientErrors.push(String(e)));
await clientPage.goto(shareUrl, { waitUntil: "networkidle" });
await clientPage.waitForSelector('[data-testid="client-progress"]', { timeout: 30000 });
check("client: opens link without login and sees project context", (await clientPage.locator("h1").first().innerText()).length > 3, await clientPage.locator("h1").first().innerText());
const qCount = await clientPage.locator('[data-testid^="client-question-"]').count();
check("client: shared questions are listed", qCount > 0, `${qCount} question(s)`);
check("client: no owner controls exposed", (await clientPage.getByTestId("recovery-panel").count()) === 0 && (await clientPage.getByTestId("sources-manager").count()) === 0);
check("client: owner key not stored in client browser", (await clientPage.evaluate(() => localStorage.getItem("briefready.owner_key"))) === null);
const overflow = await clientPage.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
check("client: no horizontal overflow on mobile (390px)", overflow <= 1, `overflow=${overflow}px`);

// Answer the first question only (partial submission)
const firstAnswer = clientPage.getByTestId("client-answer-1");
await firstAnswer.fill("Customers only submit orders and pay outside the website. No online payments on the site.");
check("client: progress updates as answers are typed", (await clientPage.getByTestId("client-progress").innerText()).includes("1 of"));
const firstQuestionText = (await clientPage.locator('[data-testid="client-question-1"]').innerText()).toLowerCase();
await clientPage.getByTestId("client-submit").click();
await clientPage.waitForSelector('[data-testid="client-submitted"]', { timeout: 20000 });
const submittedText = await clientPage.getByTestId("client-submitted").innerText();
check("client: partial answers submitted with confirmation", submittedText.includes("Your answers have been submitted successfully and shared with the freelancer."));
check("client: locked notice shown after submission", submittedText.includes("Submitted answers are locked to preserve project history."));

// ---------------- freelancer receives the answers automatically (no refresh) ----------------
const liveNotice = await freePage.waitForSelector('[data-testid="live-update-notice"]', { timeout: 60000 }).catch(() => null);
check("freelancer: live notice appears without refresh", Boolean(liveNotice), liveNotice ? (await liveNotice.innerText()).slice(0, 80) : "no live notice");
// Wait for the revalidation to finish: analysis version becomes 2 and the round shows a resolved/needs-further status.
// Unanswered questions legitimately stay "Awaiting client"; the answered question(s) must move to a
// post-review status once revalidation finishes.
const resolved = await freePage.waitForFunction(() => {
  const strip = document.querySelector('[data-testid="round-status-strip"]');
  if (!strip) return false;
  const text = strip.textContent || "";
  return /Resolved|Needs further clarification/.test(text);
}, null, { timeout: 150000 }).then(() => true).catch(() => false);
check("freelancer: round status updates automatically after revalidation", resolved, resolved ? "" : "status strip did not update");
await freePage.waitForTimeout(800);
const versionText = await freePage.getByTestId("analysis-version").innerText();
check("freelancer: analysis version advanced after client answer", /v[2-9]/.test(versionText), versionText);
const roundText = await freePage.getByTestId("round-1").innerText();
check("freelancer: client answer text visible on the round", roundText.includes("Customers only submit orders"), "");
check("freelancer: resolution explanation shown", /resolve|clarif/i.test(await freePage.getByTestId("round-status-strip").innerText()), "");

// Brief regenerated
await freePage.getByRole("button", { name: /open brief editor/i }).first().click();
await freePage.waitForSelector('[data-testid="brief-version-history"]', { timeout: 15000 });
const versionsText = await freePage.getByTestId("brief-version-history").innerText();
check("freelancer: brief version history shows a regenerated version", /v2/.test(versionsText) && /Regenerated/.test(versionsText), versionsText.split("\n").slice(0, 3).join(" | ").slice(0, 140));

// Revoke link and verify client gets the revoked state
await freePage.goto(`${baseUrl}${new URL(freePage.url()).pathname.replace(/\/brief$/, "")}`, { waitUntil: "domcontentloaded" });
await freePage.waitForSelector('[data-testid="round-1"]', { timeout: 20000 });
await freePage.getByTestId("revoke-token-1").click();
await freePage.waitForTimeout(1500);
await clientPage.reload({ waitUntil: "networkidle" });
const revoked = await clientPage.waitForSelector('[data-testid="client-error-link_revoked"], [data-testid="client-error-round_closed"]', { timeout: 20000 }).catch(() => null);
check("client: revoked link shows a clear withdrawn state", Boolean(revoked));

check("no uncaught page errors", freeErrors.length === 0 && clientErrors.length === 0, [...freeErrors, ...clientErrors].slice(0, 3).join(" | "));

const failed = results.filter((r) => !r.ok);
console.log(`\n${results.length - failed.length}/${results.length} checks passed`);
await browser.close();
process.exit(failed.length ? 1 : 0);
