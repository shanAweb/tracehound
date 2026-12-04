"""``call_graph``: caller -> callee edges with call counts, from hand-built and simulated spans."""

from pathlib import Path

import pytest

from tests.graph.spans import make_spans
from tracehound import load
from tracehound.graph import CallGraph, call_graph, span_tree
from tracehound.sim import System


@pytest.fixture(scope="module")
def graph() -> CallGraph:
    spans = make_spans(
        [
            ("t1", "a", "", "web", 0, 100, False),
            ("t1", "b", "a", "api", 10, 60, False),
            ("t1", "c", "b", "db", 20, 30, False),
            ("t1", "d", "b", "db", 30, 40, False),
            ("t1", "e", "b", "api", 40, 50, False),  # internal span: not a call between services
            ("t2", "f", "", "web", 0, 50, False),
            ("t2", "g", "f", "api", 5, 45, False),
            ("t3", "h", "missing", "cache", 0, 5, False),  # parent not recorded: no edge
        ]
    )
    return call_graph(spans, span_tree(spans))


def test_edges_point_from_caller_to_callee_with_call_counts(graph: CallGraph) -> None:
    assert graph.edges == (("api", "db", 2), ("web", "api", 2))
    assert graph.calls("web", "api") == 2 and graph.calls("api", "web") == 0


def test_every_service_is_a_node_even_without_calls(graph: CallGraph) -> None:
    assert graph.services == ("api", "cache", "db", "web")
    assert graph.callers("cache") == () and graph.callees("cache") == ()


def test_neighbours_are_sorted(graph: CallGraph) -> None:
    assert graph.callers("api") == ("web",) and graph.callees("api") == ("db",)
    assert repr(graph) == "CallGraph(services=4, edges=2)"


def test_the_networkx_copy_is_independent(graph: CallGraph) -> None:
    copy = graph.to_networkx()
    copy.add_edge("db", "web", calls=1)
    assert graph.calls("db", "web") == 0 and copy.edges["web", "api"]["calls"] == 2


def test_the_simulated_shop_graph_is_recovered_exactly(tmp_path: Path) -> None:
    system = System.example("shop")
    incident = load(system.run(duration="2m", rps=50, seed=3).save(tmp_path))
    graph = call_graph(incident.spans, span_tree(incident.spans))
    assert [(a, b) for a, b, _ in graph.edges] == system.topology.edges()
    # payments-db has two callers; frontend calls checkout for about 30% of requests.
    assert graph.callers("payments-db") == ("cart", "payments")
    ratio = graph.calls("frontend", "checkout") / graph.calls("frontend", "auth")
    assert ratio == pytest.approx(0.3, abs=0.05)
