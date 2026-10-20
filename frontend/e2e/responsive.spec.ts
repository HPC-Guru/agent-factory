import { expect, test } from "@playwright/test";

test("phone width: drawer navigation and no horizontal scroll", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("heading", { name: "Your agents" })).toBeVisible();

  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(overflow).toBeLessThanOrEqual(1);

  await page.getByRole("button", { name: "Open navigation" }).click();
  const drawer = page.getByRole("dialog", { name: "Navigation" });
  await expect(drawer).toBeVisible();
  await drawer.getByRole("link", { name: "Settings" }).click();
  await expect(page).toHaveURL("/settings");
  await expect(drawer).toBeHidden();

  await page.goto("/agents/new");
  const createOverflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(createOverflow).toBeLessThanOrEqual(1);
});
