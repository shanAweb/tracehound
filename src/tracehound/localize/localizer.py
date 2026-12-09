"""``localize``: rank the services most likely to have caused each episode, with evidence."""

import math
from dataclasses import dataclass

from tracehound._format import NS_PER_S
from tracehound.correlate import Episode, correlate
from tracehound.detect import Anomaly, Detection
from tracehound.graph import CallGraph, SpanTree, call_graph, span_tree
from tracehound.ingest import Incident
from tracehound.localize.explains import failures_by_origin, is_starvation, starved, victims
from tracehound.localize.hidden import untraced, untraced_edges
from tracehound.localize.periods import Periods, length, merge
from tracehound.localize.walk import ALPHA, blame_walk


@dataclass(frozen=True)
class Hypothesis:
    """One suspected root cause: a service, in one episode, with the evidence for it.

    ``score`` is its share of the blame; the scores of all hypotheses sum to 1 (it is not a
    probability). ``onset_ns`` is when its earliest anomaly began. ``victims`` are anomalous
    callers it explains, ``starved`` are services whose traffic dropped as a result.
    ``failures_began_here`` of the episode's ``failed_requests`` (in the recorded traces)
    began in this service.
    """

    service: str
    score: float
    episode: int
    onset_ns: int
    anomalies: tuple[Anomaly, ...]
    victims: tuple[str, ...]
    starved: tuple[str, ...]
    failures_began_here: int
    failed_requests: int


@dataclass(frozen=True)
class Localization:
    """Hypotheses, best first, for the ``episodes`` found by Correlate, and the call graph.

    ``untraced`` services report metrics but no spans; ``untraced_edges`` are the calls to and
    from them that the blame walk assumed (``localize.hidden``), on top of ``graph``'s.
    """

    hypotheses: tuple[Hypothesis, ...]
    episodes: tuple[Episode, ...]
    graph: CallGraph
    untraced: tuple[str, ...] = ()
    untraced_edges: tuple[tuple[str, str], ...] = ()

    def rank_of(self, service: str) -> int | None:
        """1-based rank of the first hypothesis naming ``service``, or None if none does."""
        ranked = (i for i, h in enumerate(self.hypotheses, 1) if h.service == service)
        return next(ranked, None)


def localize(
    incident: Incident, detection: Detection, *, tree: SpanTree | None = None, alpha: float = ALPHA
) -> Localization:
    """Group the anomalies into episodes and rank each episode's suspects by the blame walk.

    Every service with an anomaly other than a traffic drop is a suspect, as strong as
    ``strengths`` says. An episode's share of the total blame is its share of the summed
    strength, so a large or lasting cascade outranks a small, brief burst.

    Parameters
    ----------
    incident : Incident
        The recording.
    detection : Detection
        What `tracehound.detect.detect` found in it.
    tree : SpanTree, optional
        ``span_tree(incident.spans)``, if you already have it.
    alpha : float, default 0.85
        The blame walk's chance of moving on to a callee that explains the caller.

    Returns
    -------
    Localization
        Every hypothesis, best first, the episodes, and the call graph.
    """
    tree = span_tree(incident.spans) if tree is None else tree
    graph = call_graph(incident.spans, tree)
    recorded = [(caller, callee) for caller, callee, _ in graph.edges]
    assumed = untraced_edges(incident, tree, recorded)
    edges = recorded + list(assumed)
    failures = failures_by_origin(incident.spans, tree)
    episodes = correlate(detection.anomalies)
    suspects = [strengths(e) for e in episodes]
    total = sum(sum(s.values()) for s in suspects)
    hypotheses: list[Hypothesis] = []
    for i, (episode, strength) in enumerate(zip(episodes, suspects, strict=True)):
        if not strength:
            continue  # only traffic drops: nothing in the system to blame
        weight = sum(strength.values()) / total
        dropped = {a.service for a in episode.anomalies if is_starvation(a)}
        began = failures(episode)
        shares = blame_walk(edges, strength, active_periods(episode), alpha)
        for service, share in shares.items():
            own = tuple(a for a in episode.anomalies if a.service == service)
            hit = victims(graph, service, strength.keys())
            hypotheses.append(
                Hypothesis(
                    service=service,
                    score=share * weight,
                    episode=i,
                    onset_ns=min(a.onset_ns for a in own if not is_starvation(a)),
                    anomalies=own,
                    victims=hit,
                    starved=starved(graph, {service, *hit}, dropped),
                    failures_began_here=began[service],
                    failed_requests=began.total(),
                )
            )
    hypotheses.sort(key=lambda h: (-round(h.score, 12), h.onset_ns, h.service, h.episode))
    return Localization(tuple(hypotheses), episodes, graph, untraced(incident), assumed)


def active_periods(episode: Episode) -> dict[str, Periods]:
    """When each suspect was anomalous: the union of its anomalies' periods, traffic drops
    excluded."""
    spans: dict[str, list[tuple[int, int]]] = {}
    for a in episode.anomalies:
        if not is_starvation(a):
            spans.setdefault(a.service, []).append((a.onset_ns, a.end_ns))
    return {service: merge(found) for service, found in spans.items()}


def strengths(episode: Episode) -> dict[str, float]:
    """The episode's suspects (services with an anomaly that is not a traffic drop), each with
    its strength: the evidence of its strongest such anomaly x the square root of how many
    seconds it was anomalous.

    Evidence says how sure Detect is that a signal moved. For a short shift it grows like the
    size of the shift x the square root of its length, so multiplying by the square root of
    the duration makes strength grow like size x duration: how much went wrong, not only how
    surely. A burst of failures lasting 5 s then no longer outweighs a slowdown lasting minutes.
    """
    evidence: dict[str, float] = {}
    for a in episode.anomalies:
        if not is_starvation(a):
            evidence[a.service] = max(evidence.get(a.service, 0.0), a.evidence)
    active = active_periods(episode)
    seconds = {s: max(length(active[s]), 1) / NS_PER_S for s in evidence}  # at least 1 ns
    return {s: e * math.sqrt(seconds[s]) for s, e in evidence.items()}
