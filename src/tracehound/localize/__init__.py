"""Stage 4 - Localize: rank the services most likely to have caused what Detect found.

``localize(incident, detection)`` groups the anomalies into episodes (Correlate), then runs a
blame walk over the call graph in each one: a personalized PageRank that moves from anomalous
callers to anomalous callees, because faults travel the other way. Each hypothesis carries its
evidence: its own anomalies, the victims it explains, the services it starved of traffic, and
how many failed requests began in it.
"""

from tracehound.localize.explains import failures_by_origin, is_starvation, starved, victims
from tracehound.localize.localizer import Hypothesis, Localization, localize, strengths
from tracehound.localize.walk import ALPHA, blame_walk

__all__ = [
    "ALPHA",
    "Hypothesis",
    "Localization",
    "blame_walk",
    "failures_by_origin",
    "is_starvation",
    "localize",
    "starved",
    "strengths",
    "victims",
]
