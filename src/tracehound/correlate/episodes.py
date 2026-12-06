"""Group anomalies into episodes: anomalies whose active periods overlap belong together.

A fault's effects spread through the call graph within seconds, but a slow build-up (a leak
filling a pool) can take minutes to reach the callers. Their anomalies still overlap in time:
the cause stays anomalous while its callers degrade. Grouping by overlap therefore keeps a
whole cascade together, while an unrelated burst earlier or later forms its own episode.
Grouping by onset alone splits slow cascades into pieces.
"""

from collections.abc import Iterable
from dataclasses import dataclass

from tracehound.detect import Anomaly, anomaly_order


@dataclass(frozen=True)
class Episode:
    """Anomalies whose periods ``[onset_ns, end_ns]`` overlap, directly or through others.

    ``start_ns`` is the earliest onset and ``end_ns`` the latest end. ``anomalies`` keeps the
    order of ``Detection.anomalies`` (by onset, then service, signal, direction and source).
    """

    start_ns: int
    end_ns: int
    anomalies: tuple[Anomaly, ...]

    @property
    def services(self) -> tuple[str, ...]:
        """Services with at least one anomaly in the episode, sorted."""
        return tuple(sorted({a.service for a in self.anomalies}))

    def contains(self, t_ns: int) -> bool:
        """Whether ``t_ns`` falls within the episode, ``[start_ns, end_ns)``."""
        return self.start_ns <= t_ns < self.end_ns


def correlate(anomalies: Iterable[Anomaly]) -> tuple[Episode, ...]:
    """Split anomalies into episodes of overlapping anomalies, in time order.

    Two anomalies are in the same episode if their periods overlap or touch, or if a chain of
    such anomalies links them. The result does not depend on the order of the input.

    >>> from tracehound.detect import Anomaly
    >>> def anomaly(service: str, onset: int, end: int) -> Anomaly:
    ...     return Anomaly(service, "error_rate", "up", onset, end, 1, 0.0, 0.1, 5.0, 9.0)
    >>> found = correlate([anomaly("a", 0, 10), anomaly("b", 5, 20), anomaly("c", 30, 40)])
    >>> [(e.start_ns, e.end_ns, e.services) for e in found]
    [(0, 20, ('a', 'b')), (30, 40, ('c',))]
    """
    episodes: list[Episode] = []
    current: list[Anomaly] = []
    end_ns = 0
    for a in sorted(anomalies, key=anomaly_order):
        if current and a.onset_ns > end_ns:
            episodes.append(Episode(current[0].onset_ns, end_ns, tuple(current)))
            current = []
        end_ns = max(end_ns, a.end_ns) if current else a.end_ns
        current.append(a)
    if current:
        episodes.append(Episode(current[0].onset_ns, end_ns, tuple(current)))
    return tuple(episodes)
