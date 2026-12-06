"""Rankers to compare against: the shipped blame walk, and two simpler ideas it must beat.

Each takes the same inputs and returns service names, best first:

- ``walk``: ``tracehound.localize.localize`` (what Tracehound reports).
- ``onset``: the suspect whose first anomaly began earliest, then the strongest. Uses timing
  only, no call graph.
- ``reversed``: the same blame walk on the reversed call graph (callee -> caller), which is
  what a "PageRank over the reversed graph" gives. It shows that the direction matters.
"""

from collections.abc import Callable
from typing import Literal

from tracehound.correlate import correlate
from tracehound.detect import Detection
from tracehound.graph import SpanTree, call_graph
from tracehound.ingest import Incident
from tracehound.localize import blame_walk, is_starvation, localize, strengths

Ranker = Literal["walk", "onset", "reversed"]
RankFn = Callable[[Incident, Detection, SpanTree], list[str]]


def by_walk(incident: Incident, detection: Detection, tree: SpanTree) -> list[str]:
    return [h.service for h in localize(incident, detection, tree=tree).hypotheses]


def by_onset(incident: Incident, detection: Detection, tree: SpanTree) -> list[str]:
    first: dict[str, tuple[int, float]] = {}
    for a in detection.anomalies:
        if not is_starvation(a):
            onset, strength = first.get(a.service, (a.onset_ns, a.evidence))
            first[a.service] = (min(onset, a.onset_ns), max(strength, a.evidence))
    return sorted(first, key=lambda s: (first[s][0], -first[s][1], s))


def by_reversed_walk(incident: Incident, detection: Detection, tree: SpanTree) -> list[str]:
    edges = [(callee, caller) for caller, callee, _ in call_graph(incident.spans, tree).edges]
    episodes = [strengths(e) for e in correlate(detection.anomalies)]
    total = sum(sum(s.values()) for s in episodes)
    scores: dict[str, float] = {}
    for strength in episodes:
        for service, share in blame_walk(edges, strength).items():
            score = share * sum(strength.values()) / total
            scores[service] = max(scores.get(service, 0.0), score)
    return sorted(scores, key=lambda s: (-round(scores[s], 12), s))


RANKERS: dict[Ranker, RankFn] = {
    "walk": by_walk,
    "onset": by_onset,
    "reversed": by_reversed_walk,
}
