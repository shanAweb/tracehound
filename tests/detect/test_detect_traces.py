"""Self time from traces: normal scores, ``detect_events`` and whole simulated incidents."""

from pathlib import Path

import numpy as np
import numpy.typing as npt
import pytest

from tracehound import load
from tracehound.detect import Anomaly, DetectConfig, detect
from tracehound.detect.baseline import normal_scores
from tracehound.detect.traces import detect_events
from tracehound.sim import Fault, System

S = 1_000_000_000
CONFIG = DetectConfig()


def events(values: npt.NDArray[np.float64], gap_s: float = 0.5) -> list[Anomaly]:
    """Run ``detect_events`` on one event every ``gap_s``; the first third is the baseline."""
    timestamps = (np.arange(len(values)) * gap_s * S).astype(np.int64)
    n = len(values)
    return detect_events(
        "svc", "self_time_ms", timestamps, values, baseline_end_ns=int(n * gap_s * S / 3),
        window_ns=(0, int(n * gap_s * S)), config=CONFIG,
    ) or []  # fmt: skip


def bimodal(n: int, rng: np.random.Generator) -> npt.NDArray[np.float64]:
    """80% fast requests, 20% slow ones (a cache miss), each lognormal."""
    fast = rng.lognormal(np.log(10.0), 0.25, n)
    return np.where(rng.random(n) < 0.2, 3 * fast, fast)


def test_normal_scores_are_standard_normal_under_no_change_for_any_shape() -> None:
    rng = np.random.default_rng(0)
    reference, later = bimodal(3000, rng), bimodal(3000, rng)
    z = normal_scores(later, reference)
    assert abs(z.mean()) < 0.05 and abs(z.std() - 1) < 0.05
    # Only ranks matter, so any increasing transform gives the same scores.
    assert np.array_equal(z, normal_scores(np.log(later), np.log(reference)))


def test_bimodal_noise_raises_no_alarm() -> None:
    # Robust z-scores of this shape raised false alarms in 24% of 600-point series.
    rng = np.random.default_rng(1)
    assert sum(bool(events(bimodal(600, rng))) for _ in range(200)) == 0


def test_a_step_is_found_with_the_gap_it_happened_in() -> None:
    x = np.random.default_rng(2).lognormal(np.log(6.0), 0.25, 900)
    x[500:] *= 2
    (a,) = events(x)
    assert (a.onset_ns, a.resolution_ns, a.end_ns) == (int(499 * 0.5 * S), S // 2, 450 * S)
    assert a.baseline == pytest.approx(6.0, rel=0.05) and a.observed == pytest.approx(12, rel=0.05)
    assert (a.source, a.direction) == ("traces", "up") and a.evidence >= 7


def test_a_shift_that_ends_is_reported_with_the_next_normal_event() -> None:
    x = np.random.default_rng(3).lognormal(np.log(6.0), 0.25, 900)
    x[450:600] *= 2
    (a,) = events(x)
    assert (a.onset_ns, a.end_ns) == (int(449 * 0.5 * S), 300 * S)


def test_a_long_shift_is_dated_from_its_start_not_its_strongest_stretch() -> None:
    # Scored with the baseline term, the dense burst at 300-325 s beats the whole x1.3 shift.
    x = np.random.default_rng(0).lognormal(np.log(6.0), 0.25, 900)
    x[300:] *= 1.3
    x[600:650] *= 3
    (a,) = events(x)
    assert abs(a.onset_ns - 150 * S) <= 2 * S and a.end_ns == 450 * S


def test_small_or_downward_changes_are_not_reported() -> None:
    rng = np.random.default_rng(4)
    tiny = rng.lognormal(np.log(6.0), 0.05, 900)
    tiny[400:] *= 1.05  # clear evidence, but below the 10% minimum effect
    faster = rng.lognormal(np.log(6.0), 0.25, 900)
    faster[400:] /= 2
    assert events(tiny) == [] and events(faster) == []


def test_too_few_baseline_events_is_skipped_not_guessed() -> None:
    result = detect_events(
        "svc", "self_time_ms", np.arange(30, dtype=np.int64) * S, np.ones(30),
        baseline_end_ns=5 * S, window_ns=(0, 30 * S), config=CONFIG,
    )  # fmt: skip
    assert result is None


def test_a_regression_in_a_service_that_calls_others_is_found(tmp_path: Path) -> None:
    # cart's own work is 6 ms of its 46 ms total: x1.3 moves its total latency by only ~4%.
    fault = Fault("regression", "cart", at=300.3)
    run = System.example("shop").run(duration="10m", rps=50, seed=21, faults=[fault])
    incident = load(run.save(tmp_path))
    (found,) = detect(incident).anomalies
    assert (found.service, found.signal, found.source) == ("cart", "self_time_ms", "traces")
    assert found.observed / found.baseline == pytest.approx(1.3, abs=0.1)
    assert abs(found.onset_ns - incident.ground_truth.faults[0].start_ns) < 5 * S  # type: ignore[union-attr]
    assert detect(incident, DetectConfig(trace_signals=False)).anomalies == ()
