"""Deterministic benchmark scenarios: healthy runs, and runs with one randomly planted fault.

Seeds are split: parameters are tuned on ``dev`` seeds and results are reported on ``test``
seeds, which are never used for tuning. Each group has its own seed range:

- ``healthy``: no fault (measures false alarms)
- ``faulted``: one fault that lasts until the recording ends
- ``ending``: one fault that ends before the recording does (the system recovers)

A fault's kind and service are uniform at random. It starts between 40% and 70% of the way
into the run, at a millisecond offset, so it rarely lines up with a metric interval.

A ``realism`` setting (``tracehound.bench.realism``) adds effects of real systems: clock skew,
parallel calls, an untraced service, queueing, or an unrelated fault elsewhere.
"""

import random
import tempfile
from dataclasses import dataclass
from typing import Literal, get_args

from tracehound.bench.realism import Setting, realism_for
from tracehound.ingest import GroundTruth, Incident, PlantedFault, load
from tracehound.sim import Fault, Realism, System
from tracehound.sim.realism import CLEAN

Split = Literal["dev", "test"]
Group = Literal["healthy", "faulted", "ending"]
KINDS = ("latency", "error", "saturation", "regression")
SPLIT_OFFSET: dict[str, int] = {"dev": 0, "test": 1_000_000}
GROUP_OFFSET: dict[str, int] = {"healthy": 0, "faulted": 100_000, "ending": 200_000}


@dataclass(frozen=True)
class Scenario:
    """One benchmark run. ``fault`` is the incident's cause; ``unrelated`` faults are not."""

    seed: int
    group: Group
    fault: Fault | None
    duration_s: float
    realism: Realism = CLEAN
    unrelated: tuple[Fault, ...] = ()


def make_scenarios(
    split: Split,
    group: Group,
    count: int,
    *,
    duration_s: float = 600.0,
    system: str = "shop",
    realism: Setting = "clean",
) -> list[Scenario]:
    """``count`` scenarios of one group. The same arguments always give the same scenarios.

    >>> [s.seed for s in make_scenarios("test", "ending", 2)]
    [1200000, 1200001]
    """
    if split not in SPLIT_OFFSET or group not in get_args(Group) or count < 0:
        raise ValueError(f"bad scenario request: {split!r}, {group!r}, {count}")
    topology = System.example(system).topology
    first = SPLIT_OFFSET[split] + GROUP_OFFSET[group]
    scenarios = []
    for seed in range(first, first + count):
        plain = _scenario(seed, group, duration_s, topology.service_names)
        cause = plain.fault.service if plain.fault else None
        real, unrelated = realism_for(realism, seed, topology, cause, duration_s)
        scenarios.append(Scenario(seed, group, plain.fault, duration_s, real, unrelated))
    return scenarios


def _scenario(seed: int, group: Group, duration_s: float, services: tuple[str, ...]) -> Scenario:
    if group == "healthy":
        return Scenario(seed, group, None, duration_s)
    # A separate, string-seeded stream: the simulator's own Random(seed) must not see the
    # same numbers that chose the fault. String seeds are stable across Python processes.
    rng = random.Random(f"tracehound-scenario-{seed}")
    kind = rng.choice(KINDS)
    service = rng.choice(services)
    at = round(rng.uniform(0.4, 0.7) * duration_s, 3)
    lasts = round(rng.uniform(0.1, 0.3) * duration_s, 3) if group == "ending" else None
    fault = Fault(kind, service, at=at, duration=lasts)  # type: ignore[arg-type]
    return Scenario(seed, group, fault, duration_s)


def simulate(scenario: Scenario, *, rps: float, metric_interval_s: float) -> Incident:
    """Run a scenario on ``shop``, save it to a temporary folder and load it back, so the
    engine reads it exactly as it would read a user's data."""
    faults = ([scenario.fault] if scenario.fault else []) + list(scenario.unrelated)
    run = System.example("shop").run(
        duration=scenario.duration_s, rps=rps, seed=scenario.seed, faults=faults,
        metric_interval_s=metric_interval_s, realism=scenario.realism,
    )  # fmt: skip
    with tempfile.TemporaryDirectory(prefix="tracehound-bench-") as folder:
        return load(run.save(folder))


def planted_cause(scenario: Scenario, truth: GroundTruth | None) -> PlantedFault | None:
    """The ground-truth record of the scenario's cause (not of its unrelated faults)."""
    if scenario.fault is None or truth is None:
        return None
    fault = scenario.fault
    (cause,) = (f for f in truth.faults if (f.service, f.kind) == (fault.service, fault.kind))
    return cause
