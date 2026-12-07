"""Stage 4 - Localize: rank the services most likely to have caused what Detect found.

``localize(incident, detection)`` groups the anomalies into episodes (Correlate), then runs a
blame walk over the call graph in each one: a random walk that moves from anomalous callers to
anomalous callees, because faults travel the other way, but only for the time both were
anomalous. Services that report metrics but no spans get the edges they must have
(``hidden``). Each hypothesis carries its evidence: its own anomalies, the victims it explains,
the services it starved of traffic, and how many failed requests began in it.
"""

from tracehound.localize.explains import failures_by_origin, is_starvation, starved, victims
from tracehound.localize.hidden import MIN_ORPHANS, orphaned, untraced, untraced_edges
from tracehound.localize.localizer import (
    Hypothesis,
    Localization,
    active_periods,
    localize,
    strengths,
)
from tracehound.localize.periods import Periods
from tracehound.localize.walk import ALPHA, blame_walk

__all__ = [
    "ALPHA",
    "MIN_ORPHANS",
    "Hypothesis",
    "Localization",
    "Periods",
    "active_periods",
    "blame_walk",
    "failures_by_origin",
    "is_starvation",
    "localize",
    "orphaned",
    "starved",
    "strengths",
    "untraced",
    "untraced_edges",
    "victims",
]
