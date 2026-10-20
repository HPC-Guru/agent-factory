import { expect, test } from "@playwright/test";

import { commissionAgent, JOB, uniqueName } from "./fixtures";

const OWNER_SKILL = (name: string) => `---
name: ${name}
description: Closes the books at month end for a small business. Use when the month ends or reports are due.
---

# Closing the month

1. Check every account is reconciled.
2. Post accruals.
`;

test.describe("skills", () => {
  test("education writes skills that can be edited, compared and downloaded", async ({ page }) => {
    const name = uniqueName("Skillful");
    const agentId = await commissionAgent(page, name);
    await page.keyboard.press("Escape");

    await page.goto(`/agents/${agentId}/skills`);
    const cards = page.getByRole("article");
    await expect(async () => {
      await page.reload();
      await expect(cards.first()).toBeVisible({ timeout: 2_000 });
    }).toPass({ timeout: 60_000 });
    await expect(page.getByRole("link", { name: "Download all" })).toHaveAttribute(
      "href",
      `/api/agents/${agentId}/skills/download`,
    );

    await cards.first().getByRole("heading").getByRole("link").click();
    await expect(page.getByRole("region", { name: "SKILL.md" })).toContainText("name:");
    await expect(page.getByRole("region", { name: "SKILL.md" })).toContainText("## Workflow");

    await page.getByRole("radio", { name: "Edit" }).click();
    await page.getByLabel("Title", { exact: true }).fill("Reconciling every account");
    const bar = page.getByRole("region", { name: "Unsaved changes" });
    await bar.getByLabel("Change note").fill("Clearer title");
    await bar.getByRole("button", { name: "Save as v2" }).click();
    await expect(page.getByText("Saved as v2")).toBeVisible();

    await page.getByRole("radio", { name: /History/ }).click();
    await expect(page.getByText("Clearer title")).toBeVisible();
    await expect(page.getByRole("region", { name: "Changes to Title" })).toBeVisible();

    await page.goto("/skills");
    await page.getByLabel("Search skills").fill(name.split(" ")[1].toLowerCase());
    await expect(page.getByRole("article").first()).toContainText(name);
  });

  test("bring your own skill is imported, then refined by the education", async ({ page }) => {
    const name = uniqueName("Seeded");
    const skillName = `closing-the-month-${Date.now().toString(36)}`;

    await page.goto("/agents/new");
    await page.getByLabel("Job description").fill(JOB);
    await page.getByLabel(/^Name/).fill(name);
    await page.getByLabel(/^Persona file/).setInputFiles({
      name: "persona.md",
      mimeType: "text/markdown",
      buffer: Buffer.from("You are a careful bookkeeper. Never give tax advice."),
    });
    await page.getByLabel(/^Skills/).setInputFiles([
      { name: "SKILL.md", mimeType: "text/markdown", buffer: Buffer.from(OWNER_SKILL(skillName)) },
      {
        name: "Bad Name.md",
        mimeType: "text/markdown",
        buffer: Buffer.from("# Chasing receipts\n\nAsk for every missing receipt."),
      },
    ]);
    await page.getByRole("button", { name: "Analyse files" }).click();
    await expect(page.getByText(`${skillName}/`)).toBeVisible();
    await expect(page.getByText("Repaired to meet the Agent Skills format")).toBeVisible();
    await expect(page.getByText("your persona + 2 skills")).toBeVisible();

    await page.getByRole("radio", { name: /Supervised/ }).click();
    await page.getByRole("button", { name: `Commission ${name}` }).click();
    await page.waitForURL(/\/agents\/[0-9a-f-]+\/education$/);
    const agentId = page.url().split("/agents/")[1].split("/")[0];
    await expect(page.getByRole("dialog", { name: `${name} is ready for duty.` })).toBeVisible({ timeout: 60_000 });
    await page.keyboard.press("Escape");

    await page.goto(`/agents/${agentId}/skills/${skillName}`);
    await expect(async () => {
      await page.reload();
      await expect(page.getByText("Refined", { exact: true })).toBeVisible({ timeout: 2_000 });
    }).toPass({ timeout: 60_000 });
    await page.getByRole("radio", { name: /History/ }).click();
    await expect(page.getByText(/Imported from/)).toBeVisible();
    await expect(page.getByRole("region", { name: "Changes to Imported skill md" })).toBeVisible();
  });
});
