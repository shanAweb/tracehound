"""Signals derived from traces, checked one span at a time: each service's self time.

Self time (span duration minus time in child spans) rises only in the service that got
slower, not in its callers, so it shows regressions that hardly move a caller's total latency.

A metric point summarizes many requests, but a span is a single request. Its noise follows the
shape of the service's latency distribution, which is often skewed, heavy-tailed or bimodal
(cache hits and misses). Robust z-scores of such data do not average to zero, so the scan sees
a "shift" everywhere: on bimodal Monte Carlo noise they raised false alarms in up to 24% of
series. Each span's self time is therefore turned into a *normal score* against the baseline
spans (its rank, mapped to a normal quantile). Under no change, normal scores are standard
normal for any shape, so the scan and its threshold apply unchanged.
"""

from collections.abc import Iterator

import numpy as np
import numpy.typing as npt

from tracehound._format import NS_PER_MS
from tracehound.detect.anomaly import Anomaly, DetectConfig
from tracehound.detect.baseline import normal_scores
from tracehound.detect.scan import likeliest_segment, strongest_segment
from tracehound.detect.signals import SELF_TIME, is_material
from tracehound.graph import SpanTree
from tracehound.ingest import Spans

EventSeries = tuple[str, str, npt.NDArray[np.int64], npt.NDArray[np.float64]]


def trace_series(spans: Spans, tree: SpanTree) -> Iterator[EventSeries]:
    """``(service, signal, start_ns, values)`` for every service: one point per span."""
    for service in spans.services:
        rows = spans.service == service
        yield service, SELF_TIME, spans.start_ns[rows], tree.self_ns[rows] / NS_PER_MS


def detect_events(
    service: str,
    signal: str,
    timestamps_ns: npt.NDArray[np.int64],
    values: npt.NDArray[np.float64],
    *,
    baseline_end_ns: int,
    window_ns: tuple[int, int],
    config: DetectConfig,
) -> list[Anomaly] | None:
    """At most one upward anomaly in a time-ordered series of single events (spans).

    Events before ``baseline_end_ns`` define normal. ``window_ns`` is the recording's
    ``(start, end)``. Returns ``None`` when the baseline has too few events to judge.

    The scan decides *whether* there is a shift; ``likeliest_segment`` then decides where it
    begins and ends. The change happened between the last normal event and the first changed
    one, so that gap is the anomaly's ``resolution_ns``.
    """
    in_baseline = timestamps_ns < baseline_end_ns
    n_base = int(np.count_nonzero(in_baseline))
    if n_base < config.min_baseline_points:
        return None
    reference = values[in_baseline]
    z = np.clip(normal_scores(values, reference), -config.clip, config.clip)
    found = strongest_segment(z, n_base)
    if found.evidence < config.threshold:
        return []
    start, stop = likeliest_segment(z)[1:]
    level, observed = float(np.median(reference)), float(np.median(values[start:stop]))
    if not is_material(signal, level, observed, "up"):
        return []
    window_start, window_end = window_ns
    onset = int(timestamps_ns[start - 1]) if start > 0 else window_start
    after = int(timestamps_ns[stop]) if stop < len(timestamps_ns) else window_end
    anomaly = Anomaly(
        service=service,
        signal=signal,
        direction="up",
        onset_ns=onset,
        end_ns=after,
        resolution_ns=max(int(timestamps_ns[start]) - onset, 1),
        baseline=level,
        observed=observed,
        shift=float(np.median(z[start:stop])),
        evidence=found.evidence,
        source="traces",
    )
    return [anomaly]
