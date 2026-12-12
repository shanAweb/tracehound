"""Clock skew between services, estimated from the spans themselves.

Each service stamps its spans with its own host's clock, and hosts disagree by a few
milliseconds or more. A child span can then seem to start before its parent or end after it.
Self time clips children to the parent's window, so the part that seems to stick out is counted
as the parent's own work: with clocks 28 ms apart, cart's self time read 33.9 ms instead of
6.0 ms, which hid a 30% slowdown.

For one caller service and one callee service, let ``d`` be how far the callee's clock is ahead
of the caller's. Every recorded call bounds it from both sides:

- a callee cannot start before its caller, so ``d <= start(child) - start(parent)``;
- a caller that succeeded waited for its callee, so ``d >= end(child) - end(parent)``. A caller
  that failed may have given up waiting, so its calls set no lower bound.

If ``d = 0`` satisfies every call, the clocks agree as far as the data can tell and nothing
moves. Otherwise the callee's spans are moved, for comparison with their parents only, by the
smallest amount that makes every call fit (the bound nearest to 0). If no single offset fits
every call (the clocks drifted, or calls are asynchronous), the pair is left as recorded.

The true offset lies between the bounds, so a child always ends up inside its parent, and a
parent with one kind of callee gets its exact self time back. A parent that calls several
services also needs its calls placed right against each other: fitted one by one, they can
overlap on its clock. Sibling calls add constraints between their callees' offsets (see
``siblings.py``). If the offsets fitted one by one break them, the offsets of that caller's
callees are moved as little as possible, the largest move being the smallest it can be, to the
middle of the offsets that then satisfy every bound and constraint. If none do, they stay as
fitted one by one.
"""

import numpy as np
import numpy.typing as npt

from tracehound.graph.siblings import Constraint, sibling_constraints
from tracehound.ingest.spans import Spans

NO_SPAN = -1  # in ``parent`` and ``culprit``: there is no such span
_LOWEST, _HIGHEST = np.iinfo(np.int64).min, np.iinfo(np.int64).max


def clock_shifts(spans: Spans, parent: npt.NDArray[np.int64]) -> npt.NDArray[np.int64]:
    """For every span, the nanoseconds to subtract from its times when comparing it with its
    parent: the estimated offset of its service's clock from its parent's service's clock.
    0 for spans without a parent and for calls inside one service (one clock)."""
    shift = np.zeros(len(spans), dtype=np.int64)
    child = np.flatnonzero(parent != NO_SPAN)
    if len(child) == 0:
        return shift
    up = parent[child]
    names, code = np.unique(spans.service, return_inverse=True)
    pairs, pair = np.unique(code[up] * len(names) + code[child], return_inverse=True)
    highest = np.full(len(pairs), _HIGHEST, dtype=np.int64)
    np.minimum.at(highest, pair, spans.start_ns[child] - spans.start_ns[up])
    waited = ~spans.error[up]
    lowest = np.full(len(pairs), _LOWEST, dtype=np.int64)
    np.maximum.at(lowest, pair[waited], (spans.end_ns[child] - spans.end_ns[up])[waited])
    usable = (lowest <= highest) & (pairs // len(names) != pairs % len(names))
    offset = np.where(highest < 0, highest, np.where(lowest > 0, lowest, 0))
    offset[~usable] = 0  # no single offset fits every call, or one service and one clock
    constraints = sibling_constraints(spans, child, parent, pair, pairs // len(names))
    kept = [(u, v, w) for u, v, w in constraints if usable[u] and usable[v]]
    if kept:
        offset = _settle(offset, lowest, highest, kept)
    shift[child] = offset[pair]
    return shift


def _settle(
    fitted: npt.NDArray[np.int64],
    lowest: npt.NDArray[np.int64],
    highest: npt.NDArray[np.int64],
    constraints: list[Constraint],
) -> npt.NDArray[np.int64]:
    """Offsets that satisfy the constraints, as near as possible to the ones fitted one by one.

    The pairs linked by constraints form groups, solved one at a time. Bounds and constraints
    are difference constraints, so Bellman-Ford finds the highest and the lowest offsets within
    ``r`` of the fitted ones, if any; a binary search finds the smallest such ``r``.
    """
    offset = fitted.copy()
    for group in _groups(constraints):
        node = {p: i for i, p in enumerate(group, start=1)}  # node 0: the caller's own clock
        links = [(node[u], node[v], w) for u, v, w in constraints if u in node]
        box = [(int(fitted[p]), int(lowest[p]), int(highest[p])) for p in group]
        if _shortest(_within(0, box, links)) is not None:
            continue  # the fitted offsets already satisfy every constraint
        if _shortest(_within(_ANY, box, links)) is None:
            continue  # the constraints contradict the bounds: keep the fitted offsets
        bad, good = 0, _ANY
        while good - bad > 1:
            r = (bad + good) // 2
            bad, good = (bad, r) if _shortest(_within(r, box, links)) is not None else (r, good)
        edges = _within(good, box, links)
        high, low = _shortest(edges), _shortest([(v, u, w) for u, v, w in edges])
        assert high is not None and low is not None
        for p, i in node.items():
            offset[p] = (high[i] - low[i]) // 2  # the middle; low holds negated offsets
    return offset


_ANY = 1 << 62  # a move larger than any clock offset


def _within(r: int, box: list[tuple[int, int, int]], links: list[Constraint]) -> list[Constraint]:
    """The constraints, plus each offset's bounds narrowed to within ``r`` of its fitted value."""
    edges = list(links)
    for i, (fitted, lowest, highest) in enumerate(box, start=1):
        edges += [(0, i, min(highest, fitted + r)), (i, 0, -max(lowest, fitted - r))]
    return edges


def _groups(constraints: list[Constraint]) -> list[list[int]]:
    """The pairs linked to each other by constraints, each group sorted."""
    root: dict[int, int] = {}

    def find(p: int) -> int:
        while root.setdefault(p, p) != p:
            p = root[p]
        return p

    for u, v, _ in constraints:
        root[find(u)] = find(v)
    members: dict[int, list[int]] = {}
    for p in sorted(root):
        members.setdefault(find(p), []).append(p)
    return list(members.values())


def _shortest(edges: list[Constraint]) -> list[int] | None:
    """Bellman-Ford distances from node 0, which reaches every node; ``None`` on a negative
    cycle. For constraints ``d[v] - d[u] <= w`` with ``d[0] = 0``, they are the highest
    solution; with every edge reversed, the negated lowest one."""
    n = 1 + max(max(u, v) for u, v, _ in edges)
    dist: list[int | None] = [0] + [None] * (n - 1)
    for _ in range(n):
        changed = False
        for u, v, w in edges:
            here, there = dist[u], dist[v]
            if here is not None and (there is None or here + w < there):
                dist[v], changed = here + w, True
        if not changed:
            return [d if d is not None else 0 for d in dist]
    return None
