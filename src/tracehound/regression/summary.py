"""One number per service and signal for a whole run: what Guard compares between runs.

Guard asks whether a new version is *persistently* worse, so every summary is a median, which a
brief glitch cannot move:

- latency p50 / p95 / p99, throughput, utilization: the median of the run's interval values;
- error rate: the median, over the run's 60 s windows, of each window's pooled rate (errors /
  requests). A single interval has too few requests to show a rate of 1%; a minute has enough;
- self time (from traces): the median over the service's spans.

A 10 s burst of errors in a 10 min run changes none of these medians; a regression that lasts
the whole run changes them fully.
"""

from dataclasses import dataclass
from pathlib import Path

import numpy as np

from tracehound import _format as fmt
from tracehound._format import NS_PER_MS
from tracehound.detect.signals import SELF_TIME
from tracehound.graph import SpanTree, span_tree
from tracehound.ingest import Incident

WINDOW_MS = 60_000  # error rates are pooled over this long before taking the median
MEDIAN_OF_INTERVALS = (
    fmt.LATENCY_P50,
    fmt.LATENCY_P95,
    fmt.LATENCY_P99,
    fmt.THROUGHPUT,
    fmt.UTILIZATION,
)
SIGNALS = (*MEDIAN_OF_INTERVALS, fmt.ERROR_RATE, SELF_TIME)


@dataclass(frozen=True)
class RunSummary:
    """``values[(service, signal)]`` for one run; ``path`` is where the run was loaded from."""

    path: Path | None
    values: dict[tuple[str, str], float]
    services: tuple[str, ...]
    traced: tuple[str, ...]


def summarize(incident: Incident, tree: SpanTree | None = None) -> RunSummary:
    """Every signal of every service, summarized over the whole run (see the module docs)."""
    values: dict[tuple[str, str], float] = {}
    for service in incident.metrics.services:
        for signal in MEDIAN_OF_INTERVALS:
            series = incident.metrics.get((service, signal))
            if series is not None and len(series):
                values[(service, signal)] = float(np.median(series.values))
        rate = _windowed_error_rate(incident, service)
        if rate is not None:
            values[(service, fmt.ERROR_RATE)] = rate
    spans = incident.spans
    if len(spans):
        tree = span_tree(spans) if tree is None else tree
        for service in spans.services:
            own = tree.self_ns[spans.service == service]
            values[(service, SELF_TIME)] = float(np.median(own)) / NS_PER_MS
    return RunSummary(incident.path, values, incident.services, tuple(spans.services))


def _windowed_error_rate(incident: Incident, service: str) -> float | None:
    """Median over 60 s windows of (errors / requests); None without both series."""
    errors = incident.metrics.get((service, fmt.ERROR_RATE))
    traffic = incident.metrics.get((service, fmt.THROUGHPUT))
    if errors is None or traffic is None or not len(errors):
        return None
    rps = dict(zip(traffic.timestamps_ms.tolist(), traffic.values.tolist(), strict=True))
    requests = np.array([rps.get(t, 0.0) for t in errors.timestamps_ms.tolist()])
    window = (errors.timestamps_ms - errors.timestamps_ms[0]) // WINDOW_MS
    rates = []
    for w in np.unique(window):
        inside = window == w
        total = float(np.sum(requests[inside]))
        if total > 0:
            rates.append(float(np.sum(errors.values[inside] * requests[inside])) / total)
    return float(np.median(rates)) if rates else None
