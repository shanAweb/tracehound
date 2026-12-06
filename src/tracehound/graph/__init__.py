"""How requests flowed: span parents, self time, why spans failed, and the service call graph.

``span_tree(spans)`` links each span to its parent and derives per-span facts: self time, and
whether a failure began in the span or came from a callee. ``failure_roots(tree)`` follows a
failure to the span where it began. ``call_graph(spans, tree)`` aggregates the links into a
``caller -> callee`` graph of services.
"""

from tracehound.graph.calls import CallGraph, call_graph
from tracehound.graph.tree import (
    NO_SPAN,
    Failure,
    SpanTree,
    failure_roots,
    link_parents,
    span_tree,
)

__all__ = [
    "NO_SPAN",
    "CallGraph",
    "Failure",
    "SpanTree",
    "call_graph",
    "failure_roots",
    "link_parents",
    "span_tree",
]
