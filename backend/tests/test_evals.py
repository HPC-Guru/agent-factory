"""The eval dataset is well-formed and the scorer computes the right numbers."""

from __future__ import annotations

from collections import Counter

from agent_factory.schemas.runtime import ClaimLabel
from evals.run import Outcome, load_cases, summarise


def test_dataset_is_balanced_and_valid() -> None:
    cases = load_cases()
    counts = Counter(c.expected for c in cases)
    assert len(cases) >= 24
    assert min(counts.values()) >= 6
    assert len({c.id for c in cases}) == len(cases)


def test_summary_scores_accuracy_and_confusion() -> None:
    cases = load_cases()[:3]
    outcomes = [
        Outcome(cases[0], cases[0].expected, None, 1.0),
        Outcome(cases[1], ClaimLabel.SUPPORTED, None, 1.0),
        Outcome(cases[2], None, "timeout", 1.0),
    ]
    report = summarise(outcomes, model="m")
    assert report["accuracy"] == round(1 / 3, 3)
    assert report["errors"] == 1
    assert report["confusion"]["contradicted"]["supported"] == 1
    assert [m["id"] for m in report["misses"]] == [cases[1].id, cases[2].id]
