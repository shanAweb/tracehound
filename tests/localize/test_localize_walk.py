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


WHOLE = ((0, 100),)


def test_a_callee_explains_only_the_time_it_was_anomalous_too() -> None:
    edges = [("frontend", "auth")]
    strength = {"frontend": 1.0, "auth": 1.0}
    lasting = blame_walk(edges, strength, {"frontend": WHOLE, "auth": WHOLE})
    brief = blame_walk(edges, strength, {"frontend": WHOLE, "auth": ((40, 50),)})
    elsewhere = blame_walk(edges, strength, {"frontend": WHOLE, "auth": ((200, 300),)})
    assert lasting["auth"] > 0.9  # auth was anomalous all along: it explains frontend
    # auth covers 10% of frontend's anomaly, so frontend passes on only 0.85 x 10% of its own
    # share: auth keeps its own half plus 0.5 x 0.085.
    assert brief["auth"] == pytest.approx(0.5 + 0.5 * 0.085)
    assert elsewhere == pytest.approx({"frontend": 0.5, "auth": 0.5})  # no overlap, no edge


def test_full_coverage_is_the_same_as_giving_no_periods() -> None:
    periods = dict.fromkeys(ALL_ANOMALOUS, WHOLE)
    assert blame_walk(CHAIN, ALL_ANOMALOUS, periods) == pytest.approx(
        blame_walk(CHAIN, ALL_ANOMALOUS)
    )


def test_two_callees_split_what_they_cover_by_strength_x_overlap() -> None:
    edges = [("frontend", "auth"), ("frontend", "catalog")]
    periods = {"frontend": WHOLE, "auth": ((0, 50),), "catalog": ((50, 100),)}
    shares = blame_walk(edges, {"frontend": 1.0, "auth": 1.0, "catalog": 3.0}, periods)
    # Together they cover all of frontend's time; catalog's half weighs three times as much.
    passed_on = {s: shares[s] - share for s, share in (("auth", 0.2), ("catalog", 0.6))}
    assert passed_on["catalog"] == pytest.approx(3 * passed_on["auth"])
    assert shares["frontend"] == pytest.approx(0.2 * (1 - 0.85))


def test_of_two_equally_strong_callees_the_one_covering_more_takes_more() -> None:
    edges = [("frontend", "auth"), ("frontend", "catalog")]
    periods = {"frontend": WHOLE, "auth": ((0, 20),), "catalog": ((20, 100),)}
    shares = blame_walk(edges, {"frontend": 1.0, "auth": 1.0, "catalog": 1.0}, periods)
    passed_on = {s: shares[s] - 1 / 3 for s in ("auth", "catalog")}
    assert passed_on["catalog"] == pytest.approx(4 * passed_on["auth"])  # 80% against 20%
