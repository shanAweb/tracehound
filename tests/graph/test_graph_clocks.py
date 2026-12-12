"""``clock_shifts``: each callee service's clock offset from its caller's, from the spans alone."""

import numpy as np
import pytest

from tests.graph.spans import Row, make_spans
from tracehound.graph import Failure, clock_shifts, link_parents, span_tree
from tracehound.sim import Realism, SimRun, System


def shifts(rows: list[Row]) -> dict[str, int]:
    spans = make_spans(rows)
    found = clock_shifts(spans, link_parents(spans))
    return {str(spans.span_id[i]): int(found[i]) for i in range(len(spans))}


def call(trace: str, parent: tuple[int, int], child: tuple[int, int], *, failed: bool = False,
         callee: str = "db") -> list[Row]:  # fmt: skip
    """One ``api -> callee`` call: the parent's and the child's (start, end)."""
    return [
        (trace, trace + "p", "", "api", *parent, failed),
        (trace, trace + "c", trace + "p", callee, *child, False),
    ]


def test_clocks_that_agree_move_nothing() -> None:
    found = shifts(call("a", (0, 100), (10, 90)) + call("b", (200, 300), (205, 295)))
    assert set(found.values()) == {0}


def test_a_callee_that_seems_to_start_too_early_moves_by_the_smallest_fitting_amount() -> None:
    # db's clock is 30 behind: its spans seem to start 20 and 25 before their callers'.
    found = shifts(call("a", (100, 200), (80, 150)) + call("b", (300, 400), (275, 330)))
    assert found["ac"] == found["bc"] == -25  # the earliest child now starts with its caller


def test_a_callee_that_seems_to_end_too_late_moves_back() -> None:
    found = shifts(call("a", (0, 100), (60, 130)) + call("b", (200, 300), (250, 310)))
    assert found["ac"] == found["bc"] == 30


def test_a_caller_that_failed_may_have_given_up_so_it_sets_no_bound() -> None:
    timed_out = call("a", (0, 100), (10, 500), failed=True)
    assert shifts(timed_out)["ac"] == 0  # a timeout, not a clock that runs ahead
    gave_up = call("a", (0, 100), (60, 130), failed=True)  # would fit 30 ahead, but need not
    assert shifts(gave_up)["ac"] == 0


def test_no_single_offset_fitting_every_call_leaves_the_pair_as_recorded() -> None:
    # One call needs db's clock behind (child starts early), another needs it ahead.
    found = shifts(call("a", (100, 200), (90, 150)) + call("b", (300, 400), (310, 420)))
    assert found["ac"] == found["bc"] == 0


def test_each_callee_service_gets_its_own_offset() -> None:
    rows = call("a", (0, 100), (60, 130)) + call("b", (0, 100), (-10, 50), callee="cache")
    found = shifts(rows)
    assert (found["ac"], found["bc"], found["ap"], found["bp"]) == (30, -10, 0, 0)


@pytest.mark.parametrize("parallel", [False, True])
def test_skewed_clocks_give_back_the_self_time_of_every_span(parallel: bool) -> None:
    shop = System.example("shop")
    plain = shop.run(duration="40s", rps=20, seed=3, realism=Realism(parallel_calls=parallel))
    skew = Realism(clock_skew_ms=20, parallel_calls=parallel)
    skewed = shop.run(duration="40s", rps=20, seed=3, realism=skew)

    def by_span(run: SimRun) -> tuple[dict[str, int], dict[str, int]]:
        spans = make_spans([(s.trace_id, s.span_id, s.parent_span_id or "", s.service,
                             s.start_ns, s.end_ns, s.error) for s in run.spans])  # fmt: skip
        tree = span_tree(spans)
        ids = spans.span_id.tolist()
        own = dict(zip(ids, tree.self_ns.tolist(), strict=True))
        return own, dict(zip(ids, tree.clock_shift_ns.tolist(), strict=True))

    truth, _ = by_span(plain)
    found, moved = by_span(skewed)
    # A caller that failed sets no bound, and near the end of the recording a call can fall
    # outside it in one run only: compare spans that succeeded, up to a second before the end.
    kids = {s.span_id: 0 for s in plain.spans}
    for s in plain.spans:
        if s.parent_span_id in kids:
            kids[s.parent_span_id] += 1
    end = skewed.meta["end_ns"]
    assert isinstance(end, int)
    compared = [s for s in skewed.spans if s.span_id in truth and not s.error]
    compared = [s for s in compared if s.end_ns < end - 10**9]
    services = {s.service for s in compared if kids[s.span_id] >= 2}
    assert {"frontend", "checkout"} <= services  # callers of several services are compared
    assert all(found[s.span_id] == truth[s.span_id] for s in compared)
    assert any(moved.values())  # the clocks really were apart


def test_failures_are_judged_on_the_parents_clock() -> None:
    # db runs 30 ahead (the first call proves it). In the second call the parent failed and
    # db seems to outlive it by 20: on the parent's clock db ended 10 earlier, so the failure
    # was the parent's own, not a timeout.
    rows = call("a", (0, 100), (60, 130)) + call("b", (200, 300), (250, 320), failed=True)
    spans = make_spans(rows)
    tree = span_tree(spans)
    i = int(np.flatnonzero(spans.span_id == "bp")[0])
    assert Failure(tree.failure[i]) == Failure.OWN


def test_children_are_put_back_in_the_order_they_started_on_the_parents_clock() -> None:
    # cache runs 25 behind (second trace). In the first, its call seems to start before db's
    # but really started at 30, after it: together they cover 10-50, so web's own time is 60.
    rows = [
        ("t1", "w", "", "web", 0, 100, False),
        ("t1", "x", "w", "db", 10, 40, False),
        ("t1", "y", "w", "cache", 5, 25, False),
        ("t2", "w2", "", "web", 200, 300, False),
        ("t2", "y2", "w2", "cache", 175, 190, False),
    ]
    spans = make_spans(rows)
    tree = span_tree(spans)
    i = int(np.flatnonzero(spans.span_id == "w")[0])
    assert int(tree.self_ns[i]) == 100 - 40
