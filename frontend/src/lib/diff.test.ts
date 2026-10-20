import { describe, expect, it } from "vitest";

import { diffLists, diffWords, displayValue, humanizeField } from "@/lib/diff";

describe("diffWords", () => {
  it("marks inserted and deleted words and keeps the rest", () => {
    const tokens = diffWords("Precise and calm.", "Warm, precise and calm.");
    const added = tokens.filter((t) => t.type === "add").map((t) => t.text.trim());
    expect(added.join(" ")).toContain("Warm,");
    expect(
      tokens
        .filter((t) => t.type === "same")
        .map((t) => t.text)
        .join(""),
    ).toContain("and calm.");
  });

  it("rebuilds both sides exactly", () => {
    const before = "Reconcile monthly and keep receipts.";
    const after = "Reconcile weekly and keep all receipts.";
    const tokens = diffWords(before, after);
    expect(
      tokens
        .filter((t) => t.type !== "add")
        .map((t) => t.text)
        .join(""),
    ).toBe(before);
    expect(
      tokens
        .filter((t) => t.type !== "del")
        .map((t) => t.text)
        .join(""),
    ).toBe(after);
  });

  it("handles empty sides", () => {
    expect(diffWords("", "new")).toEqual([{ type: "add", text: "new" }]);
    expect(diffWords("old", "")).toEqual([{ type: "del", text: "old" }]);
  });
});

describe("diffLists / displayValue / humanizeField", () => {
  it("diffs string lists", () => {
    expect(diffLists(["a", "b"], ["b", "c"])).toEqual({ removed: ["a"], added: ["c"], kept: ["b"] });
  });

  it("renders structured values as readable lines", () => {
    expect(displayValue([{ statement: "Reconcile monthly", citation_ids: ["S1"] }])).toEqual(["Reconcile monthly"]);
    expect(displayValue({ run_token_budget: 1000 })).toEqual(["run_token_budget: 1000"]);
    expect(displayValue(null)).toBe("");
  });

  it("humanizes field paths", () => {
    expect(humanizeField("budgets.run_token_budget")).toBe("Budgets run token budget");
  });
});
