"""On simulated faults, the span tree puts self time and failures where the fault really is."""

import numpy as np
import pytest

from tracehound import load
from tracehound.graph import NO_SPAN, Failure, SpanTree, span_tree
from tracehound.ingest import Incident
from tracehound.sim import Fault, System

FAULT_AT_S = 60.0


def simulate(tmp: pytest.TempPathFactory, fault: Fault) -> tuple[Incident, SpanTree]:
    run = System.example("shop").run(duration="2m", rps=50, seed=11, faults=[fault])
    incident = load(run.save(tmp.mktemp(fault.kind)))
    return incident, span_tree(incident.spans)


def after_fault(incident: Incident) -> np.ndarray:
    return incident.spans.start_ns >= incident.meta.start_ns + int((FAULT_AT_S + 5) * 1e9)


def median_self_ms(incident: Incident, tree: SpanTree, service: str, after: bool) -> float:
    rows = (incident.spans.service == service) & (after_fault(incident) == after)
    return float(np.median(tree.self_ns[rows])) / 1e6


def culprit_services(incident: Incident, tree: SpanTree, rows: np.ndarray) -> set[str]:
    culprits = tree.culprit[rows]
    return {str(s) for s in incident.spans.service[culprits[culprits != NO_SPAN]]}


@pytest.fixture(scope="module")
def latency(tmp_path_factory: pytest.TempPathFactory) -> tuple[Incident, SpanTree]:
    return simulate(tmp_path_factory, Fault("latency", "payments-db", at=FAULT_AT_S))


@pytest.fixture(scope="module")
def errors(tmp_path_factory: pytest.TempPathFactory) -> tuple[Incident, SpanTree]:
    return simulate(tmp_path_factory, Fault("error", "catalog", at=FAULT_AT_S))


def test_self_time_rises_in_the_slow_service_only(latency: tuple[Incident, SpanTree]) -> None:
    incident, tree = latency
    before = median_self_ms(incident, tree, "payments-db", after=False)
    assert median_self_ms(incident, tree, "payments-db", after=True) - before > 800
    for caller in ("cart", "payments", "checkout", "frontend"):  # their totals rise, not this
        assert median_self_ms(incident, tree, caller, after=True) <= 1.05 * median_self_ms(
            incident, tree, caller, after=False
        )


def test_callers_of_a_slow_service_fail_by_timeout(latency: tuple[Incident, SpanTree]) -> None:
    incident, tree = latency
    failed = after_fault(incident) & (incident.spans.service == "cart") & incident.spans.error
    assert failed.sum() > 20
    timeouts = tree.failure[failed] == Failure.CALLEE_TIMEOUT
    assert timeouts.mean() > 0.95
    assert culprit_services(incident, tree, failed & (tree.failure == Failure.CALLEE_TIMEOUT)) == {
        "payments-db"
    }


def test_errors_are_traced_back_to_their_origin(errors: tuple[Incident, SpanTree]) -> None:
    incident, tree = errors
    spans, after = incident.spans, after_fault(incident)
    origin = after & (spans.service == "catalog") & spans.error
    assert origin.sum() > 50 and np.all(tree.failure[origin] == Failure.OWN)
    victims = after & (spans.service == "frontend") & spans.error
    culprits = tree.culprit[victims & (tree.failure == Failure.CALLEE_ERROR)]
    # A few healthy background errors (0.1% per service) also reach frontend from checkout.
    assert np.mean(spans.service[culprits] == "catalog") > 0.95
    assert len(culprits) / victims.sum() > 0.95
