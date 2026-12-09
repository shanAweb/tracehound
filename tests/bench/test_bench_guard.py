"""The Guard benchmark: deterministic cases, one scored group, and the summary."""

from dataclasses import replace

import pytest

from tracehound.bench import guard as bench
from tracehound.bench.guard import GuardOutcome, cases, run_case, summarize
from tracehound.regression import GuardResult, Suspect


def test_cases_are_deterministic_and_pick_a_service_at_random() -> None:
    first, again = cases("dev", 40), cases("dev", 40)
    assert first == again and len({c.service for c in first}) >= 6
    assert cases("test", 3)[0].split == "test"


def test_a_group_fails_the_regressed_run_and_names_the_service() -> None:
    case = next(c for c in cases("dev", 40) if c.service == "payments-db")
    outcome = run_case(replace(case, duration_s=120.0))
    assert not outcome.clean_failed and outcome.regressed_failed and outcome.named_first


def test_the_summary_counts_false_positives_recall_and_naming() -> None:
    rows = [GuardOutcome(0, "cart", False, True, True, ()),
            GuardOutcome(1, "cart", True, True, False, ("auth error_rate",)),
            GuardOutcome(2, "auth", False, False, False, ())]  # fmt: skip
    found = summarize(rows)
    assert (found["false_positives"], found["recall"], found["named_first"]) == (1, 2, 1)
    assert found["recall_by_service"] == {"auth": "0/1", "cart": "2/2"}
    assert found["false_positive_checks"] == ["auth error_rate"]


def test_naming_counts_only_the_first_suspect(monkeypatch: pytest.MonkeyPatch) -> None:
    case = replace(next(c for c in cases("dev", 40) if c.service == "cart"), duration_s=30.0)
    suspects = (Suspect("payments-db", 0.6, ()), Suspect("cart", 0.4, ()))
    found = iter([GuardResult(None, (), 0.05, (), ()), GuardResult(None, (), 0.05, (), suspects)])
    monkeypatch.setattr(bench, "guard", lambda candidate, baseline: next(found))
    outcome = bench.run_case(case)
    assert outcome.regressed_failed and not outcome.named_first
