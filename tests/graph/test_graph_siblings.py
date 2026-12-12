"""Sibling calls: callees of one caller placed against each other on the caller's clock."""

import random

import numpy as np

from tests.graph.spans import Row, make_spans
from tracehound.graph import clock_shifts, link_parents, span_tree
from tracehound.graph.siblings import MIN_CALLS, sibling_constraints

N = MIN_CALLS + 2


def api_calls(
    trace: str, db: tuple[int, int], cache: tuple[int, int], api_end: int = 100
) -> list[Row]:
    """``api`` (0 to ``api_end`` on its clock) calls ``db`` and ``cache``: their (start, end)."""
    return [
        (trace, trace + "a", "", "api", 0, api_end, False),
        (trace, trace + "d", trace + "a", "db", *db, False),
        (trace, trace + "c", trace + "a", "cache", *cache, False),
    ]


def api_self_times(rows: list[Row]) -> list[int]:
    """api's self time in each trace, in the order the traces were built."""
    spans = make_spans(rows)
    tree = span_tree(spans)
    own = {
        str(spans.trace_id[i]): int(tree.self_ns[i]) for i in np.flatnonzero(spans.service == "api")
    }
    return [own[trace] for trace in dict.fromkeys(row[0] for row in rows)]


def shifts_by_id(rows: list[Row]) -> dict[str, int]:
    spans = make_spans(rows)
    found = clock_shifts(spans, link_parents(spans)).tolist()
    return dict(zip(spans.span_id.tolist(), found, strict=True))


def constraints_of(rows: list[Row]) -> list[tuple[int, int, int]]:
    spans = make_spans(rows)
    parent = link_parents(spans)
    child = np.flatnonzero(parent >= 0)
    _, code = np.unique(spans.service, return_inverse=True)
    pairs, pair = np.unique(code[parent[child]] * 3 + code[child], return_inverse=True)
    return sibling_constraints(spans, child, parent, pair, pairs // 3)


def test_calls_made_one_after_another_no_longer_overlap() -> None:
    # On api's clock db runs 10 to 30 + i, then cache until 60 + i; cache's clock is 15 behind,
    # so fitted alone (offset 0 fits every call) it seems to start 15 before db ends.
    rows = [r for i in range(N) for r in api_calls(f"t{i}", (10, 30 + i), (15 + i, 45 + i))]
    assert api_self_times(rows) == [100 - (20 + i) - 30 for i in range(N)]
    shift = shifts_by_id(rows)
    assert shift["t0c"] - shift["t0d"] == -15  # the overlap seen in every call is gone


def test_calls_in_turn_with_small_varying_gaps_as_in_real_traces() -> None:
    # In microseconds: api runs 100 ms; db 20-30 ms, a gap of 0.2-0.8 ms, then cache 20-30 ms,
    # with cache's clock 15 ms behind. The gap varies far less than either call.
    rng = random.Random(4)
    rows, truth = [], []
    for i in range(3 * N):
        db_end = 10_000 + rng.randint(20_000, 30_000)
        cache_start = db_end + rng.randint(200, 800)
        cache_end = cache_start + rng.randint(20_000, 30_000)
        cache = (cache_start - 15_000, cache_end - 15_000)
        rows += api_calls(f"t{i}", (10_000, db_end), cache, api_end=100_000)
        truth.append(100_000 - (db_end - 10_000) - (cache_end - cache_start))
    assert api_self_times(rows) == truth


def test_calls_made_at_the_same_time_start_together_again() -> None:
    # Both start at 10 on api's clock and last 20 + i and 30 - i; cache's clock is 5 behind.
    rows = [r for i in range(N) for r in api_calls(f"t{i}", (10, 30 + i), (5, 35 - i))]
    assert api_self_times(rows) == [100 - max(20 + i, 30 - i) for i in range(N)]


def test_clocks_that_agree_move_nothing_whatever_the_gaps_between_calls() -> None:
    gaps = [r for i in range(N) for r in api_calls(f"t{i}", (10, 30 + i), (31 + 2 * i, 60 + 2 * i))]
    spans = make_spans(gaps)
    assert not clock_shifts(spans, link_parents(spans)).any()


def test_calls_in_a_varying_order_give_no_constraint() -> None:
    rows = [r for i in range(N) for r in api_calls(f"t{i}", (10, 30), (30, 50 + i))]
    rows += [r for i in range(N) for r in api_calls(f"u{i}", (40, 60 + i), (10, 40))]
    assert constraints_of(rows) == []


def test_too_few_calls_give_no_constraint() -> None:
    rows = [
        r for i in range(MIN_CALLS) for r in api_calls(f"t{i}", (10, 30 + i), (30 + i, 50 + 2 * i))
    ]
    assert constraints_of(rows[3:]) == []  # one parent span fewer
    assert len(constraints_of(rows)) == 1


def test_constraints_that_contradict_the_bounds_leave_the_offsets_fitted_alone() -> None:
    # db then cache with no gap: db - cache <= 0. One more call shows db's clock at least 5
    # behind and one cache's at least 5 ahead, which no constraint-abiding offsets allow.
    rows = [r for i in range(N) for r in api_calls(f"t{i}", (10, 30 + i), (30 + i, 60 + 2 * i))]
    rows += [("x", "xa", "", "api", 0, 100, False), ("x", "xd", "xa", "db", -5, 20, False)]
    rows += [("y", "ya", "", "api", 0, 100, False), ("y", "yc", "ya", "cache", 50, 105, False)]
    shift = shifts_by_id(rows)
    assert (shift["xd"], shift["yc"]) == (-5, 5)
