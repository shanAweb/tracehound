"""``span_tree`` on hand-built traces: parents, self time, why each span failed and where."""

import numpy as np
import pytest

from tests.graph.spans import Row, make_spans, row_of
from tracehound.graph import NO_SPAN, Failure, SpanTree, failure_roots, link_parents, span_tree
from tracehound.ingest import Spans

ROWS: list[Row] = [
    # Parallel calls: b and c overlap; d seems to outlive a, which succeeded (so it waited).
    ("t1", "a", "", "web", 0, 100, False),
    ("t1", "b", "a", "db", 10, 30, False),
    ("t1", "c", "a", "db", 20, 50, False),
    ("t1", "d", "a", "cache", 90, 120, False),
    # An error that began in r and travelled up through q to p.
    ("t2", "p", "", "web", 0, 60, True),
    ("t2", "q", "p", "api", 5, 40, True),
    ("t2", "r", "q", "db", 10, 20, True),
    # x gave up waiting for y (y outlived x) and failed: a timeout.
    ("t3", "x", "", "web", 0, 50, True),
    ("t3", "y", "x", "slow", 5, 500, False),
    # m failed after its call returned fine: its own failure.
    ("t4", "m", "", "web", 0, 10, True),
    ("t4", "n", "m", "db", 2, 5, False),
    # An unrecorded parent, a span naming itself as parent, an internal span, clock skew.
    ("t5", "orphan", "missing", "api", 0, 7, False),
    ("t5", "self", "self", "api", 0, 9, False),
    ("t6", "h", "", "api", 0, 10, False),
    ("t6", "h2", "h", "api", -5, 5, False),  # same service; starts before its parent
]


@pytest.fixture(scope="module")
def spans() -> Spans:
    return make_spans(ROWS)


@pytest.fixture(scope="module")
def tree(spans: Spans) -> SpanTree:
    return span_tree(spans)


def test_parents_are_linked_within_their_trace(spans: Spans, tree: SpanTree) -> None:
    def parent_id(span_id: str) -> str:
        p = tree.parent[row_of(spans, span_id)]
        return "" if p == NO_SPAN else str(spans.span_id[p])

    assert [parent_id(s) for s in ("a", "b", "c", "q", "r", "y")] == ["", "a", "a", "p", "q", "x"]
    assert parent_id("orphan") == "" and parent_id("self") == ""


def test_self_time_counts_overlapping_children_once(spans: Spans, tree: SpanTree) -> None:
    def self_ns(span_id: str) -> int:
        return int(tree.self_ns[row_of(spans, span_id)])

    # a waited for d, so cache's clock runs at least 20 ns ahead of web's: d is compared with
    # a at 70-100. Children then cover 10-50 and 70-100.
    assert int(tree.clock_shift_ns[row_of(spans, "d")]) == 20
    assert self_ns("a") == 100 - (40 + 30)
    assert self_ns("x") == 5  # x gave up on y (it failed), so y's end says nothing about clocks
    assert self_ns("h") == 5  # one service, one clock: the child counts only inside the window
    assert self_ns("orphan") == 7 and self_ns("b") == 20


def test_each_failure_is_traced_to_where_it_began(spans: Spans, tree: SpanTree) -> None:
    def why(span_id: str) -> tuple[Failure, str]:
        i = row_of(spans, span_id)
        culprit = tree.culprit[i]
        return Failure(tree.failure[i]), "" if culprit == NO_SPAN else str(spans.span_id[culprit])

    assert why("r") == (Failure.OWN, "")
    assert why("q") == (Failure.CALLEE_ERROR, "r")
    assert why("p") == (Failure.CALLEE_ERROR, "q")
    assert why("x") == (Failure.CALLEE_TIMEOUT, "y")
    assert why("m") == (Failure.OWN, "")
    assert why("a") == (Failure.NONE, "")  # a did not fail


def test_the_first_failing_callee_is_the_culprit() -> None:
    spans = make_spans(
        [
            ("t", "root", "", "web", 0, 100, True),
            ("t", "late", "root", "db", 5, 80, True),
            ("t", "early", "root", "api", 10, 30, True),
        ]
    )
    tree = span_tree(spans)
    assert spans.span_id[tree.culprit[row_of(spans, "root")]] == "early"


def test_a_failing_callee_explains_a_failure_before_a_slow_one() -> None:
    spans = make_spans(
        [
            ("t", "root", "", "web", 0, 50, True),
            ("t", "slow", "root", "db", 5, 90, False),  # still running when root ended
            ("t", "bad", "root", "api", 10, 20, True),
        ]
    )
    tree = span_tree(spans)
    root = row_of(spans, "root")
    assert Failure(tree.failure[root]) == Failure.CALLEE_ERROR
    assert spans.span_id[tree.culprit[root]] == "bad"


def test_columns_are_read_only_and_aligned(spans: Spans, tree: SpanTree) -> None:
    assert len(tree) == len(spans)
    with pytest.raises(ValueError):
        tree.self_ns[0] = 0
    assert repr(tree) == "SpanTree(n=15, with_parent=8, failed=5)"


def test_parents_need_the_same_trace() -> None:
    spans = make_spans([("t1", "a", "", "web", 0, 9, False), ("t2", "b", "a", "db", 1, 2, False)])
    assert link_parents(spans).tolist() == [NO_SPAN, NO_SPAN]


def test_spans_without_children_keep_their_whole_duration(spans: Spans, tree: SpanTree) -> None:
    leaves = ~np.isin(np.arange(len(spans)), tree.parent)
    assert np.array_equal(tree.self_ns[leaves], spans.duration_ns[leaves])


def test_failure_roots_follow_culprits_to_where_the_failure_began(
    spans: Spans, tree: SpanTree
) -> None:
    roots = failure_roots(tree)

    def root(span_id: str) -> str:
        r = roots[row_of(spans, span_id)]
        return "" if r == NO_SPAN else str(spans.span_id[r])

    assert [root(s) for s in ("p", "q", "r", "m")] == ["r", "r", "r", "m"]
    assert root("x") == "y"  # x timed out on y: y was slow, so the failure began there
    assert root("a") == root("y") == ""  # spans that did not fail have no root


def test_failure_roots_cross_errors_and_timeouts() -> None:
    spans = make_spans(
        [
            ("t", "A", "", "web", 0, 50, True),  # B failed: a callee error
            ("t", "B", "A", "api", 5, 40, True),  # gave up on C: a timeout
            ("t", "C", "B", "db", 10, 500, False),  # slow, never failed
        ]
    )
    roots = failure_roots(span_tree(spans))
    assert roots[row_of(spans, "A")] == roots[row_of(spans, "B")] == row_of(spans, "C")
    assert roots[row_of(spans, "C")] == NO_SPAN
