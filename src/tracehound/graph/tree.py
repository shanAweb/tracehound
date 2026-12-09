"""Per-span facts that need the trace tree: each span's parent, its self time, and why it failed.

**Self time** is a span's duration minus the time covered by its child spans. Children are
clipped to the parent's own window, and overlapping (parallel) children are counted once. It
is the time a service spent on its own work, so it does not grow when a callee gets slower.

**Why a failed span failed** is decided from its children, in this order:

- ``CALLEE_ERROR``: one of its child spans failed, so the error came from a callee;
- ``CALLEE_TIMEOUT``: a child span was still running when the parent ended, so the parent gave
  up waiting for it;
- ``OWN``: neither, so the failure began in this span.

For the first two, ``culprit`` is the index of the responsible child span, and
``failure_roots`` follows culprits down to the span where the failure began.

Both compare a child's times with its parent's, and each service stamps its spans with its own
clock. Children are therefore first moved by their service's estimated clock offset from the
parent's service (``clocks.clock_shifts``); when the clocks agree, nothing moves.
"""

from dataclasses import dataclass, fields
from enum import IntEnum
from itertools import groupby

import numpy as np
import numpy.typing as npt

from tracehound.graph.clocks import NO_SPAN as NO_SPAN
from tracehound.graph.clocks import clock_shifts
from tracehound.ingest.spans import ROOT, Spans


class Failure(IntEnum):
    """Why a span failed. ``NONE`` means it did not fail."""

    NONE = 0
    OWN = 1
    CALLEE_ERROR = 2
    CALLEE_TIMEOUT = 3


@dataclass(frozen=True, eq=False, repr=False)
class SpanTree:
    """Facts about every span, as read-only columns aligned with the ``Spans`` rows.

    ``parent[i]`` is the row of span ``i``'s parent, or ``NO_SPAN`` for a root span and for a
    span whose parent was not recorded. ``failure[i]`` holds a ``Failure`` value.
    ``clock_shift_ns[i]`` was subtracted from span ``i``'s times to compare it with its parent:
    its service's estimated clock offset from the parent's service.
    """

    parent: npt.NDArray[np.int64]
    self_ns: npt.NDArray[np.int64]
    failure: npt.NDArray[np.int8]
    culprit: npt.NDArray[np.int64]
    clock_shift_ns: npt.NDArray[np.int64]

    def __post_init__(self) -> None:
        for f in fields(self):
            getattr(self, f.name).setflags(write=False)

    def __len__(self) -> int:
        return len(self.parent)

    def __repr__(self) -> str:
        linked = int(np.count_nonzero(self.parent != NO_SPAN))
        failed = int(np.count_nonzero(self.failure != Failure.NONE))
        return f"SpanTree(n={len(self)}, with_parent={linked}, failed={failed})"


def span_tree(spans: Spans) -> SpanTree:
    """Link every span to its parent and work out its self time and why it failed.

    Child spans are aligned with their parent's clock first: per pair of services, the
    smallest shift that puts every child inside its parent.

    Parameters
    ----------
    spans : Spans
        ``incident.spans``.

    Returns
    -------
    SpanTree
        For every span: its parent, its self time, why it failed, and its clock shift.
    """
    parent = link_parents(spans)
    shift = clock_shifts(spans, parent)
    start, end = spans.start_ns.tolist(), spans.end_ns.tolist()
    # A child's times on its parent's clock.
    begin, finish = (spans.start_ns - shift).tolist(), (spans.end_ns - shift).tolist()
    error = spans.error.tolist()
    covered = [0] * len(spans)
    failure = [Failure.OWN if e else Failure.NONE for e in error]
    culprit = [NO_SPAN] * len(spans)

    order = np.argsort(parent, kind="stable").tolist()
    for p, group in groupby(order, key=lambda i: int(parent[i])):
        if p == NO_SPAN:
            continue
        kids = sorted(group, key=lambda k: (begin[k], k))  # in the order they started
        covered[p] = _union_inside(start[p], end[p], [(begin[k], finish[k]) for k in kids])
        if error[p]:
            failure[p], culprit[p] = _why_failed(end[p], kids, finish, error)

    return SpanTree(
        parent=parent,
        self_ns=spans.duration_ns - np.array(covered, dtype=np.int64),
        failure=np.array(failure, dtype=np.int8),
        culprit=np.array(culprit, dtype=np.int64),
        clock_shift_ns=shift,
    )


def failure_roots(tree: SpanTree) -> npt.NDArray[np.int64]:
    """Row of the span where each failed span's failure began, or ``NO_SPAN`` if it did not fail.

    The failure is followed from culprit to culprit until it reaches a span that failed on its
    own (``OWN``), or a callee that was merely slow: the caller gave up waiting, so that is
    where the failure began, whatever made the callee slow.
    """
    passed_on = (tree.failure == Failure.CALLEE_ERROR) | (tree.failure == Failure.CALLEE_TIMEOUT)
    target = np.where(passed_on, tree.culprit, np.arange(len(tree)))
    while True:  # pointer jumping: halves the remaining chain length on every pass
        jumped = target[target]
        if np.array_equal(jumped, target):
            break
        target = jumped
    return np.where(tree.failure != Failure.NONE, target, NO_SPAN)


def link_parents(spans: Spans) -> npt.NDArray[np.int64]:
    """Row of each span's parent (same trace, matching span ID), or ``NO_SPAN``."""
    trace_ids = spans.trace_id.tolist()
    row = {key: i for i, key in enumerate(zip(trace_ids, spans.span_id.tolist(), strict=True))}
    keys = zip(trace_ids, spans.parent_span_id.tolist(), strict=True)
    parent = np.array(
        [NO_SPAN if p == ROOT else row.get((t, p), NO_SPAN) for t, p in keys], dtype=np.int64
    )
    parent[parent == np.arange(len(parent))] = NO_SPAN  # a span cannot be its own parent
    return parent


def _union_inside(lo: int, hi: int, intervals: list[tuple[int, int]]) -> int:
    """Length of the union of ``intervals`` (sorted by start), clipped to ``[lo, hi)``.

    >>> _union_inside(0, 100, [(10, 30), (20, 50), (90, 120)])  # 10-50 and 90-100
    50
    """
    covered, reach = 0, lo
    for start, end in intervals:
        start, end = max(start, reach), min(end, hi)
        if end > start:
            covered += end - start
            reach = end
    return covered


def _why_failed(
    parent_end: int, kids: list[int], end: list[int], error: list[bool]
) -> tuple[Failure, int]:
    failed = [k for k in kids if error[k]]
    if failed:  # the first child to fail is the one that brought the parent down
        return Failure.CALLEE_ERROR, min(failed, key=lambda k: (end[k], k))
    late = [k for k in kids if end[k] > parent_end]
    if late:  # the earliest call still running when the parent gave up
        return Failure.CALLEE_TIMEOUT, late[0]
    return Failure.OWN, NO_SPAN
