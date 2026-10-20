import { expect, test } from "@playwright/test";

import { commissionAgent, uniqueName } from "./fixtures";

test.describe("versioned editing", () => {
  let agentId = "";
  let name = "";

  test.beforeAll(async ({ browser }) => {
    const page = await browser.newPage({ storageState: "e2e/.auth/owner.json" });
    name = uniqueName("Editor");
    agentId = await commissionAgent(page, name);
    await page.close();
  });

  test("persona edit publishes v2, shows a diff, and rolls back forward", async ({ page }) => {
    await page.goto(`/agents/${agentId}/persona`);
    const tone = page.getByLabel("Tone");
    await tone.fill("Warm, plain-spoken and exact.");

    const bar = page.getByRole("region", { name: "Unsaved changes" });
    await expect(bar).toBeVisible();
    await bar.getByLabel("Change note").fill("Friendlier tone for the owner");
    await bar.getByRole("button", { name: "Save as v2" }).click();
    await expect(page.getByText("Saved as persona v2")).toBeVisible();
    await expect(bar).toBeHidden();
    await expect(page.getByText(/persona v2/).first()).toBeVisible();

    await page.getByRole("radio", { name: /History/ }).click();
    await expect(page.getByText("Friendlier tone for the owner")).toBeVisible();
    const diff = page.getByRole("region", { name: "Changes to Tone" });
    await expect(diff.getByText("Warm,")).toBeVisible();

    await page.getByRole("button", { name: "Restore this version" }).first().click();
    await page.getByRole("button", { name: "Restore as v3" }).click();
    await expect(page.getByText("Restored as persona v3")).toBeVisible();
  });

  test("guardrails: switching autonomy and a tool creates a new version", async ({ page }) => {
    await page.goto(`/agents/${agentId}/guardrails`);
    await page.getByRole("radio", { name: /Advisor/ }).click();
    await page.getByRole("switch", { name: /Web search/ }).click();
    const bar = page.getByRole("region", { name: "Unsaved changes" });
    await bar.getByLabel("Change note").fill("Read-only advisor without web search");
    await bar.getByRole("button", { name: "Save as v2" }).click();
    await expect(page.getByText("Saved as guardrails v2")).toBeVisible();
    await expect(page.getByText(/Advisor/).first()).toBeVisible();

    await page.getByRole("radio", { name: /History/ }).click();
    await expect(page.getByRole("region", { name: "Changes to Autonomy level" })).toBeVisible();
  });

  test("budget validation blocks out-of-range values", async ({ page }) => {
    await page.goto(`/agents/${agentId}/guardrails`);
    await page.getByLabel("Token budget").fill("12");
    await expect(page.getByText("Between 1,000 and 10,000,000.")).toBeVisible();
    await expect(page.getByRole("button", { name: /Save as v/ })).toBeDisabled();
  });

  test("study a topic publishes what was learned", async ({ page }) => {
    await page.goto(`/agents/${agentId}`);
    await page.getByRole("button", { name: "Study" }).click();
    await page.getByLabel("Topic").fill("Year-end close checklist");
    await page.getByRole("button", { name: "Start studying" }).click();
    await expect(page).toHaveURL(`/agents/${agentId}/education`);
    await expect(page.getByText(`What ${name} learned`)).toBeVisible({ timeout: 60_000 });
  });
});
