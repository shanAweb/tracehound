"""``blame_walk``: the personalized PageRank that turns anomalies into shares of blame."""

import pytest

from tracehound.localize import blame_walk

CHAIN = [("checkout", "cart"), ("cart", "payments-db")]  # caller -> callee
ALL_ANOMALOUS = {"checkout": 1.0, "cart": 1.0, "payments-db": 1.0}


def test_walking_the_call_graph_blames_the_callee_at_the_end_of_the_chain() -> None:
    # D-006: the spec's "PageRank over the reversed graph" would blame checkout, the victim.
    shares = blame_walk(CHAIN, ALL_ANOMALOUS)
    assert shares == pytest.approx({"payments-db": 0.8575, "cart": 0.0925, "checkout": 0.05})
    reversed_edges = [(callee, caller) for caller, callee in CHAIN]
    assert max(blame_walk(reversed_edges, ALL_ANOMALOUS).items(), key=lambda kv: kv[1])[0] == (
        "checkout"
    )


def test_shares_cover_exactly_the_anomalous_services_and_sum_to_one() -> None:
    shares = blame_walk([*CHAIN, ("frontend", "checkout")], {"cart": 3.0, "checkout": 9.0})
    assert sorted(shares) == ["cart", "checkout"] and sum(shares.values()) == pytest.approx(1)


def test_a_healthy_service_in_between_breaks_the_chain() -> None:
    # cart is fine, so checkout's trouble cannot be blamed on payments-db through it.
    shares = blame_walk(CHAIN, {"checkout": 1.0, "payments-db": 1.0})
    assert shares == pytest.approx({"checkout": 0.5, "payments-db": 0.5})


def test_a_shared_callee_explains_both_of_its_anomalous_callers() -> None:
    edges = [("cart", "payments-db"), ("payments", "payments-db")]
    shares = blame_walk(edges, {"cart": 5.0, "payments": 5.0, "payments-db": 5.0})
    assert shares["payments-db"] > 0.8 and shares["cart"] == pytest.approx(shares["payments"])


def test_stronger_evidence_draws_more_blame_among_anomalous_callees() -> None:
    edges = [("frontend", "auth"), ("frontend", "catalog")]
    shares = blame_walk(edges, {"frontend": 20.0, "auth": 8.0, "catalog": 40.0})
    assert shares["catalog"] > shares["auth"] > shares["frontend"]


def test_a_caller_passes_blame_to_its_anomalous_callees_in_proportion_to_evidence() -> None:
    # frontend's own evidence dominates, so nearly all blame arrives through its two edges.
    edges = [("frontend", "auth"), ("frontend", "catalog")]
    shares = blame_walk(edges, {"frontend": 1000.0, "auth": 1.0, "catalog": 2.0})
    assert shares["catalog"] / shares["auth"] == pytest.approx(2, rel=0.01)


def test_without_a_call_graph_blame_follows_evidence_alone() -> None:
    assert blame_walk([], {"a": 3.0, "b": 1.0}) == pytest.approx({"a": 0.75, "b": 0.25})


def test_self_calls_and_repeated_edges_change_nothing() -> None:
    noisy = [*CHAIN, *CHAIN, ("cart", "cart")]
    assert blame_walk(noisy, ALL_ANOMALOUS) == blame_walk(CHAIN, ALL_ANOMALOUS)


def test_bad_inputs_are_rejected_and_nothing_anomalous_gives_nothing() -> None:
    assert blame_walk(CHAIN, {}) == {}
    with pytest.raises(ValueError, match="alpha"):
        blame_walk(CHAIN, ALL_ANOMALOUS, alpha=1.0)
    with pytest.raises(ValueError, match="positive"):
        blame_walk(CHAIN, {"cart": 0.0})
