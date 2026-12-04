import { expect, test } from "@playwright/test";
import { ensureApp, shot, waitForRunDetail } from "./helpers";

const CASE = `id: TC-E2E
title: Add a product to the cart (e2e)
platforms: [web]
tags: [e2e]
steps:
  - Log in as the test user
  - Open /product.html?id=1
  - Click "Add to cart"
expect:
  - The message "Added to cart." is shown
`;

test("write a YAML test case in the editor, run it, see per-step results with screenshots", async ({ page, request }) => {
  await ensureApp(request);
  await page.goto("/test-cases");
  await page.getByRole("button", { name: /new test case/i }).first().click();
  const editor = page.getByLabel("Test case YAML");

  // live validation: broken YAML shows an error, valid YAML shows the parsed checklist
  await editor.fill("id: TC-E2E\ntitle: x\nsteps: []\n");
  await expect(page.getByTestId("yaml-errors")).toContainText("steps");
  await editor.fill(CASE);
  await expect(page.getByTestId("yaml-preview")).toContainText("Valid test case");
  await expect(page.getByTestId("yaml-preview")).toContainText('Click "Add to cart"');
  await shot(page, "test-case-editor");
  await page.getByTestId("save-case").click();
  await expect(page.getByTestId("case-list")).toContainText("TC-E2E");

  await page.getByTestId("run-case").click();
  await expect(page).toHaveURL(/\/runs\/[0-9a-f]+$/);
  await waitForRunDetail(page, 180_000);
  const results = page.getByTestId("case-results");
  await expect(results).toBeVisible();
  await expect(results).toContainText("TC-E2E");
  const items = page.getByTestId("case-item");
  await expect(items).toHaveCount(4);
  for (let i = 0; i < 4; i++) await expect(items.nth(i).locator("[data-status]")).toHaveAttribute("data-status", "passed");
  await expect(items.first().getByRole("img")).toBeVisible();
  await shot(page, "scripted-results");
});
