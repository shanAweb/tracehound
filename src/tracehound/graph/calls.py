"""The service call graph: a ``caller -> callee`` edge for every pair seen in the traces.

A span whose parent span belongs to another service is one call from the parent's service (the
caller) to the span's service (the callee). Calls inside one service are not edges.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass

import networkx as nx

from tracehound.graph.tree import NO_SPAN, SpanTree
from tracehound.ingest.spans import Spans


@dataclass(frozen=True, eq=False, repr=False)
class CallGraph:
    """Services and the calls between them. Every listing is sorted, so it is deterministic.

    Edges point from caller to callee. A fault travels the other way: a slow or failing callee
    makes its callers slow or fail.
    """

    _graph: nx.DiGraph[str]

    def __repr__(self) -> str:
        return f"CallGraph(services={len(self.services)}, edges={len(self.edges)})"

    def __contains__(self, service: object) -> bool:
        return service in self._graph

    @property
    def services(self) -> tuple[str, ...]:
        return tuple(sorted(self._graph.nodes))

    @property
    def edges(self) -> tuple[tuple[str, str, int], ...]:
        """``(caller, callee, calls)`` for every edge."""
        return tuple(sorted((a, b, int(d["calls"])) for a, b, d in self._graph.edges(data=True)))

    def callers(self, service: str) -> tuple[str, ...]:
        return tuple(sorted(self._graph.predecessors(service)))

    def callees(self, service: str) -> tuple[str, ...]:
        return tuple(sorted(self._graph.successors(service)))

    def calls(self, caller: str, callee: str) -> int:
        """How many recorded spans of ``callee`` were called by ``caller`` (0 if none)."""
        data = self._graph.get_edge_data(caller, callee)
        return int(data["calls"]) if data else 0

    def to_networkx(self) -> nx.DiGraph[str]:
        """A copy as a ``networkx.DiGraph`` with a ``calls`` count on every edge."""
        return self._graph.copy()


def call_graph(spans: Spans, tree: SpanTree) -> CallGraph:
    """Build the call graph: which service calls which, and how often.

    Parameters
    ----------
    spans : Spans
        ``incident.spans``.
    tree : SpanTree
        ``span_tree(spans)``.

    Returns
    -------
    CallGraph
        The services, and the calls between them with their counts.
    """
    linked = tree.parent != NO_SPAN
    callers = spans.service[tree.parent[linked]].tolist()
    callees = spans.service[linked].tolist()
    counts = Counter(zip(callers, callees, strict=True))
    graph: nx.DiGraph[str] = nx.DiGraph()
    graph.add_nodes_from(spans.services)
    for (caller, callee), n in sorted(counts.items()):
        if caller != callee:
            graph.add_edge(caller, callee, calls=n)
    return CallGraph(graph)
