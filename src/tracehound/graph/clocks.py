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
parent with one kind of callee gets its exact self time back (dev seeds, clocks 10 or 30 ms
apart: cart, catalog and payments exact in every span). A parent that calls several services
one after another can still see them overlap, because each callee's offset is estimated on its
own: checkout's median self-time error at 10 ms fell from 11.6 to 2.4 ms, not to 0.
"""

import numpy as np
import numpy.typing as npt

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
    offset = np.where(highest < 0, highest, np.where(lowest > 0, lowest, 0))
    offset[lowest > highest] = 0  # no single offset fits every call: leave the pair alone
    offset[pairs // len(names) == pairs % len(names)] = 0  # same service, same clock
    shift[child] = offset[pair]
    return shift
