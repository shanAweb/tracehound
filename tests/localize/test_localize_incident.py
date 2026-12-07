"""``localize`` on simulated incidents, read back from disk exactly as a user's data would be."""

from dataclasses import replace
from pathlib import Path

import pytest

from tracehound import load
from tracehound.detect import Anomaly, DetectConfig, detect
from tracehound.graph import span_tree
from tracehound.ingest import Incident
from tracehound.localize import Localization, localize
from tracehound.sim import Fault, System

S = 1_000_000_000


def incident(folder: Path, *faults: Fault) -> Incident:
    run = System.example("shop").run(duration="6m", rps=50, seed=21, faults=list(faults))
    return load(run.save(folder))


def explain(inc: Incident, config: DetectConfig | None = None) -> Localization:
    return localize(inc, detect(inc, config or DetectConfig()))


@pytest.fixture(scope="module")
def latency(tmp_path_factory: pytest.TempPathFactory) -> Incident:
    return incident(tmp_path_factory.mktemp("latency"), Fault("latency", "payments-db", at=150.3))


def test_a_slow_database_is_blamed_for_the_callers_it_made_fail(latency: Incident) -> None:
    found = explain(latency)
    top = found.hypotheses[0]
    assert top.service == "payments-db" and top.score > 0.5
    assert top.victims == ("cart", "checkout", "frontend", "payments")
    assert top.failures_began_here > 0.9 * top.failed_requests > 0
    assert sum(h.score for h in found.hypotheses) == pytest.approx(1)
    assert len(found.episodes) == 1 and found.rank_of("payments-db") == 1


def test_an_erroring_service_is_blamed_and_the_traffic_it_cut_off_is_explained(
    tmp_path: Path,
) -> None:
    found = explain(incident(tmp_path, Fault("error", "catalog", at=150.3)))
    top = found.hypotheses[0]
    assert top.service == "catalog" and top.victims == ("frontend",)
    # frontend gives up after catalog fails, so checkout and everything below it lose traffic
    assert {"checkout", "payments-db"} <= set(top.starved)
    assert all(h.service not in top.starved for h in found.hypotheses)  # drops are never blamed


def test_a_regression_is_found_only_with_traces(tmp_path: Path) -> None:
    inc = incident(tmp_path, Fault("regression", "cart", at=150.3))
    assert explain(inc).hypotheses[0].service == "cart"
    assert explain(inc, DetectConfig(trace_signals=False)).rank_of("cart") is None


def test_a_healthy_run_has_nothing_to_blame(tmp_path: Path) -> None:
    found = explain(incident(tmp_path))
    assert found.hypotheses == () and found.episodes == () and found.rank_of("frontend") is None


def test_a_large_cascade_outranks_a_small_unrelated_burst(latency: Incident) -> None:
    detection = detect(latency)
    burst = Anomaly("auth", "error_rate", "up", latency.meta.start_ns + 10 * S,
                    latency.meta.start_ns + 12 * S, S, 0.0, 0.05, 6.0, 7.5)  # fmt: skip
    found = localize(latency, replace(detection, anomalies=(burst, *detection.anomalies)))
    assert [e.services[0] for e in found.episodes] == ["auth", "cart"]
    (auth,) = (h for h in found.hypotheses if h.service == "auth")
    cascade = sum(h.score for h in found.hypotheses if h.episode == 1)
    # Each episode's share of the blame is its share of the summed strength.
    assert auth.episode == 0 and auth.score == pytest.approx(1 - cascade) and auth.score < 0.1
    assert found.rank_of("payments-db") == 1 and auth.victims == () and auth.starved == ()


def test_a_given_span_tree_gives_the_same_answer(latency: Incident) -> None:
    detection = detect(latency)
    tree = span_tree(latency.spans)
    given, built = localize(latency, detection, tree=tree), localize(latency, detection)
    assert (given.hypotheses, given.episodes) == (built.hypotheses, built.episodes)
    assert given.graph.edges == built.graph.edges
    assert detect(latency, tree=tree) == detection


def test_a_brief_burst_at_a_callee_explains_only_its_own_few_seconds(tmp_path: Path) -> None:
    slow = incident(tmp_path, Fault("latency", "frontend", at=150.3))
    detection = detect(slow)
    start = slow.meta.start_ns
    # 4 s of errors at auth, frontend's callee, in the middle of frontend's 210 s slowdown.
    burst = Anomaly("auth", "error_rate", "up", start + 200 * S, start + 204 * S, S, 0.0, 0.02,
                    6.0, 7.9)  # fmt: skip
    found = localize(slow, replace(detection, anomalies=(*detection.anomalies, burst)))
    assert [h.service for h in found.hypotheses] == ["frontend", "auth"]
    assert found.hypotheses[0].score > 0.9
