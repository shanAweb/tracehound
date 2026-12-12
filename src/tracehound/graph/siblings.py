"""How a caller's calls sit next to each other, as constraints on their clock offsets.

Skew moves every span of a callee service by one constant, so the clock offset between two
callees of the same caller cancels out of any relation between their spans that is steady from
call to call. A caller makes its calls either one after another, so the gap from the first call's
end to the next call's start barely varies, or all at once, so their starts barely differ. For
each pair of callee services A and B, over the parent spans that made one call to each, three
relations are measured: ``start(B) - end(A)``, ``start(A) - end(B)`` and ``start(B) - start(A)``.
The steadiest (smallest interquartile range) is trusted only if it varies at most half as much as
the next steadiest, over at least ``MIN_CALLS`` parent spans. It becomes a constraint on
``d(C)``, the offset of callee C's clock from the caller's:

- A, then B: ``d(B) - d(A) <= min(start(B) - end(A))``. B started after A ended, so on the
  caller's clock no two calls overlap, whatever the gap between them.
- together: ``d(B) - d(A) = median(start(B) - start(A))``, as the calls start at the same time.

A relation that is not clearly steady (calls in a varying order, or a caller that works a varying
time between calls) gives no constraint, and each callee keeps the offset fitted to it alone.
"""

from itertools import combinations

import numpy as np
import numpy.typing as npt

from tracehound.ingest.spans import Spans

MIN_CALLS = 10  # parent spans that made both calls, before their relation is trusted
_NEXT = 2.0  # the steadiest relation must vary at most half as much as the next steadiest

# ``(u, v, w)``: the offsets of pairs u and v must satisfy ``offset[v] - offset[u] <= w``.
Constraint = tuple[int, int, int]


def sibling_constraints(
    spans: Spans,
    child: npt.NDArray[np.int64],
    parent: npt.NDArray[np.int64],
    pair: npt.NDArray[np.int64],
    caller: npt.NDArray[np.int64],
) -> list[Constraint]:
    """Constraints between the clock offsets of callee services that share a caller.

    ``child`` lists the rows of spans with a parent, ``pair`` the (caller, callee) service pair
    of each, and ``caller`` the caller service of each pair. Offsets are indexed by pair.
    """
    key = parent[child] * len(caller) + pair
    _, first, count = np.unique(key, return_index=True, return_counts=True)
    once = first[count == 1]  # parent spans that called a service more than once: no relation
    child, pair = child[once], pair[once]
    up = parent[child]
    found: list[Constraint] = []
    for service in np.unique(caller[pair]).tolist():
        mine = caller[pair] == service
        callees = np.unique(pair[mine])
        if len(callees) < 2:
            continue
        rows, row = np.unique(up[mine], return_inverse=True)
        table = np.full((len(rows), len(callees)), -1, dtype=np.int64)
        table[row, np.searchsorted(callees, pair[mine])] = child[mine]
        for a, b in combinations(range(len(callees)), 2):
            both = (table[:, a] >= 0) & (table[:, b] >= 0)
            if np.count_nonzero(both) < MIN_CALLS:
                continue
            ends = (int(callees[a]), int(callees[b]))
            for u, v, w in _relation(spans, table[both, a], table[both, b]):
                found.append((ends[u], ends[v], w))
    return found


def _relation(spans: Spans, a: npt.NDArray[np.int64], b: npt.NDArray[np.int64]) -> list[Constraint]:
    """Constraints between A (0) and B (1), from their calls in the same parent spans."""
    start, end = spans.start_ns, spans.end_ns
    candidates = {
        "a, then b": start[b] - end[a],
        "b, then a": start[a] - end[b],
        "together": start[b] - start[a],
    }
    spread = {name: _iqr(gap) for name, gap in candidates.items()}
    best, runner_up = sorted(spread, key=lambda name: spread[name])[:2]
    if spread[runner_up] == 0 or spread[best] * _NEXT > spread[runner_up]:
        return []  # no relation is clearly steadier than the others
    gap = candidates[best]
    if best == "a, then b":
        return [(0, 1, int(gap.min()))]
    if best == "b, then a":
        return [(1, 0, int(gap.min()))]
    middle = int(np.round(np.median(gap)))
    return [(0, 1, middle), (1, 0, -middle)]


def _iqr(values: npt.NDArray[np.int64]) -> float:
    high, low = np.percentile(values, [75, 25])
    return float(high - low)
