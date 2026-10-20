import AxeBuilder from "@axe-core/playwright";
import { expect, type Page, test } from "@playwright/test";

import { commissionAgent, uniqueName } from "./fixtures";

/** WCAG 2.2 A/AA audit of every console screen, in both themes. */
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa", "wcag22aa"];

/** An educated agent to audit; commissions one on a fresh stack (e.g. in CI). */
async function educatedAgentId(page: Page): Promise<string> {
  const response = await page.request.get("/api/agents");
  const agents = (await response.json()) as { id: string; persona_version: number }[];
  const ready = agents.find((a) => a.persona_version > 0);
  if (ready) return ready.id;
  const id = await commissionAgent(page, uniqueName("Audit"));
  await page.keyboard.press("Escape");
  return id;
}

for (const scheme of ["light", "dark"] as const) {
  test.describe(`${scheme} theme`, () => {
    test.use({ colorScheme: scheme });

    test("every screen passes axe WCAG 2.2 AA", async ({ page }) => {
      test.setTimeout(240_000); // 12 screens, each settled and audited
      const agentId = await educatedAgentId(page);
      const screens = [
        "/",
        "/agents/new",
        `/agents/${agentId}`,
        `/agents/${agentId}/education`,
        `/agents/${agentId}/persona`,
        `/agents/${agentId}/guardrails`,
        `/agents/${agentId}/knowledge`,
        `/agents/${agentId}/skills`,
        "/skills",
        "/approvals",
        "/activity",
        "/settings",
      ];
      const failures: string[] = [];
      for (const path of screens) {
        await page.goto(path);
        await expect(page.getByRole("main")).toBeVisible();
        await page.waitForLoadState("networkidle");
        // Let entrance animations settle so contrast is measured on final colours.
        await page.waitForTimeout(900);
        const results = await new AxeBuilder({ page }).withTags(TAGS).analyze();
        const summary = results.violations.map(
          (v) =>
            `${v.id} (${v.impact}): ${v.nodes
              .map((n) => n.target.join(" "))
              .slice(0, 3)
              .join(" | ")}`,
        );
        failures.push(...summary.map((line) => `${path}: ${line}`));
      }
      expect(failures, `axe violations in ${scheme} theme`).toEqual([]);
    });
  });
}

test("login screen passes axe WCAG 2.2 AA", async ({ browser }) => {
  const context = await browser.newContext({ storageState: { cookies: [], origins: [] } });
  const page = await context.newPage();
  await page.goto("/login");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  await page.waitForTimeout(900);
  const results = await new AxeBuilder({ page }).withTags(TAGS).analyze();
  expect(results.violations.map((v) => v.id)).toEqual([]);
  await context.close();
});
