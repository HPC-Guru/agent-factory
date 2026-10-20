import { expect, test } from "@playwright/test";

import { commissionAgent, uniqueName } from "./fixtures";

/**
 * The walking skeleton, end to end: describe a job → live education → "ready for duty" →
 * a verified chat answer with sources → export bundle. Runs in CI on every change.
 */
test("create agent → ready for duty → verified chat → export", async ({ page }) => {
  const name = uniqueName("Agent");
  const agentId = await commissionAgent(page, name);

  // The Education view replays the run: plan, sources found, coverage meters, final milestone.
  const ready = page.getByRole("dialog", { name: `${name} is ready for duty.` });
  await expect(ready.getByText("Education complete")).toBeVisible();
  await ready.getByRole("link", { name: "Give it a task" }).click();
  await expect(page).toHaveURL(`/agents/${agentId}`);

  await page.getByLabel(`Message ${name}`).fill("How often should we reconcile the business checking account?");
  await page.getByRole("button", { name: "Send" }).click();

  const answer = page.getByTestId("assistant-message").last();
  await expect(answer).toBeVisible({ timeout: 45_000 });
  await expect(answer.getByTestId("verification-badge")).toHaveAttribute("data-status", "verified");
  await expect(answer.getByText("Sources", { exact: true })).toBeVisible();
  await expect(answer.getByRole("button", { name: /Claims checked/ })).toBeVisible();

  // Task trace shows the Runtime graph's steps for this answer.
  const inspector = page.getByRole("complementary", { name: "Task inspector" });
  await expect(inspector.getByText("Checking claims")).toBeVisible();

  const [download] = await Promise.all([
    page.waitForEvent("download"),
    page.getByRole("link", { name: "Export" }).click(),
  ]);
  expect(download.suggestedFilename()).toMatch(/\.zip$/);
  const stream = await download.createReadStream();
  const chunks: Buffer[] = [];
  for await (const chunk of stream) chunks.push(chunk as Buffer);
  const zip = Buffer.concat(chunks);
  expect(zip.subarray(0, 2).toString("latin1")).toBe("PK");
  for (const file of ["persona.md", "persona.json", "knowledge_digest.md", "sources.csv", "chunks.jsonl"]) {
    expect(zip.includes(Buffer.from(file)), `${file} in bundle`).toBe(true);
  }
});

test("education timeline shows sources, coverage and the published persona", async ({ page }) => {
  const name = uniqueName("Scout");
  const agentId = await commissionAgent(page, name);
  await page.keyboard.press("Escape");

  await expect(page.getByRole("heading", { name: "Research timeline" })).toBeVisible();
  await expect(page.getByText(/Research plan:/)).toBeVisible();
  await expect(page.getByText("Knowledge base written")).toBeVisible();
  await expect(page.getByRole("meter").first()).toBeVisible();
  await page.getByRole("radio", { name: /Sources/ }).click();
  await expect(page.getByRole("link", { name: /guide 1/ }).first()).toBeVisible();

  await page.getByRole("link", { name: "Persona" }).click();
  await expect(page).toHaveURL(`/agents/${agentId}/persona`);
  await expect(page.getByRole("heading", { name: "Education" })).toBeVisible();
});
