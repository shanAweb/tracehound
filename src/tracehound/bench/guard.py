"""Score Guard against planted regressions: does it fail the bad runs, pass the good ones, and
name the right service? Run it with ``python -m tracehound.bench.guard``.

Each *group* is one system and its baseline: ``--baseline-runs`` healthy runs, a clean candidate
(another healthy run: failing it is a false positive) and a regressed candidate (a run where one
random service's own work takes 1.3x as long from the start: passing it is a miss). Every run
is a 10 min ``shop`` load test at 50 rps, saved and loaded like a user's data.

- **False-positive rate**: clean candidates that failed. **Recall**: regressed ones that failed.
- **Named first**: regressed candidates whose most likely cause is the regressed service.
- **Realism**: the system's settings (which service is untraced, parallel calls, queueing) are
  the same for every run of a group; clock offsets and unrelated transient faults are drawn
  per run, as they would differ between load tests.
"""

import argparse
import json
import random
import sys
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from dataclasses import asdict, dataclass

from tracehound.bench.realism import SETTINGS, Setting, realism_for
from tracehound.bench.scenarios import SPLIT_OFFSET, Group, Scenario, Split, simulate
from tracehound.bench.stats import wilson
from tracehound.ingest import Incident
from tracehound.regression import guard
from tracehound.sim import Fault, example

GROUP_OFFSET = 400_000  # guard seeds: split offset + this + 10 x group + run
SHOP = example("shop")


@dataclass(frozen=True)
class GuardCase:
    split: Split
    group: int
    service: str  # where the regressed candidate's regression is
    setting: Setting
    baseline_runs: int
    metric_interval_s: float
    duration_s: float = 600.0


@dataclass(frozen=True)
class GuardOutcome:
    group: int
    service: str
    clean_failed: bool
    regressed_failed: bool
    named_first: bool
    clean_regressions: tuple[str, ...]  # "service signal" of a clean candidate's failed checks


def cases(split: Split, groups: int, setting: Setting = "clean", baseline_runs: int = 3,
          metric_interval_s: float = 1.0) -> list[GuardCase]:  # fmt: skip
    """``groups`` deterministic cases; the regressed service is uniform at random."""
    found = []
    for g in range(groups):
        rng = random.Random(f"tracehound-guard-{split}-{g}")
        service = rng.choice(SHOP.service_names)
        found.append(GuardCase(split, g, service, setting, baseline_runs, metric_interval_s))
    return found


def run_case(case: GuardCase) -> GuardOutcome:
    first = SPLIT_OFFSET[case.split] + GROUP_OFFSET + 10 * case.group
    system, _ = realism_for(case.setting, first, SHOP, case.service, case.duration_s)

    def load_test(seed: int, regressed: bool) -> Incident:
        _, glitch = realism_for(case.setting, seed, SHOP, case.service, case.duration_s)
        fault = Fault("regression", case.service) if regressed else None
        group: Group = "faulted" if regressed else "healthy"
        scenario = Scenario(seed, group, fault, case.duration_s, system, glitch)
        return simulate(scenario, rps=50.0, metric_interval_s=case.metric_interval_s)

    baseline = [load_test(first + i, False) for i in range(case.baseline_runs)]
    clean = guard(load_test(first + 8, False), baseline)
    bad = guard(load_test(first + 9, True), baseline)
    named = bool(bad.suspects) and bad.suspects[0].service == case.service
    failed = tuple(f"{c.service} {c.signal}" for c in clean.regressions)
    return GuardOutcome(case.group, case.service, not clean.ok, not bad.ok, named, failed)


def run_all(found: Sequence[GuardCase], workers: int = 1) -> list[GuardOutcome]:
    if workers <= 1:
        return [run_case(c) for c in found]
    with ProcessPoolExecutor(max_workers=workers) as pool:
        return list(pool.map(run_case, found, chunksize=2))


def summarize(outcomes: Sequence[GuardOutcome]) -> dict[str, object]:
    """False-positive rate, recall and naming, with 95% Wilson intervals."""
    n = len(outcomes)
    fp = sum(o.clean_failed for o in outcomes)
    hit = sum(o.regressed_failed for o in outcomes)
    named = sum(o.named_first for o in outcomes)
    by_service: dict[str, str] = {}
    for service in sorted({o.service for o in outcomes}):
        rows = [o for o in outcomes if o.service == service]
        by_service[service] = f"{sum(o.regressed_failed for o in rows)}/{len(rows)}"
    return {
        "groups": n,
        "false_positives": fp,
        "false_positive_rate_ci95": [round(v, 3) for v in wilson(fp, n)],
        "recall": hit,
        "recall_ci95": [round(v, 3) for v in wilson(hit, n)],
        "named_first": named,
        "recall_by_service": by_service,
        "false_positive_checks": sorted(c for o in outcomes for c in o.clean_regressions),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m tracehound.bench.guard")
    parser.add_argument("--split", choices=["dev", "test"], default="test")
    parser.add_argument("--groups", type=int, default=200)
    parser.add_argument("--baseline-runs", type=int, default=3)
    parser.add_argument("--interval", type=float, default=1.0, help="metric interval, seconds")
    parser.add_argument("--realism", choices=SETTINGS, default="clean")
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args(argv)
    found = cases(args.split, args.groups, args.realism, args.baseline_runs, args.interval)
    settings = {k: v for k, v in asdict(found[0]).items() if k not in ("group", "service")}
    report = {**settings, **summarize(run_all(found, args.workers))}
    print(json.dumps(report, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
