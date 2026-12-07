"""Untraced services (metrics, no spans): the edges the blame walk assumes for them."""

from pathlib import Path

import pytest

from tests.graph.spans import make_spans
from tracehound import load
from tracehound.detect import detect
from tracehound.graph import call_graph, span_tree
from tracehound.ingest import Incident
from tracehound.localize import MIN_ORPHANS, localize, orphaned, untraced, untraced_edges
from tracehound.sim import Fault, Realism, System


def run(folder: Path, hidden: str, *faults: Fault) -> Incident:
    shop = System.example("shop")
    found = shop.run(duration="6m", rps=50, seed=21, faults=list(faults),
                     realism=Realism(untraced=(hidden,)))  # fmt: skip
    return load(found.save(folder))


def edges_of(incident: Incident) -> tuple[tuple[str, str], ...]:
    tree = span_tree(incident.spans)
    recorded = [(a, b) for a, b, _ in call_graph(incident.spans, tree).edges]
    return untraced_edges(incident, tree, recorded)


@pytest.fixture(scope="module")
def checkout_hidden(tmp_path_factory: pytest.TempPathFactory) -> Incident:
    fault = Fault("error", "payments", at=150.3)
    return run(tmp_path_factory.mktemp("checkout"), "checkout", fault)


def test_an_untraced_service_calls_its_orphans_and_may_be_called_by_any_other_service(
    checkout_hidden: Incident,
) -> None:
    assert untraced(checkout_hidden) == ("checkout",)
    found = edges_of(checkout_hidden)
    callees = {b for a, b in found if a == "checkout"}
    callers = {a for a, b in found if b == "checkout"}
    assert callees == {"cart", "payments"}  # their spans name a parent that was not recorded
    # Its callers are unknown, but nothing it calls, directly or through others, calls it back.
    assert callers == {"frontend", "auth", "catalog", "catalog-db"}


def test_a_fault_below_an_untraced_service_is_still_traced_to_its_source(
    checkout_hidden: Incident,
) -> None:
    found = localize(checkout_hidden, detect(checkout_hidden))
    assert found.hypotheses[0].service == "payments" and found.untraced == ("checkout",)
    assert ("checkout", "payments") in found.untraced_edges


def test_an_untraced_cause_is_ranked_first(tmp_path: Path) -> None:
    incident = run(tmp_path, "payments-db", Fault("latency", "payments-db", at=150.3))
    found = localize(incident, detect(incident))
    assert edges_of(incident) == tuple((s, "payments-db") for s in sorted(incident.spans.services))
    assert found.hypotheses[0].service == "payments-db" and found.hypotheses[0].score > 0.5


def test_a_fully_traced_run_assumes_nothing(tmp_path: Path) -> None:
    incident = load(System.example("shop").run(duration="2m", rps=20, seed=2).save(tmp_path))
    assert untraced(incident) == () and edges_of(incident) == ()


def test_a_few_stray_orphans_do_not_make_a_callee() -> None:
    # A trace cut at the start of the recording leaves a few spans whose parent is missing.
    def orphans(n: int) -> tuple[str, ...]:
        rows = [(f"t{i}", f"s{i}", "gone", "db", i, i + 5, False) for i in range(n)]
        spans = make_spans(rows)
        return orphaned(spans, span_tree(spans))

    assert orphans(MIN_ORPHANS - 1) == () and orphans(MIN_ORPHANS) == ("db",)
