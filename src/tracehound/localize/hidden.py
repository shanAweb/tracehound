"""Services that report metrics but no spans ("untraced"), and the calls they must be making.

The call graph comes from traces, so an untraced service has no edges and the blame walk could
never reach it: its callers, whose own spans now include its time, kept the blame. Two facts
give it edges back:

- **Its callees are known.** A span whose parent span was not recorded (an orphan) was called
  by a service that is not traced. With one untraced service, that is exact; with several,
  each is taken as a possible caller. Orphans also appear when a trace is cut at the start of
  the recording, so a service needs ``MIN_ORPHANS`` of them.
- **Its callers are not.** Neither timing nor metrics recover them: with parallel calls, other
  calls of the same request overlap it in time, and on dev seeds a caller's self time
  correlated with the untraced service's latency no better than unrelated services' did. So
  every traced service that it does not itself call (directly or through others) may call it.
  The walk follows such an edge only for the time both were anomalous. Its own callees are
  excluded because calls do not go round in circles; allowing them let blame circle back into
  the untraced service from them.
"""

from collections import Counter

from tracehound.graph import NO_SPAN, SpanTree
from tracehound.ingest import Incident, Spans
from tracehound.ingest.spans import ROOT

MIN_ORPHANS = 10  # spans whose parent was not recorded, before a service counts as called


def untraced(incident: Incident) -> tuple[str, ...]:
    """Services with metrics but no spans, sorted."""
    return tuple(sorted(set(incident.metrics.services) - set(incident.spans.services)))


def untraced_edges(
    incident: Incident, tree: SpanTree, edges: list[tuple[str, str]]
) -> tuple[tuple[str, str], ...]:
    """``(caller, callee)`` edges to and from untraced services, given the recorded ``edges``."""
    hidden = untraced(incident)
    if not hidden:
        return ()
    spans = incident.spans
    found = {(h, service) for h in hidden for service in orphaned(spans, tree)}
    below = _callees_of([*edges, *found])
    for h in hidden:
        found |= {(caller, h) for caller in spans.services if caller not in below.get(h, ())}
    return tuple(sorted(found))


def orphaned(spans: Spans, tree: SpanTree) -> tuple[str, ...]:
    """Services with at least ``MIN_ORPHANS`` spans that name a parent that was not recorded."""
    orphans = (tree.parent == NO_SPAN) & (spans.parent_span_id != ROOT)
    counts = Counter(spans.service[orphans].tolist())
    return tuple(sorted(service for service, n in counts.items() if n >= MIN_ORPHANS))


def _callees_of(edges: list[tuple[str, str]]) -> dict[str, set[str]]:
    """Every service reachable from each caller through ``edges``."""
    callees: dict[str, set[str]] = {}
    for caller, callee in edges:
        callees.setdefault(caller, set()).add(callee)
    reach: dict[str, set[str]] = {}
    for start in callees:
        seen: set[str] = set()
        todo = [start]
        while todo:
            for nxt in callees.get(todo.pop(), ()):
                if nxt not in seen:
                    seen.add(nxt)
                    todo.append(nxt)
        reach[start] = seen
    return reach
