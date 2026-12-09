"""``compare``: what fails a check and what does not, on hand-made run summaries."""

import math
import random
import statistics

import pytest

from tracehound.regression import MIN_CHANGE, Check, RunSummary, compare

SERVICES = ("frontend", "auth", "cart", "checkout", "payments", "payments-db")


def run(seed: int, **changes: float) -> RunSummary:
    """A run summary with about 1% run-to-run noise; ``changes`` multiply one service's values,
    e.g. ``cart=1.3``; ``errors`` sets every service's error rate."""
    rng = random.Random(seed)
    values: dict[tuple[str, str], float] = {}
    for i, service in enumerate(SERVICES):
        level = 10.0 * (i + 1) * changes.get(service.replace("-", "_"), 1.0)
        for signal in ("latency_p50_ms", "latency_p95_ms", "self_time_ms"):
            values[(service, signal)] = level * rng.gauss(1.0, 0.01)
        values[(service, "throughput_rps")] = 50.0 * rng.gauss(1.0, 0.01)
        values[(service, "error_rate")] = changes.get("errors", 0.001) + rng.gauss(0, 0.0002)
    return RunSummary(None, values, SERVICES, SERVICES)


BASELINE = [run(s) for s in (1, 2, 3)]


def regressed(checks: tuple[Check, ...]) -> set[tuple[str, str]]:
    return {(c.service, c.signal) for c in checks if c.regressed}


def test_a_clean_run_passes_every_check() -> None:
    checks = compare(run(9), BASELINE)
    assert len(checks) == 6 * 5 and regressed(checks) == set()


def test_a_service_30_percent_slower_fails_its_latency_and_self_time_checks() -> None:
    checks = compare(run(9, cart=1.3), BASELINE)
    assert regressed(checks) == {("cart", s) for s in ("latency_p50_ms", "latency_p95_ms",
                                                         "self_time_ms")}  # fmt: skip
    (worst,) = [c for c in checks if (c.service, c.signal) == ("cart", "self_time_ms")]
    assert worst.change == pytest.approx(0.3, abs=0.03) and worst.p_holm < 1e-6


def test_a_real_but_small_change_is_significant_and_still_passes() -> None:
    checks = compare(run(9, cart=1.03), BASELINE)
    small = next(c for c in checks if c.service == "cart" and c.signal == "self_time_ms")
    assert small.change < MIN_CHANGE["self_time_ms"][1] and not small.material
    assert regressed(checks) == set()


def test_errors_fail_by_absolute_points_and_traffic_by_a_relative_drop() -> None:
    assert ("cart", "error_rate") in regressed(compare(run(9, errors=0.02), BASELINE))
    drop = run(9)
    drop.values[("cart", "throughput_rps")] = 30.0  # -40%
    assert regressed(compare(drop, BASELINE)) == {("cart", "throughput_rps")}


def test_only_checks_present_everywhere_are_compared_and_two_baseline_runs_are_needed() -> None:
    partial = run(4)
    del partial.values[("cart", "self_time_ms")]  # e.g. untraced in one baseline run
    checks = compare(run(9), [*BASELINE[:2], partial])
    assert ("cart", "self_time_ms") not in {(c.service, c.signal) for c in checks}
    with pytest.raises(ValueError, match="at least 2 baseline runs"):
        compare(run(9), BASELINE[:1])


def one_check(before: list[float], after: float) -> Check:
    """A single latency check: no other check to moderate it with."""
    key = ("cart", "latency_p50_ms")
    runs = [RunSummary(None, {key: v}, ("cart",), ()) for v in before]
    (check,) = compare(RunSummary(None, {key: after}, ("cart",), ()), runs)
    return check


def test_the_test_is_one_sided_and_allows_for_the_candidates_own_noise() -> None:
    better, worse = one_check([10.0, 10.2, 9.8], 7.0), one_check([10.0, 10.2, 9.8], 11.0)
    assert better.p > 0.5 and not better.regressed and worse.p < 0.5
    logs = [math.log(v) for v in (10.0, 10.2, 9.8)]
    spread = statistics.variance(logs) * (1 + 1 / 3)  # a new run varies as much as each old one
    assert worse.t == pytest.approx((math.log(11.0) - statistics.mean(logs)) / math.sqrt(spread))
    assert worse.df == 2


def test_a_big_change_within_a_noisy_baseline_is_not_a_regression() -> None:
    noisy = one_check([10.0, 20.0, 30.0], 22.0)  # +10%: material, but well within the spread
    assert noisy.material and noisy.p_holm > 0.05 and not noisy.regressed
