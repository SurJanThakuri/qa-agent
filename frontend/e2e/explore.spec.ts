import { expect, test } from "@playwright/test";
import { APP_NAME, createAppViaUi, shot, waitForRunDetail } from "./helpers";

test("create app → exploratory run → live steps → findings → HTML bug report", async ({ page }) => {
  await createAppViaUi(page);

  // New Run wizard, starting from the app card
  await page.getByTestId("app-card").filter({ hasText: APP_NAME }).getByRole("link", { name: "Run" }).click();
  await expect(page.getByRole("heading", { name: "New run" })).toBeVisible();
  await expect(page.getByTestId(`pick-app-${APP_NAME}`)).toHaveAttribute("aria-pressed", "true");
  await page.getByRole("button", { name: "Next" }).click(); // app
  await expect(page.getByTestId("pick-platform-ios")).toBeDisabled();
  await page.getByTestId("pick-platform-web").click();
  await page.getByRole("button", { name: "Next" }).click(); // platform
  await page.getByTestId("pick-mode-explore").click();
  await page.getByRole("button", { name: "Next" }).click(); // mode
  await page.getByLabel("Charter").fill("Explore the shop as a new user and try to break the cart.");
  await page.getByRole("button", { name: "Next" }).click(); // goal
  await page.getByLabel("Max steps").fill("15");
  await page.getByRole("button", { name: "Next" }).click(); // budget
  await page.getByLabel("Agent").selectOption("heuristic");
  await page.getByRole("button", { name: "Next" }).click(); // persona & model
  await page.getByTestId("start-run").click();

  // Live view: steps and findings stream in
  await expect(page).toHaveURL(/\/runs\/[0-9a-f]+$/);
  await expect(page.getByTestId("step-item").first()).toBeVisible({ timeout: 60_000 });
  await expect.poll(async () => page.getByTestId("step-item").count(), { timeout: 60_000 }).toBeGreaterThan(3);
  await expect.poll(async () => Number(await page.getByTestId("live-finding-count").textContent()), { timeout: 90_000 }).toBeGreaterThan(0);
  await expect(page.getByRole("img", { name: /Screen at step/ })).toBeVisible();
  await shot(page, "live-run");

  // Run finishes → detail page with findings
  await waitForRunDetail(page);
  await expect(page.getByTestId("run-findings").getByRole("listitem").first()).toBeVisible();

  // Open a finding drawer, then close it with Esc
  await page.getByTestId("run-findings").getByRole("button").first().click();
  await expect(page.getByRole("dialog")).toBeVisible();
  await expect(page.getByRole("dialog").getByText("Steps to reproduce")).toBeVisible();
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toBeHidden();

  // Generate a QA Bug Report (HTML) and see it inline
  await page.getByRole("tab", { name: /artifacts & reports/i }).click();
  await page.getByTestId("generate-report").click();
  const frame = page.frameLocator('iframe[title="Report preview"]');
  await expect(frame.locator("body")).toContainText(/bug report/i, { timeout: 60_000 });
  await page.keyboard.press("Escape");
  await expect(page.getByTestId("report-list")).toContainText("QA Bug Report");

  // Findings page: triage (dismiss) works and the overview reflects it
  await page.goto("/findings");
  await expect(page.getByTestId("findings-table")).toBeVisible();
  await shot(page, "findings");
  const firstRow = page.getByTestId("findings-table").locator("tbody tr").first();
  const title = (await firstRow.locator("td").nth(1).locator("button").textContent())!.trim();
  await firstRow.getByRole("button", { name: "Dismiss" }).click();
  await expect(page.getByTestId("findings-table").getByText(title, { exact: true })).toHaveCount(0);
  await page.getByLabel("Status").selectOption("dismissed");
  await expect(page.getByTestId("findings-table").getByText(title, { exact: true })).toBeVisible();

  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Overview" })).toBeVisible();
  await expect(page.getByText(APP_NAME).first()).toBeVisible();
  await shot(page, "overview");
});
