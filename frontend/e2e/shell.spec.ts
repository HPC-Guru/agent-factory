import { expect, test } from "@playwright/test";

test("theme choice persists across reloads without a flash", async ({ page }) => {
  await page.goto("/settings");
  await page.getByRole("radio", { name: "Dark theme" }).first().click();
  await expect(page.locator("html")).toHaveClass(/dark/);

  // The class must already be present in the first paint, before any client JS runs.
  await page.route("**/_next/static/chunks/**", (route) => route.abort());
  await page.reload();
  await expect(page.locator("html")).toHaveClass(/dark/);
  await page.unroute("**/_next/static/chunks/**");

  await page.reload();
  await page.getByRole("radio", { name: "Light theme" }).first().click();
  await expect(page.locator("html")).not.toHaveClass(/dark/);
});

test("command palette navigates with the keyboard", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Your agents" })).toBeVisible();
  await page.keyboard.press("ControlOrMeta+k");
  const palette = page.getByRole("dialog", { name: "Jump to" });
  await expect(palette).toBeVisible();
  await page.keyboard.type("Approvals");
  await page.keyboard.press("Enter");
  await expect(page).toHaveURL("/approvals");
  await expect(page.getByRole("heading", { name: "Approvals" })).toBeVisible();
});

test("skip link and landmarks are present", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Your agents" })).toBeVisible();
  await page.locator("body").focus();
  await page.keyboard.press("Tab");
  await expect(page.getByRole("link", { name: "Skip to content" })).toBeFocused();
  await expect(page.getByRole("navigation", { name: "Primary" })).toBeVisible();
  await expect(page.getByRole("main")).toBeVisible();
});

test("settings never reveal stored keys", async ({ page }) => {
  await page.goto("/settings");
  const row = page.getByRole("listitem").filter({ hasText: "Tavily" });
  await row.getByRole("button", { name: /Add key|Replace/ }).click();
  await row.getByLabel("Tavily").fill("tvly-e2e-secret-value-7788");
  await row.getByRole("button", { name: "Save key" }).click();
  await expect(row.getByText("••••7788")).toBeVisible();
  await expect(page.getByText("tvly-e2e-secret-value-7788")).toHaveCount(0);
  await row.getByRole("button", { name: "Remove Tavily key" }).click();
  await expect(row.getByText("Not set")).toBeVisible();
});
