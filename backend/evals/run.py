"""Verifier accuracy eval.

Runs the Runtime graph's claim judge (the same prompt and schema `verify` uses) against
evals/claims.jsonl and reports accuracy, per-label precision/recall, and the confusion matrix.

    uv run python -m evals.run                     # uses VERIFIER_MODEL / configured provider
    uv run python -m evals.run --ci                # exit 1 if accuracy < --min-accuracy
    uv run python -m evals.run --json report.json  # machine-readable report

With --ci and no reachable model provider, the run is reported as skipped (exit 0) so CI
without model access still exercises the harness; set EVAL_REQUIRE_PROVIDER=true to fail.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from pydantic import BaseModel, ConfigDict

from agent_factory.compat import run
from agent_factory.config import get_settings
from agent_factory.errors import AgentFactoryError, ConfigError
from agent_factory.providers.llm import generate_structured
from agent_factory.providers.registry import Providers, build_providers
from agent_factory.runtime import prompts
from agent_factory.schemas.runtime import ClaimJudgement, ClaimLabel
from agent_factory.usage import UsageMeter

DATASET = Path(__file__).with_name("claims.jsonl")
LABELS = [label.value for label in ClaimLabel]


class Evidence(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str
    url: str
    text: str


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    claim: str
    expected: ClaimLabel
    evidence: list[Evidence]


@dataclass
class Outcome:
    case: Case
    predicted: ClaimLabel | None
    error: str | None
    seconds: float


def load_cases(path: Path = DATASET) -> list[Case]:
    return [
        Case.model_validate_json(line)
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


async def judge(providers: Providers, case: Case, meter: UsageMeter) -> Outcome:
    evidence = [
        {"id": f"E{i + 1}", "origin": "knowledge", "url": e.url, "title": e.title, "text": e.text}
        for i, e in enumerate(case.evidence)
    ]
    started = time.monotonic()
    try:
        result = await generate_structured(
            providers.llm,
            prompts.judge_claim(claim=case.claim, evidence=evidence),
            ClaimJudgement,
            model=providers.verifier_model,
            meter=meter,
            max_tokens=600,
            temperature=0.0,
        )
    except AgentFactoryError as exc:
        return Outcome(case, None, str(exc), time.monotonic() - started)
    return Outcome(case, result.label, None, time.monotonic() - started)


def summarise(outcomes: list[Outcome], *, model: str) -> dict[str, Any]:
    confusion: dict[str, Counter[str]] = {label: Counter() for label in LABELS}
    correct = 0
    for outcome in outcomes:
        predicted = outcome.predicted.value if outcome.predicted else "error"
        confusion[outcome.case.expected.value][predicted] += 1
        correct += int(outcome.predicted is outcome.case.expected)
    per_label = {}
    for label in LABELS:
        tp = confusion[label][label]
        predicted_as = sum(confusion[e][label] for e in LABELS)
        actual = sum(confusion[label].values())
        per_label[label] = {
            "precision": round(tp / predicted_as, 3) if predicted_as else None,
            "recall": round(tp / actual, 3) if actual else None,
            "support": actual,
        }
    return {
        "model": model,
        "cases": len(outcomes),
        "accuracy": round(correct / len(outcomes), 3) if outcomes else 0.0,
        "errors": sum(1 for o in outcomes if o.error),
        "per_label": per_label,
        "confusion": {k: dict(v) for k, v in confusion.items()},
        "mean_seconds": round(sum(o.seconds for o in outcomes) / max(len(outcomes), 1), 2),
        "misses": [
            {
                "id": o.case.id,
                "expected": o.case.expected.value,
                "predicted": o.predicted.value if o.predicted else o.error,
            }
            for o in outcomes
            if o.predicted is not o.case.expected
        ],
    }


async def provider_reachable(providers: Providers) -> bool:
    settings = get_settings()
    if settings.llm_provider != "ollama":
        return True
    try:
        response = await providers.http.get(f"{settings.ollama_base_url.rstrip('/')}/api/tags", timeout=5)
    except httpx.HTTPError:
        return False
    if not response.is_success:
        return False
    names = {m.get("name", "") for m in response.json().get("models", [])}
    model = providers.verifier_model
    return model in names or f"{model}:latest" in names


async def main_async(args: argparse.Namespace) -> int:
    settings = get_settings()
    cases = load_cases()
    if args.limit:
        cases = cases[: args.limit]
    try:
        providers = build_providers(settings, redis=None, credentials={})
    except ConfigError as exc:
        return _skip(args, f"provider not configured: {exc}")
    try:
        if not await provider_reachable(providers):
            return _skip(args, f"verifier model '{providers.verifier_model}' is not available")
        meter = UsageMeter(
            token_budget=10_000_000,
            cost_budget_usd=settings.research_cost_budget_usd,
            cost_input_per_mtok=settings.llm_cost_input_per_mtok,
            cost_output_per_mtok=settings.llm_cost_output_per_mtok,
        )
        semaphore = asyncio.Semaphore(args.concurrency)

        async def bounded(case: Case) -> Outcome:
            async with semaphore:
                return await judge(providers, case, meter)

        outcomes = await asyncio.gather(*(bounded(c) for c in cases))
    finally:
        await providers.aclose()

    report = summarise(list(outcomes), model=providers.verifier_model)
    report["tokens"] = meter.tokens
    print(json.dumps(report, indent=2))
    if args.json:
        await asyncio.to_thread(Path(args.json).write_text, json.dumps(report, indent=2), encoding="utf-8")
    if args.ci and report["accuracy"] < args.min_accuracy:
        print(f"::error::verifier accuracy {report['accuracy']} is below {args.min_accuracy}")
        return 1
    return 0


def _skip(args: argparse.Namespace, reason: str) -> int:
    message = f"verifier eval skipped: {reason}"
    if args.ci and os.environ.get("EVAL_REQUIRE_PROVIDER", "").lower() == "true":
        print(f"::error::{message}")
        return 1
    print(f"::notice::{message}" if args.ci else message)
    cases = load_cases()
    print(f"dataset OK: {len(cases)} cases, labels {dict(Counter(c.expected.value for c in cases))}")
    return 0


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--ci", action="store_true")
    parser.add_argument(
        "--min-accuracy", type=float, default=float(os.environ.get("EVAL_MIN_ACCURACY", "0.7"))
    )
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--json")
    sys.exit(run(main_async(parser.parse_args())))


if __name__ == "__main__":
    main()
