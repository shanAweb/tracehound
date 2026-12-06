"""Worker pools for the queueing model (``Realism.queueing``): first come, first served.

A service has ``capacity`` workers (rounded down, at least one). A request is in the service
from its arrival until its span ends; it holds a worker from when it starts work. A request
arriving at ``t`` finds ``n`` requests that arrived before it still in the service. If
``n < workers`` it starts at once. Otherwise it waits for ``n - workers + 1`` of them to
leave: each departure frees a worker, and the ones that arrived earlier take them first.

Requests are simulated one at a time, in order of arrival at the entry service, so a service
does not see them in time order: a slow caller can deliver its calls hundreds of milliseconds
out of order. The rule above counts only requests that arrived *before* ``t``, so a request is
never held up by one that arrived after it. The one approximation: requests simulated later
that arrive before ``t`` are not yet known, so they are not counted.
"""

import math
from bisect import bisect_right, insort

from tracehound.sim.topology import Topology

FORGET_NS = 60_000_000_000  # departures this far before an arrival can no longer matter


class WorkerPools:
    """Arrival and departure of every request each service accepted, ordered by departure."""

    def __init__(self, topology: Topology, limit_ns: int) -> None:
        self._workers = {
            name: max(1, math.floor(s.capacity)) for name, s in topology.services.items()
        }
        self._stays: dict[str, list[tuple[int, int]]] = {name: [] for name in topology.services}
        self._limit_ns = limit_ns

    def acquire(self, service: str, arrival_ns: int) -> int | None:
        """When a request arriving at ``arrival_ns`` starts work, or None if it is rejected
        (it would wait longer than the limit). Report an accepted request's end to ``release``."""
        stays = self._stays[service]
        old = bisect_right(stays, (arrival_ns - FORGET_NS, -1))
        if old > 1000:
            del stays[:old]
        later = bisect_right(stays, (arrival_ns, math.inf))
        ahead = [end for end, arrived in stays[later:] if arrived <= arrival_ns]
        waits_for = len(ahead) - self._workers[service] + 1
        begin = arrival_ns if waits_for <= 0 else max(arrival_ns, ahead[waits_for - 1])
        return None if begin - arrival_ns > self._limit_ns else begin

    def release(self, service: str, arrival_ns: int, end_ns: int) -> None:
        """The request that arrived at ``arrival_ns`` left at ``end_ns`` (its span ended)."""
        insort(self._stays[service], (end_ns, arrival_ns))
