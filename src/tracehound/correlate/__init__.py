"""Stage 3 - Correlate: group anomalies whose active periods overlap into episodes.

``correlate(anomalies)`` returns the episodes in time order. Each episode is one cascade of
related trouble (a fault and its victims) that Localize ranks on its own; an unrelated burst
earlier or later becomes a separate episode.
"""

from tracehound.correlate.episodes import Episode, correlate

__all__ = ["Episode", "correlate"]
