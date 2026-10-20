import { expect, type Page } from "@playwright/test";

export const OWNER = {
  name: process.env.E2E_OWNER_NAME ?? "Owner",
  email: process.env.E2E_OWNER_EMAIL ?? "owner@example.com",
  password: process.env.E2E_OWNER_PASSWORD ?? "correct horse battery staple",
};

export const JOB =
  "Bookkeeper for a small landscaping business: reconcile the business bank accounts every month, record transactions, chase receipts and prepare month-end reports.";

/** A unique agent name per run so tests never collide with earlier data. */
export function uniqueName(prefix: string): string {
  return `${prefix} ${Date.now().toString(36).slice(-5).toUpperCase()}`;
}

/** Commission an agent through the Create screen and wait until it reports ready for duty. */
export async function commissionAgent(page: Page, name: string): Promise<string> {
  await page.goto("/agents/new");
  await page.getByLabel("Job description").fill(JOB);
  await page.getByLabel(/^Name/).fill(name);
  await page.getByRole("radio", { name: /Supervised/ }).click();
  await page.getByRole("button", { name: `Commission ${name}` }).click();

  await page.waitForURL(/\/agents\/[0-9a-f-]+\/education$/);
  const agentId = page.url().split("/agents/")[1].split("/")[0];

  const dialog = page.getByRole("dialog", { name: `${name} is ready for duty.` });
  await expect(dialog).toBeVisible({ timeout: 60_000 });
  return agentId;
}
