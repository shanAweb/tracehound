"""What a suspect explains: victims, starved services, and failed requests by origin."""

import pytest

from tests.graph.spans import make_spans
from tracehound import load
from tracehound.correlate import Episode
from tracehound.detect import Anomaly
from tracehound.graph import CallGraph, call_graph, span_tree
from tracehound.localize import failures_by_origin, is_starvation, starved, strengths, victims
from tracehound.sim import System

S = 1_000_000_000


@pytest.fixture(scope="module")
def graph(tmp_path_factory: pytest.TempPathFactory) -> CallGraph:
    """The shop call graph, from 20 simulated seconds with every trace recorded."""
    run = System.example("shop").run(duration="20s", rps=50, seed=1, trace_sample_rate=1.0)
    spans = load(run.save(tmp_path_factory.mktemp("shop"))).spans
    return call_graph(spans, span_tree(spans))


def test_victims_are_anomalous_callers_reached_through_anomalous_callers(graph: CallGraph) -> None:
    anomalous = {"payments-db", "cart", "checkout", "frontend", "auth"}
    assert victims(graph, "payments-db", anomalous) == ("cart", "checkout", "frontend")
    # payments is fine, so the path through it explains nothing; auth is not a caller.
    assert victims(graph, "payments-db", {"payments-db", "frontend"}) == ()
    assert victims(graph, "not-traced", anomalous) == ()


def test_starved_services_hang_below_what_is_already_explained(graph: CallGraph) -> None:
    dropped = {"checkout", "cart", "payments", "payments-db", "catalog-db"}
    # catalog failed, so frontend stopped before calling checkout, and catalog stopped
    # before calling catalog-db: every drop is accounted for.
    assert starved(graph, {"catalog", "frontend"}, dropped) == tuple(sorted(dropped))
    assert starved(graph, {"catalog"}, dropped) == ("catalog-db",)
    assert starved(graph, {"frontend", "checkout"}, {"checkout"}) == ()  # explained, not starved


def test_only_a_traffic_drop_counts_as_starvation() -> None:
    def a(signal: str, direction: str) -> Anomaly:
        return Anomaly("svc", signal, direction, 0, S, S, 1.0, 0.5, -5.0, 9.0)  # type: ignore[arg-type]

    assert is_starvation(a("throughput_rps", "down"))
    assert not is_starvation(a("throughput_rps", "up")) and not is_starvation(a("error_rate", "up"))


def test_a_suspect_is_as_strong_as_its_strongest_anomaly_and_drops_are_not_suspects() -> None:
    def a(service: str, signal: str, direction: str, evidence: float) -> Anomaly:
        return Anomaly(service, signal, direction, 0, S, S, 1.0, 2.0, 5.0, evidence)  # type: ignore[arg-type]

    found = [
        a("cart", "error_rate", "up", 9.0),
        a("cart", "latency_p95_ms", "up", 30.0),
        a("payments", "throughput_rps", "down", 50.0),
    ]
    episode = Episode(0, S, tuple(found))
    assert strengths(episode) == {"cart": 30.0}


def test_failed_requests_are_counted_where_their_failure_began() -> None:
    spans = make_spans(
        [
            ("t1", "a", "", "web", 0, 50, True),
            ("t1", "b", "a", "db", 5, 20, True),  # began in db
            ("t2", "c", "", "web", 100, 150, True),
            ("t2", "d", "c", "api", 105, 900, False),  # web timed out on a slow api
            ("t3", "e", "", "web", 200, 210, True),  # web failed by itself
            ("t4", "f", "", "web", 300, 310, True),  # outside the episode below
            ("t5", "g", "", "web", 50, 60, False),  # did not fail
        ]
    )
    count = failures_by_origin(spans, span_tree(spans))
    episode = Episode(0, 300, ())
    began = count(episode)
    assert began == {"db": 1, "api": 1, "web": 1} and began.total() == 3
    assert count(Episode(300, 400, ())) == {"web": 1}
