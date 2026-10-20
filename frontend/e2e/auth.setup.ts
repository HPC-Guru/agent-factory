import { expect, test as setup } from "@playwright/test";

import { OWNER } from "./fixtures";

/** Creates the owner on a fresh stack (first-run setup) or signs in, then saves the session. */
setup("owner session", async ({ page }) => {
  await page.goto("/login");
  const setupHeading = page.getByRole("heading", { name: "Set up the console" });
  const signInHeading = page.getByRole("heading", { name: "Sign in" });
  await expect(setupHeading.or(signInHeading)).toBeVisible();

  if (await setupHeading.isVisible()) {
    await page.getByLabel("Your name").fill(OWNER.name);
    await page.getByLabel("Email").fill(OWNER.email);
    await page.getByLabel("Password").fill(OWNER.password);
    await page.getByRole("button", { name: "Create owner account" }).click();
  } else {
    await page.getByLabel("Email").fill(OWNER.email);
    await page.getByLabel("Password").fill(OWNER.password);
    await page.getByRole("button", { name: "Sign in" }).click();
  }

  await expect(page.getByRole("heading", { name: "Your agents" })).toBeVisible({ timeout: 60_000 });
  await page.context().storageState({ path: "e2e/.auth/owner.json" });
});
