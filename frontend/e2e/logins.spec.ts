import { expect, test } from "@playwright/test";
import { DEMO_URL, shot } from "./helpers";

const APP = `logins-e2e-${Date.now()}`;

/** Test logins: an existing account and a create-account-per-run login, managed from the app card. */
test("test logins are added, masked and remembered", async ({ page, request }) => {
  const created = await request.post("/api/apps", {
    data: {
      name: APP,
      platforms: ["web"],
      web: { base_url: DEMO_URL, start_path: "/login.html" },
    },
  });
  expect(created.ok()).toBeTruthy();
  const appId = ((await created.json()) as { id: string }).id;

  try {
    await page.goto("/apps");
    const card = page.getByTestId("app-card").filter({ hasText: APP });
    await expect(card).toContainText("no logins");
    await card.getByRole("button", { name: "Logins", exact: true }).click();

    const sheet = page.getByRole("dialog");
    await expect(sheet.getByText("No test logins yet")).toBeVisible();

    // Existing account
    await sheet.getByRole("button", { name: /add login/i }).click();
    await sheet.getByLabel("Account label").fill("buyer");
    await sheet.getByLabel("Email").fill("tester@shop.dev");
    await sheet.getByLabel("Password").fill("S3cret-pass-1");
    await sheet.getByRole("button", { name: /^add login$/i }).click();
    await expect(sheet.getByText("te***@shop.dev")).toBeVisible();
    await expect(sheet.getByText("tester@shop.dev")).toHaveCount(0);
    await expect(sheet.locator("li").filter({ hasText: "te***@shop.dev" })).toContainText("buyer");

    // Create a new account on every run
    await sheet.getByRole("button", { name: /add login/i }).click();
    await sheet.getByLabel("Account label").fill("new-user");
    await sheet.getByLabel("Flow").selectOption("signup");
    await sheet.getByLabel("Email").fill("qa+{run}@shop.dev");
    await sheet.getByRole("button", { name: /^add login$/i }).click();
    await expect(sheet.getByText("creates account")).toBeVisible();
    await expect(sheet.getByText(/new account per run: qa/)).toBeVisible();
    await shot(page, "test-logins");

    await page.keyboard.press("Escape");
    await expect(sheet).toBeHidden();
    await expect(card).toContainText("2 logins");

    // persisted server-side, and never leaked in plain text
    const list = await request.get(`/api/apps/${appId}/credentials`);
    const body = await list.text();
    expect(list.ok()).toBeTruthy();
    expect(body).not.toContain("S3cret-pass-1");
    expect(JSON.parse(body) as unknown[]).toHaveLength(2);
  } finally {
    await request.delete(`/api/apps/${appId}`);
  }
});
