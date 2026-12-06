"""Realism settings for the benchmark, the cause among several faults, and the timing rule."""

import pytest

from tracehound.bench.baselines import timely_rank
from tracehound.bench.realism import QUEUE_LIMIT_MS, SETTINGS, SKEW_MS, realism_for
from tracehound.bench.scenarios import make_scenarios, planted_cause, simulate
from tracehound.detect import Anomaly, Direction
from tracehound.ingest import GroundTruth, PlantedFault
from tracehound.sim import Realism, example

SHOP = example("shop")


def test_each_setting_turns_on_its_own_knob() -> None:
    knobs = {s: realism_for(s, 5, SHOP, "cart", 600.0) for s in SETTINGS}
    assert knobs["clean"] == (Realism(queue_limit_ms=QUEUE_LIMIT_MS), ())
    assert knobs["skew"][0].clock_skew_ms == SKEW_MS
    assert knobs["parallel"][0].parallel_calls and knobs["queueing"][0].queueing
    assert len(knobs["untraced"][0].untraced) == 1 and knobs["untraced"][1] == ()
    assert len(knobs["unrelated"][1]) == 1 and knobs["unrelated"][0] == knobs["clean"][0]
    every = knobs["all"][0]
    assert every == Realism(SKEW_MS, True, knobs["untraced"][0].untraced, True, QUEUE_LIMIT_MS)
    assert knobs["all"][1] == knobs["unrelated"][1]  # same choices in every setting
    with pytest.raises(ValueError, match="unknown realism setting"):
        realism_for("noisy", 5, SHOP, "cart", 600.0)  # type: ignore[arg-type]


def test_unrelated_faults_are_elsewhere_short_and_inside_the_run() -> None:
    for seed in range(200):
        realism, (fault,) = realism_for("all", seed, SHOP, "cart", 600.0)
        assert fault.service != "cart" and fault.kind in ("error", "latency")
        assert realism.untraced[0] != SHOP.entry
        assert 2 <= float(fault.duration) <= 10  # type: ignore[arg-type]
        assert fault.value <= (0.2 if fault.kind == "error" else 300)
        assert 0 <= float(fault.at) <= 600 - float(fault.duration)  # type: ignore[arg-type]
    assert realism_for("all", 1, SHOP, None, 600.0)[1] == ()  # a healthy run stays healthy


def test_realism_keeps_the_planted_fault_and_the_seed() -> None:
    clean = make_scenarios("dev", "faulted", 5)
    real = make_scenarios("dev", "faulted", 5, realism="all")
    assert [(s.seed, s.fault) for s in real] == [(s.seed, s.fault) for s in clean]
    assert all(s.realism != clean[0].realism and len(s.unrelated) == 1 for s in real)


def test_simulate_plants_the_unrelated_fault_and_applies_the_realism() -> None:
    (scenario,) = make_scenarios("dev", "faulted", 1, duration_s=60, realism="all")
    incident = simulate(scenario, rps=20, metric_interval_s=1.0)
    assert incident.ground_truth is not None and len(incident.ground_truth.faults) == 2
    assert planted_cause(scenario, incident.ground_truth) is not None
    (hidden,) = scenario.realism.untraced
    assert hidden not in incident.spans.services and hidden in incident.metrics.services


def fault(service: str, kind: str, start: int, end: int) -> PlantedFault:
    return PlantedFault(kind, service, start, end, {})


def test_planted_cause_ignores_the_unrelated_faults() -> None:
    (scenario,) = make_scenarios("dev", "faulted", 1, realism="unrelated")
    assert scenario.fault is not None
    other = scenario.unrelated[0]
    truth = GroundTruth(1, (fault(other.service, other.kind, 0, 5),
                            fault(scenario.fault.service, scenario.fault.kind, 9, 99)))  # fmt: skip
    assert planted_cause(scenario, truth) == truth.faults[1]
    assert planted_cause(scenario, None) is None


def anomaly(service: str, onset: int, end: int, signal: str = "error_rate") -> Anomaly:
    direction: Direction = "down" if signal == "throughput_rps" else "up"
    return Anomaly(service, signal, direction, onset, end, 1, 0.0, 1.0, 5.0, 9.0)


def test_the_cause_counts_only_for_an_anomaly_of_its_fault() -> None:
    cause = fault("cart", "error", 100, 200)
    early_burst = ("cart", (anomaly("cart", 10, 20),))  # right service, wrong time
    starved = ("cart", (anomaly("cart", 150, 160, "throughput_rps"),))  # a drop is not blame
    victim = ("checkout", (anomaly("checkout", 101, 300),))
    right = ("cart", (anomaly("cart", 95, 300),))  # active while the fault was
    assert timely_rank([early_burst, starved, victim, right], cause, slack_ns=10) == 4
    assert timely_rank([early_burst, victim], cause, slack_ns=10) is None
    ended_just_before = ("cart", (anomaly("cart", 10, 95),))  # 5 ns before the fault began
    assert timely_rank([ended_just_before], cause, slack_ns=4) is None
    assert timely_rank([ended_just_before], cause, slack_ns=5) == 1
