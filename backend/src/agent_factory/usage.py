"""Token and cost metering with hard budget enforcement."""

from __future__ import annotations

from dataclasses import dataclass

from agent_factory.errors import BudgetExceededError
from agent_factory.providers.protocols import LLMUsage


@dataclass
class UsageMeter:
    """Counts usage for one run. `check()` before a call; `record()` after it."""

    token_budget: int
    cost_budget_usd: float
    cost_input_per_mtok: float
    cost_output_per_mtok: float
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def tokens(self) -> int:
        return self.input_tokens + self.output_tokens

    @property
    def cost_usd(self) -> float:
        return (
            self.input_tokens * self.cost_input_per_mtok + self.output_tokens * self.cost_output_per_mtok
        ) / 1_000_000

    def record(self, usage: LLMUsage) -> None:
        self.input_tokens += usage.input_tokens
        self.output_tokens += usage.output_tokens

    def check(self) -> None:
        if self.tokens >= self.token_budget:
            raise BudgetExceededError("token", self.tokens, self.token_budget)
        if self.cost_budget_usd > 0 and self.cost_usd >= self.cost_budget_usd:
            raise BudgetExceededError("cost", round(self.cost_usd, 4), self.cost_budget_usd)

    def snapshot(self) -> dict[str, float]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cost_usd": round(self.cost_usd, 6),
        }

    def restore(self, snapshot: dict[str, float]) -> None:
        self.input_tokens = int(snapshot.get("input_tokens", 0))
        self.output_tokens = int(snapshot.get("output_tokens", 0))
