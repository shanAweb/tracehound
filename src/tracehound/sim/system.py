"""``System``: drive synthetic traffic through a topology and record its telemetry."""

import random
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

from tracehound import _format as fmt
from tracehound._format import JsonValue
from tracehound.sim.examples import example
from tracehound.sim.faults import Fault, FaultPlan
from tracehound.sim.metrics import MetricRow, aggregate
from tracehound.sim.pools import WorkerPools
from tracehound.sim.realism import CLEAN, Realism, clock_offsets, recorded
from tracehound.sim.request import RequestSimulator, SpanRecord, ms_to_ns
from tracehound.sim.topology import Topology
from tracehound.sim.units import parse_duration, seconds_to_ns
from tracehound.sim.writer import write_incident

# 2026-01-01T00:00:00Z: a fixed default start, so the same seed gives the same timestamps.
DEFAULT_START_NS = 1_767_225_600 * fmt.NS_PER_S


@dataclass(frozen=True)
class SimRun:
    """The recorded telemetry of one simulated run, ready to save as an incident folder."""

    topology: Topology
    meta: dict[str, JsonValue]
    metric_rows: tuple[MetricRow, ...]
    spans: tuple[SpanRecord, ...]  # sampled traces as recorded, sorted by (start_ns, span_id)
    ground_truth: dict[str, JsonValue]
    n_requests: int

    def save(self, folder: str | Path) -> Path:
        """Write meta.json, metrics.csv, traces.jsonl and ground_truth.json into ``folder``."""
        span_names = {name: s.operation for name, s in self.topology.services.items()}
        return write_incident(
            folder, self.meta, self.metric_rows, self.spans, span_names, self.ground_truth
        )


class System:
    """A simulated microservice system, for incidents whose cause is known.

    The same arguments and seed always give byte-identical output.

    Examples
    --------
    >>> from tracehound.sim import Fault, System
    >>> shop = System.example("shop")
    >>> fault = Fault("latency", "payments-db", at="4m")
    >>> run = shop.run("10m", rps=50, seed=7, faults=[fault])  # doctest: +SKIP
    >>> run.save("incidents/payments_latency/")  # doctest: +SKIP
    """

    def __init__(self, topology: Topology) -> None:
        self.topology = topology

    @classmethod
    def example(cls, name: str) -> "System":
        """A ready-made system. ``"shop"``: 8 services, from ``frontend`` to two databases."""
        return cls(example(name))

    def run(
        self,
        duration: str | float = "10m",
        rps: float = 50.0,
        seed: int = 0,
        *,
        faults: Sequence[Fault] = (),
        trace_sample_rate: float = 0.1,
        metric_interval_s: float = 1.0,
        start_ns: int = DEFAULT_START_NS,
        realism: Realism = CLEAN,
    ) -> SimRun:
        """Send random (Poisson) traffic for ``duration`` and record it.

        Parameters
        ----------
        duration : str or float, default "10m"
            How long to run: seconds, or a string such as ``"90s"`` or ``"10m"``.
        rps : float, default 50
            Requests per second, on average.
        seed : int, default 0
            The random seed.
        faults : sequence of Fault
            Faults to plant; they are recorded in the ground truth.
        trace_sample_rate : float, default 0.1
            The share of requests whose spans are kept. Metrics count every request.
        metric_interval_s : float, default 1
            Seconds per metric point.
        start_ns : int
            The recording's start time, in Unix nanoseconds.
        realism : Realism
            Effects of real systems to turn on; recorded in the ground truth too.

        Returns
        -------
        SimRun
            The recorded run; ``run.save(folder)`` writes it as an incident folder.
        """
        if not rps > 0:
            raise ValueError("rps must be > 0")
        if not 0.0 < trace_sample_rate <= 1.0:
            raise ValueError("trace_sample_rate must be in (0, 1]")
        unknown = set(realism.untraced) - set(self.topology.services)
        if unknown:
            raise ValueError(f"untraced services are not in the topology: {sorted(unknown)}")
        interval_ns = seconds_to_ns(parse_duration(metric_interval_s))
        end_ns = start_ns + seconds_to_ns(parse_duration(duration))

        plan = FaultPlan(faults, self.topology, start_ns, end_ns)
        rng = random.Random(seed)
        pools = WorkerPools(self.topology, ms_to_ns(realism.queue_limit_ms))
        simulator = RequestSimulator(
            self.topology, rng, plan,
            parallel=realism.parallel_calls, pools=pools if realism.queueing else None,
        )  # fmt: skip
        all_spans: list[SpanRecord] = []
        sampled_spans: list[SpanRecord] = []
        n_requests = 0
        offset_s = rng.expovariate(rps)
        while (arrival_ns := start_ns + seconds_to_ns(offset_s)) < end_ns:
            sampled = rng.random() < trace_sample_rate
            spans = simulator.simulate(arrival_ns, sampled)
            all_spans.extend(spans)
            if sampled:
                sampled_spans.extend(spans)
            n_requests += 1
            offset_s += rng.expovariate(rps)

        # The recording window is [start_ns, end_ns), like an export cut at end time: callee
        # spans of requests arriving in the last milliseconds may start after it, and are
        # not recorded.
        all_spans = [s for s in all_spans if s.start_ns < end_ns]
        offsets = clock_offsets(self.topology.services, seed, realism.clock_skew_ms)
        sampled_spans = recorded(sampled_spans, realism.untraced, offsets, start_ns, end_ns)
        capacities = {name: s.capacity for name, s in self.topology.services.items()}
        rows = aggregate(all_spans, capacities, start_ns, end_ns, interval_ns, plan.leaked_share)
        meta: dict[str, JsonValue] = {
            "format_version": fmt.FORMAT_VERSION,
            "start_ns": start_ns,
            "end_ns": end_ns,
            "metric_interval_s": interval_ns / fmt.NS_PER_S,
            "trace_sample_rate": trace_sample_rate,
            "source": "tracehound.sim",
        }
        ground_truth: dict[str, JsonValue] = {"seed": seed, "faults": plan.ground_truth()}
        if realism != CLEAN:
            ground_truth["realism"] = realism.to_json(offsets)
        sampled_spans.sort(key=lambda s: (s.start_ns, s.span_id))
        return SimRun(
            self.topology, meta, tuple(rows), tuple(sampled_spans), ground_truth, n_requests
        )
