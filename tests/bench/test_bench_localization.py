"""The localization scorer and its baseline rankers, on small fast runs."""

import json
from dataclasses import replace
from pathlib import Path

import pytest

from tracehound import load
from tracehound.bench.baselines import Ranker, by_reversed_walk
from tracehound.bench.localization import Outcome, Setup, main, ranking_quality, run_all, summarize
from tracehound.bench.scenarios import make_scenarios
from tracehound.bench.summary import verdicts
from tracehound.detect import Anomaly, detect
from tracehound.graph import span_tree
from tracehound.sim import Fault, System

S = 1_000_000_000


def test_ranking_quality_counts_ranks_and_absent_causes() -> None:
    quality = ranking_quality([1, 1, 3, 4, None])
    assert {k: quality[k] for k in ("incidents", "top1", "top3", "absent")} == {
        "incidents": 5, "top1": 2, "top3": 3, "absent": 1,
    }  # fmt: skip
    assert quality["mrr"] == round((1 + 1 + 1 / 3 + 1 / 4) / 5, 3)
    assert quality["top1_ci95"] == [0.118, 0.769]


def test_scoring_a_small_mixed_set() -> None:
    faulted = [s for s in make_scenarios("dev", "faulted", 12, duration_s=180)
               if s.fault and s.fault.kind in ("latency", "error")][:3]  # fmt: skip
    scenarios = [*make_scenarios("dev", "healthy", 2, duration_s=180), *faulted]
    outcomes = run_all(scenarios, Setup(rps=40))
    assert [o.seed for o in outcomes] == [s.seed for s in scenarios]
    for o in outcomes[2:]:
        assert o.ranks["walk"] == 1 and o.top == o.service, o
        assert o.engine_s > 0 and o.spans > 0
    report = summarize(outcomes)
    assert report["healthy"] == {
        "runs": 2, "with_hypothesis": 0, "with_hypothesis_ci95": [0.0, 0.658],
    }  # fmt: skip
    rankers = report["rankers"]
    assert isinstance(rankers, dict) and set(rankers) == {"walk", "onset", "reversed"}
    assert rankers["walk"]["top1"] == 3


def test_summarize_lists_misses_by_group_and_kind() -> None:
    def outcome(group: str, kind: str, rank: int | None, top: str | None) -> Outcome:
        ranks = {"walk": rank, "onset": rank, "reversed": None}
        return Outcome(1, group, kind, "cart", ranks, top, 0.05, 10_000)  # type: ignore[arg-type]

    report = summarize(
        [
            outcome("faulted", "latency", 1, "cart"),
            outcome("ending", "latency", 2, "checkout"),
            outcome("faulted", "regression", None, None),
        ]
    )
    assert report["walk_top1_by"] == {"ending": "0/1", "faulted": "1/2", "latency": "1/2",
                                      "regression": "0/1"}  # fmt: skip
    assert report["walk_missed"] == {"latency cart -> checkout": 1, "regression cart -> nothing": 1}
    assert report["engine_ms_median"] == 50.0 and report["engine_ms_per_10k_spans_median"] == 50.0


def test_command_line_prints_json(capsys: pytest.CaptureFixture[str]) -> None:
    args = ["--split", "dev", "--healthy", "1", "--faulted", "0", "--ending", "0"]
    assert main([*args, "--duration", "120", "--metrics-only", "--realism", "skew"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["split"] == "dev" and report["healthy"]["runs"] == 1
    assert report["setup"]["config"]["trace_signals"] is False and "rankers" not in report
    assert report["realism"] == "skew"


def test_summarize_splits_by_whether_the_cause_was_traced() -> None:
    def outcome(rank: int | None, traced: bool) -> Outcome:
        ranks = {"walk": rank, "onset": rank, "reversed": rank}
        return Outcome(1, "faulted", "error", "cart", ranks, "cart", 0.05, 9, traced)  # type: ignore[arg-type]

    by = summarize([outcome(1, True), outcome(2, False), outcome(1, False)])["walk_top1_by"]
    assert isinstance(by, dict)
    assert (by["cause traced"], by["cause untraced"]) == ("1/1", "1/2")
    assert "cause untraced" not in summarize([outcome(1, True)])["walk_top1_by"]  # type: ignore[operator]


def test_the_reversed_baseline_walks_with_the_same_time_coverage(tmp_path: Path) -> None:
    run = System.example("shop").run(duration="6m", rps=50, seed=21,
                                     faults=[Fault("latency", "auth", at=150.3)])  # fmt: skip
    incident = load(run.save(tmp_path))
    detection = detect(incident)
    start = incident.meta.start_ns
    # Reversed, the walk goes from auth (slow for 210 s) to its caller frontend. Replace
    # frontend's anomalies with a 4 s blip: it can take only 4 s worth of auth's blame.
    blip = Anomaly("frontend", "latency_p95_ms", "up", start + 200 * S, start + 204 * S, S,
                   50.0, 80.0, 6.0, 7.9)  # fmt: skip
    kept = tuple(a for a in detection.anomalies if a.service != "frontend")
    ranked = by_reversed_walk(incident, replace(detection, anomalies=(*kept, blip)),
                              span_tree(incident.spans))  # fmt: skip
    assert [service for service, _ in ranked] == ["auth", "frontend"]


def test_verdicts_count_false_incidents_and_incidents_not_called_one() -> None:
    def outcome(group: str, verdict: str, rank: int | None) -> Outcome:
        ranks: dict[Ranker, int | None] = {"walk": rank, "onset": rank, "reversed": rank}
        return Outcome(1, group, None, None, ranks, None, 0.1, 10, True, verdict)  # type: ignore[arg-type]

    found = verdicts([
        outcome("healthy", "weak", None), outcome("healthy", "incident", None),
        outcome("healthy", "none", None), outcome("faulted", "incident", 1),
        outcome("ending", "weak", 2), outcome("faulted", "none", None),
        outcome("faulted", "weak", None),
    ])  # fmt: skip
    healthy = {"incident": 1, "weak": 1, "none": 1, "incident_ci95": [0.061, 0.792]}
    assert found["healthy"] == healthy
    assert found["incidents"] == {
        "incident": 1,
        "weak": 2,
        "none": 1,
        "incident_ci95": [0.046, 0.699],
    }
    # Only the weak one whose cause was ranked (2nd), not those whose cause was never found.
    assert found["cause_ranked_but_not_incident"] == 1
