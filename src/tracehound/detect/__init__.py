"""Stage 2 - Detect: flag anomalous signals and estimate when each anomaly began.

``detect(incident)`` compares every metric series, and each service's self time from traces,
with its own baseline (by default the first third of the recording). It reports, per signal and
bad direction, the strongest stretch of time in which the signal moved away from normal. That
stretch must pass two tests: the statistical evidence must reach the threshold, and the change
must be large enough to matter.
"""

from tracehound.detect.anomaly import Anomaly, DetectConfig, Detection, Source, anomaly_order
from tracehound.detect.detector import detect, detect_series
from tracehound.detect.signals import BAD_DIRECTION, MIN_EFFECT, SELF_TIME, Direction, MinEffect
from tracehound.detect.traces import detect_events

__all__ = [
    "BAD_DIRECTION",
    "MIN_EFFECT",
    "SELF_TIME",
    "Anomaly",
    "DetectConfig",
    "Detection",
    "Direction",
    "MinEffect",
    "Source",
    "anomaly_order",
    "detect",
    "detect_events",
    "detect_series",
]
