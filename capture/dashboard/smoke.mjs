import { chromium } from "@playwright/test";
import assert from "node:assert/strict";
const { MCP_CAPTURE_UI_TOKEN, EM4_BROWSER, EM4_URL, EM4_SHOTS } = process.env;
const browser = await chromium.launch({
  executablePath: EM4_BROWSER || undefined,
  args: EM4_BROWSER
    ? ["--no-sandbox", "--disable-gpu", "--disable-dev-shm-usage"]
    : [],
});
try {
  const p = await browser.newPage({ viewport: { width: 1380, height: 1050 } });
  p.setDefaultTimeout(5500);
  const errors = [];
  p.on("pageerror", (e) => errors.push(e.message));
  await p.goto(EM4_URL || "http://127.0.0.1:9400");
  await p.getByLabel("Dashboard token").fill("incorrect");
  await p.getByRole("button", { name: "Connect" }).click();
  await p.getByRole("alert").waitFor();
  await p.getByLabel("Dashboard token").fill(MCP_CAPTURE_UI_TOKEN);
  await p.getByRole("button", { name: "Connect" }).click();
  await p.getByRole("button", { name: "Intent explorer" }).click();
  await p.locator("tbody").waitFor();
  await p.evaluate(() => document.fonts.ready);
  if (EM4_SHOTS) await p.screenshot({ path: EM4_SHOTS + "/EM4-Dashboard.png" });
  await p.locator(".goal").first().click();
  await p.getByRole("dialog").getByText("Observed tools").waitFor();
  await p.keyboard.press("Escape");
  await p.getByLabel("Status").selectOption("unknown");
  assert.equal(await p.locator("tbody .likely").count(), 0);
  await p.getByLabel("Status").selectOption("");
  await p.locator(".legend button").first().click();
  await p.locator(".tag").click();
  await p.getByLabel("Search requests").fill("missing-keyword-em4");
  await p.getByText("No matching requests").waitFor();
  await p.getByText("Clear filters").click();
  await p.getByLabel("Server", { exact: true }).selectOption({ index: 1 });
  await p.getByLabel("Server", { exact: true }).selectOption({ index: 0 });
  await p.setViewportSize({ width: 390, height: 844 });
  assert(
    await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth),
  );
  if (EM4_SHOTS) await p.screenshot({ path: EM4_SHOTS + "/EM4-Mobile.png" });
  await p.getByLabel("Disconnect").click();
  await p.getByLabel("Dashboard token").waitFor();
  assert.deepEqual(errors, []);
  console.log("browser checks passed");
} finally {
  await browser.close();
}
