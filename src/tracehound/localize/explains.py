"""What a suspected cause would explain: its victims, the services it starved, and failures.

- **Victims**: anomalous services that call the suspect, directly or through a chain of
  anomalous callers. A fault travels from callee to caller, so these are the services whose
  trouble the suspect can account for.
- **Starved**: services whose traffic dropped because a caller already explained (the suspect
  or a victim) stopped calling them, for example after failing early. A drop in traffic is
  never blamed on the service itself.
- **Failed requests that began here**: requests in the recorded traces that failed during the
  episode, counted by the service where the failure began (``failure_roots``).
"""

from collections import Counter
from collections.abc import Callable, Set

import numpy as np

from tracehound._format import THROUGHPUT
from tracehound.correlate import Episode
from tracehound.detect import Anomaly
from tracehound.graph import NO_SPAN, CallGraph, Failure, SpanTree, failure_roots
from tracehound.ingest import Spans


def is_starvation(a: Anomaly) -> bool:
    """A traffic drop: evidence that callers stopped calling, not of a fault in the service."""
    return a.signal == THROUGHPUT and a.direction == "down"


def victims(graph: CallGraph, suspect: str, anomalous: Set[str]) -> tuple[str, ...]:
    """Anomalous services that reach ``suspect`` through a chain of anomalous callers."""
    found: set[str] = set()
    todo = [suspect]
    while todo:
        service = todo.pop()
        for caller in graph.callers(service) if service in graph else ():
            if caller in anomalous and caller != suspect and caller not in found:
                found.add(caller)
                todo.append(caller)
    return tuple(sorted(found))


def starved(graph: CallGraph, explained: Set[str], dropped: Set[str]) -> tuple[str, ...]:
    """Services in ``dropped`` reached from ``explained`` services through calls, or through
    other starved services, so that their lost traffic is accounted for."""
    found: set[str] = set()
    todo = sorted(explained)
    while todo:
        service = todo.pop()
        for callee in graph.callees(service) if service in graph else ():
            if callee in dropped and callee not in explained and callee not in found:
                found.add(callee)
                todo.append(callee)
    return tuple(sorted(found))


def failures_by_origin(spans: Spans, tree: SpanTree) -> Callable[[Episode], Counter[str]]:
    """For any episode: failed requests that started during it, by the service where each
    failure began. A request is a span with no recorded parent; ``total()`` counts them."""
    roots = failure_roots(tree)
    failed_requests = np.flatnonzero((tree.parent == NO_SPAN) & (tree.failure != Failure.NONE))
    started = spans.start_ns[failed_requests]

    def count(episode: Episode) -> Counter[str]:
        during = failed_requests[(started >= episode.start_ns) & (started < episode.end_ns)]
        return Counter(spans.service[roots[during]].tolist())

    return count
