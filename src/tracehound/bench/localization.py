"""Score Localize against ground truth: where does the planted cause rank?

Every scenario goes through the same path as a user's data: simulate, save, load, then the
engine (span tree, detect, localize). Run it with ``python -m tracehound.bench.localization``.

- **Rank**: the position of the first hypothesis that names the faulted service for an anomaly
  of the fault: one active between one metric interval plus 5 s before the fault began and
  its end. Naming the right service for an unrelated burst there, at another time, does not
  count. If no hypothesis qualifies, the cause is *absent*: a miss for Top-1 and Top-3, and
  0 for the reciprocal rank.
- **Top-1 / Top-3**: share of incidents (faults that last, and faults that end) with the cause
  ranked first / in the first three. **MRR** is the mean of 1 / rank.
- **Healthy runs**: how many produce any hypothesis. With no fault, an empty result is right.
- **Rankers**: the blame walk (shipped) and two baselines on the same anomalies (``baselines``).
- **Engine time**: wall clock of span tree + detect + localize on the loaded incident, also per
  10,000 spans (the unit the specification uses).
- **Realism**: ``--realism`` adds clock skew, parallel calls, an untraced service, queueing or
  an unrelated fault, one at a time or all together (``tracehound.bench.realism``).
"""

import argparse
import json
import sys
import time
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass, field

from tracehound._format import NS_PER_S
from tracehound.bench.baselines import RANKERS, Ranker, timely_rank
from tracehound.bench.realism import SETTINGS, Setting
from tracehound.bench.scenarios import (
    Group,
    Scenario,
    Split,
    make_scenarios,
    planted_cause,
    simulate,
)
from tracehound.bench.stats import wilson
from tracehound.detect import DetectConfig, detect
from tracehound.graph import span_tree
from tracehound.localize import localize

SLACK_S = 5.0  # an anomaly may begin this long (plus one metric interval) before its fault


@dataclass(frozen=True)
class Setup:
    rps: float = 50.0
    metric_interval_s: float = 1.0
    config: DetectConfig = field(default_factory=DetectConfig)


@dataclass(frozen=True)
class Outcome:
    """One scenario, scored: the cause's rank under every ranker (None if absent or healthy)."""

    seed: int
    group: Group
    kind: str | None
    service: str | None
    ranks: dict[Ranker, int | None]
    top: str | None  # the blame walk's first hypothesis
    engine_s: float
    spans: int
    cause_traced: bool = True  # False if the realism setting hid the cause's spans


def run_scenario(scenario: Scenario, setup: Setup) -> Outcome:
    incident = simulate(scenario, rps=setup.rps, metric_interval_s=setup.metric_interval_s)
    started = time.perf_counter()
    tree = span_tree(incident.spans)
    detection = detect(incident, setup.config, tree=tree)
    hypotheses = localize(incident, detection, tree=tree).hypotheses
    engine_s = time.perf_counter() - started
    cause = planted_cause(scenario, incident.ground_truth)
    slack_ns = round((setup.metric_interval_s + SLACK_S) * NS_PER_S)
    ranks: dict[Ranker, int | None] = {}
    for name, rank in RANKERS.items():
        blamed = rank(incident, detection, tree)
        ranks[name] = timely_rank(blamed, cause, slack_ns) if cause else None
    kind, service = (cause.kind, cause.service) if cause else (None, None)
    top = hypotheses[0].service if hypotheses else None
    traced = service not in scenario.realism.untraced
    return Outcome(
        scenario.seed, scenario.group, kind, service, ranks, top, engine_s, len(incident.spans),
        traced,
    )  # fmt: skip


def _run(args: tuple[Scenario, Setup]) -> Outcome:
    return run_scenario(*args)


def run_all(scenarios: Sequence[Scenario], setup: Setup, workers: int = 1) -> list[Outcome]:
    """Score every scenario, in order. ``workers > 1`` runs them in parallel processes."""
    jobs = [(s, setup) for s in scenarios]
    if workers <= 1:
        return [_run(job) for job in jobs]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(_run, jobs, chunksize=4))


def ranking_quality(ranks: Sequence[int | None]) -> dict[str, object]:
    """Top-1, Top-3 (with 95% Wilson intervals) and MRR of the cause's ranks.

    >>> ranking_quality([1, 1, 2, None])["mrr"]
    0.625
    """
    n = len(ranks)
    top1 = sum(r == 1 for r in ranks)
    top3 = sum(r is not None and r <= 3 for r in ranks)
    return {
        "incidents": n,
        "top1": top1,
        "top1_ci95": [round(v, 3) for v in wilson(top1, n)],
        "top3": top3,
        "top3_ci95": [round(v, 3) for v in wilson(top3, n)],
        "mrr": round(sum(1 / r for r in ranks if r) / n, 3),
        "absent": sum(r is None for r in ranks),
    }


def summarize(outcomes: Sequence[Outcome]) -> dict[str, object]:
    """Ranking quality per ranker (all incidents, and the walk by group and kind), healthy
    runs with a hypothesis, and engine time."""
    result: dict[str, object] = {}
    incidents = [o for o in outcomes if o.group != "healthy"]
    if incidents:
        result["rankers"] = {
            name: ranking_quality([o.ranks[name] for o in incidents]) for name in RANKERS
        }
        top1_by: dict[str, str] = {}
        for key in sorted({o.group for o in incidents}) + sorted({o.kind or "" for o in incidents}):
            rows = [o for o in incidents if key in (o.group, o.kind)]
            top1_by[key] = f"{sum(o.ranks['walk'] == 1 for o in rows)}/{len(rows)}"
        for key, traced in (("cause traced", True), ("cause untraced", False)):
            rows = [o for o in incidents if o.cause_traced is traced]
            if rows and any(not o.cause_traced for o in incidents):
                top1_by[key] = f"{sum(o.ranks['walk'] == 1 for o in rows)}/{len(rows)}"
        result["walk_top1_by"] = top1_by
        missed = Counter(
            f"{o.kind} {o.service} -> {o.top or 'nothing'}"
            for o in incidents
            if o.ranks["walk"] != 1
        )
        result["walk_missed"] = dict(sorted(missed.items()))
    healthy = [o for o in outcomes if o.group == "healthy"]
    if healthy:
        flagged = sum(o.top is not None for o in healthy)
        result["healthy"] = {
            "runs": len(healthy),
            "with_hypothesis": flagged,
            "with_hypothesis_ci95": [round(v, 3) for v in wilson(flagged, len(healthy))],
        }
    times = sorted(o.engine_s for o in outcomes)
    per_10k = sorted(o.engine_s * 10_000 / max(o.spans, 1) for o in outcomes)
    if times:
        result["engine_ms_median"] = round(1000 * times[len(times) // 2], 1)
        result["engine_ms_per_10k_spans_median"] = round(1000 * per_10k[len(per_10k) // 2], 1)
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tracehound.bench.localization")
    parser.add_argument("--split", choices=["dev", "test"], default="test")
    parser.add_argument("--healthy", type=int, default=100)
    parser.add_argument("--faulted", type=int, default=100)
    parser.add_argument("--ending", type=int, default=60)
    parser.add_argument("--duration", type=float, default=600.0, help="seconds per run")
    parser.add_argument("--interval", type=float, default=1.0, help="metric interval, seconds")
    parser.add_argument("--workers", type=int, default=1)
    parser.add_argument("--metrics-only", action="store_true", help="no signals from traces")
    parser.add_argument("--realism", choices=SETTINGS, default="clean")
    args = parser.parse_args(argv)
    split: Split = args.split
    realism: Setting = args.realism
    counts: dict[Group, int] = {"healthy": args.healthy, "faulted": args.faulted}
    counts["ending"] = args.ending
    scenarios: list[Scenario] = []
    for group, count in counts.items():
        scenarios += make_scenarios(split, group, count, duration_s=args.duration, realism=realism)
    config = DetectConfig(trace_signals=not args.metrics_only)
    setup = Setup(metric_interval_s=args.interval, config=config)
    outcomes = run_all(scenarios, setup, args.workers)
    report = {"split": split, "realism": realism, "setup": asdict(setup), **summarize(outcomes)}
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
