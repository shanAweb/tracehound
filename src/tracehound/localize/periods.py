"""Periods of time: sorted, non-overlapping ``(start_ns, end_ns)`` intervals, end excluded."""

from collections.abc import Iterable

Periods = tuple[tuple[int, int], ...]


def merge(intervals: Iterable[tuple[int, int]]) -> Periods:
    """The union of ``intervals`` as sorted periods; touching intervals join.

    >>> merge([(5, 9), (0, 2), (1, 3), (9, 10)])
    ((0, 3), (5, 10))
    """
    merged: list[list[int]] = []
    for start, end in sorted(intervals):
        if end <= start:
            continue
        if merged and start <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], end)
        else:
            merged.append([start, end])
    return tuple((start, end) for start, end in merged)


def length(periods: Iterable[tuple[int, int]]) -> int:
    """Total time covered by ``periods``."""
    return sum(end - start for start, end in merge(periods))


def overlap(a: Iterable[tuple[int, int]], b: Iterable[tuple[int, int]]) -> Periods:
    """The time covered by both ``a`` and ``b``.

    >>> overlap([(0, 10), (20, 30)], [(5, 25)])
    ((5, 10), (20, 25))
    """
    first, second = merge(a), merge(b)
    found: list[tuple[int, int]] = []
    i = j = 0
    while i < len(first) and j < len(second):
        start = max(first[i][0], second[j][0])
        end = min(first[i][1], second[j][1])
        if end > start:
            found.append((start, end))
        if first[i][1] < second[j][1]:
            i += 1
        else:
            j += 1
    return tuple(found)
