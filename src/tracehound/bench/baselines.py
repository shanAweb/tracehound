"""Rankers to compare against: the shipped blame walk, and two simpler ideas it must beat.

Each takes the same inputs and returns ``(service, anomalies)`` pairs, best first: who is
blamed, and for which of its anomalies (so the scorer can check *when* as well as *who*).

- ``walk``: ``tracehound.localize.localize`` (what Tracehound reports), one pair per hypothesis.
- ``onset``: the suspect whose first anomaly began earliest, then the strongest. Uses timing
  only, no call graph. One pair per service.
- ``reversed``: the same blame walk (same strengths, same time coverage, same edges for
  untraced services) on the reversed call graph (callee -> caller), which is what a "PageRank
  over the reversed graph" gives. It shows that the direction matters.
"""

from collections.abc import Callable, Sequence
from typing import Literal

from tracehound.correlate import correlate
from tracehound.detect import Anomaly, Detection
from tracehound.graph import SpanTree, call_graph
from tracehound.ingest import Incident, PlantedFault
from tracehound.localize import (
    active_periods,
    blame_walk,
    is_starvation,
    localize,
    strengths,
    untraced_edges,
)

Ranker = Literal["walk", "onset", "reversed"]
Blamed = tuple[str, tuple[Anomaly, ...]]
RankFn = Callable[[Incident, Detection, SpanTree], list[Blamed]]


def by_walk(incident: Incident, detection: Detection, tree: SpanTree) -> list[Blamed]:
    return [(h.service, h.anomalies) for h in localize(incident, detection, tree=tree).hypotheses]


def by_onset(incident: Incident, detection: Detection, tree: SpanTree) -> list[Blamed]:
    own: dict[str, list[Anomaly]] = {}
    for a in detection.anomalies:
        if not is_starvation(a):
            own.setdefault(a.service, []).append(a)

    def key(service: str) -> tuple[int, float, str]:
        found = own[service]
        return min(a.onset_ns for a in found), -max(a.evidence for a in found), service

    return [(service, tuple(own[service])) for service in sorted(own, key=key)]


def by_reversed_walk(incident: Incident, detection: Detection, tree: SpanTree) -> list[Blamed]:
    recorded = [(caller, callee) for caller, callee, _ in call_graph(incident.spans, tree).edges]
    every = recorded + list(untraced_edges(incident, tree, recorded))
    edges = [(callee, caller) for caller, callee in every]
    episodes = correlate(detection.anomalies)
    suspects = [strengths(e) for e in episodes]
    total = sum(sum(s.values()) for s in suspects)
    scored: list[tuple[float, str, tuple[Anomaly, ...]]] = []
    for episode, strength in zip(episodes, suspects, strict=True):
        for service, share in blame_walk(edges, strength, active_periods(episode)).items():
            own = tuple(a for a in episode.anomalies if a.service == service)
            scored.append((share * sum(strength.values()) / total, service, own))
    scored.sort(key=lambda x: (-round(x[0], 12), x[1]))
    return [(service, own) for _, service, own in scored]


RANKERS: dict[Ranker, RankFn] = {
    "walk": by_walk,
    "onset": by_onset,
    "reversed": by_reversed_walk,
}


def timely_rank(blamed: Sequence[Blamed], cause: PlantedFault, slack_ns: int) -> int | None:
    """1-based rank of the first entry that names the cause *for an anomaly of the fault*: one
    (not a traffic drop) active between ``slack_ns`` before the fault began and its end.

    An entry naming the right service for an anomaly at another time (an unrelated burst
    there) is a wrong answer. None if no entry qualifies.
    """
    lo, hi = cause.start_ns - slack_ns, cause.end_ns
    for rank, (service, anomalies) in enumerate(blamed, 1):
        if service == cause.service and any(
            a.onset_ns <= hi and a.end_ns >= lo and not is_starvation(a) for a in anomalies
        ):
            return rank
    return None
