"""Realism knobs: effects of real systems that make root-cause analysis harder.

The plain simulator is too clean: clocks agree, calls run one after another, every service
is traced, and a slow callee never slows its caller's own work. Each knob adds one of those
effects back. All are off by default, and a run with them off is byte-identical to one
made before they existed.

- ``clock_skew_ms``: every service's clock is off by a fixed amount, drawn once per run from
  a normal distribution with this standard deviation. Spans carry their service's clock.
  Metrics are timestamped by the collector, so they are not skewed.
- ``parallel_calls``: a service makes all its calls at once and waits for them. It fails as
  soon as the first call fails or times out (fail fast); the other calls run on.
- ``untraced``: services that emit no spans, only metrics, like an uninstrumented database.
  Their callees' spans still name the missing span as their parent.
- ``queueing``: a service has ``capacity`` workers (at least one). A request holds a worker
  until its span ends, including while it waits for callees, so a slow callee ties up its
  callers' workers. A request that finds every worker busy waits, inside its span, for the
  first one to come free. One that would wait longer than ``queue_limit_ms`` is rejected:
  it fails after its normal own time and makes no calls.

Unrelated anomalies need no knob: they are extra faults (see ``tracehound.bench.realism``).
"""

import math
import random
from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from tracehound._format import NS_PER_MS, JsonValue
from tracehound.sim.request import SpanRecord


@dataclass(frozen=True)
class Realism:
    """Effects of real systems to add to a simulated run. ``Realism()`` turns all off.

    Attributes
    ----------
    clock_skew_ms : float, default 0
        The standard deviation of each service's clock offset; spans carry the skewed clock.
    parallel_calls : bool, default False
        Services make all their calls at once, and fail as soon as one fails.
    untraced : tuple of str
        Services that emit metrics but no spans.
    queueing : bool, default False
        Each service has a fixed number of workers; requests wait for a free one.
    queue_limit_ms : float, default 1000
        With queueing, a request that would wait longer than this is rejected.
    """

    clock_skew_ms: float = 0.0
    parallel_calls: bool = False
    untraced: tuple[str, ...] = ()
    queueing: bool = False
    queue_limit_ms: float = 1000.0

    def __post_init__(self) -> None:
        if not (math.isfinite(self.clock_skew_ms) and self.clock_skew_ms >= 0):
            raise ValueError("clock_skew_ms must be finite and >= 0")
        if not (math.isfinite(self.queue_limit_ms) and self.queue_limit_ms > 0):
            raise ValueError("queue_limit_ms must be finite and > 0")
        if isinstance(self.untraced, str):
            raise TypeError("untraced must be a collection of service names, not one string")
        object.__setattr__(self, "untraced", tuple(sorted(set(self.untraced))))

    def to_json(self, offsets_ns: Mapping[str, int]) -> dict[str, JsonValue]:
        """The settings, and each service's clock offset, for ``ground_truth.json``."""
        return {
            "clock_skew_ms": self.clock_skew_ms,
            "clock_offset_ns": {s: offsets_ns[s] for s in sorted(offsets_ns)},
            "parallel_calls": self.parallel_calls,
            "untraced": list(self.untraced),
            "queueing": self.queueing,
            "queue_limit_ms": self.queue_limit_ms,
        }


CLEAN = Realism()


def clock_offsets(services: Iterable[str], seed: int, skew_ms: float) -> dict[str, int]:
    """Each service's clock offset in ns: normal with standard deviation ``skew_ms``.

    The offsets come from their own random stream, so turning skew on changes no other
    random choice in the run.
    """
    names = sorted(services)
    if skew_ms == 0:
        return dict.fromkeys(names, 0)
    rng = random.Random(f"tracehound-clock-{seed}")
    return {name: round(rng.gauss(0.0, skew_ms) * NS_PER_MS) for name in names}


def recorded(
    spans: Iterable[SpanRecord],
    untraced: Iterable[str],
    offsets_ns: Mapping[str, int],
    start_ns: int,
    end_ns: int,
) -> list[SpanRecord]:
    """The spans as exported: untraced services dropped, times on each service's own clock,
    and only spans whose recorded start lies in the window ``[start_ns, end_ns)``."""
    hidden = set(untraced)
    out: list[SpanRecord] = []
    for span in spans:
        if span.service in hidden:
            continue
        shift = offsets_ns[span.service]
        if start_ns <= span.start_ns + shift < end_ns:
            out.append(span._replace(start_ns=span.start_ns + shift, end_ns=span.end_ns + shift))
    return out
