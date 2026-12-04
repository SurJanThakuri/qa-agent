import { expect, type APIRequestContext, type Page } from "@playwright/test";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
import fs from "node:fs";

export const DEMO_URL = "http://127.0.0.1:8766";
export const APP_NAME = "buggy-shop-e2e";
export const SHOTS = path.resolve(HERE, "../../docs/screenshots");

export async function shot(page: Page, name: string) {
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`) });
}

/** Create the demo app through the UI (Apps page → form). */
export async function createAppViaUi(page: Page) {
  await page.goto("/apps");
  await page.getByRole("button", { name: /new app/i }).first().click();
  const sheet = page.getByRole("dialog");
  await sheet.getByLabel("Name").fill(APP_NAME);
  await sheet.getByLabel("Base URL").fill(DEMO_URL);
  await sheet.getByLabel("Start path").fill("/login.html");
  await sheet.getByRole("button", { name: /add account/i }).click();
  await sheet.getByLabel("Account name").fill("shopper");
  await sheet.getByLabel("Username env var").fill("QA_DEMO_USER");
  await sheet.getByLabel("Password env var").fill("QA_DEMO_PASSWORD");
  await sheet.getByLabel("Keywords").fill("delete, deactivate");
  await sheet.getByLabel("Max steps").fill("15");
  await sheet.getByRole("button", { name: "Create app" }).click();
  await expect(sheet).toBeHidden();
  await expect(page.getByTestId("app-card").filter({ hasText: APP_NAME })).toBeVisible();
}

/** Make sure the demo app exists (API shortcut for specs that don't test app creation). */
export async function ensureApp(request: APIRequestContext): Promise<string> {
  const apps = (await (await request.get("/api/apps")).json()) as { id: string; name: string }[];
  const found = apps.find((a) => a.name === APP_NAME);
  if (found) return found.id;
  const res = await request.post("/api/apps", {
    data: {
      name: APP_NAME,
      platforms: ["web"],
      web: { base_url: DEMO_URL, start_path: "/login.html", allowed_hosts: [] },
      test_accounts: [{ name: "shopper", username_env: "QA_DEMO_USER", password_env: "QA_DEMO_PASSWORD" }],
      destructive: { mode: "ask", keywords: ["delete", "deactivate"] },
      budgets: { max_steps: 15, max_minutes: 10, max_cost_usd: 1 },
    },
  });
  expect(res.ok()).toBeTruthy();
  return (await res.json()).id;
}

/** Wait until the run page switches from the live view to the finished run detail. */
export async function waitForRunDetail(page: Page, timeout = 200_000) {
  await expect(page.getByRole("tab", { name: /artifacts & reports/i })).toBeVisible({ timeout });
}
