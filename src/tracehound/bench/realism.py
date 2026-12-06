"""Realism settings for the benchmarks: each knob on its own, and all of them together.

=============  ===============================================================================
setting        what changes (see ``tracehound.sim.realism`` for the model)
=============  ===============================================================================
``clean``      nothing: the plain simulator
``skew``       every service's clock is off by a fixed amount, normal with sd 10 ms
``parallel``   every service makes all its calls at once
``untraced``   one service other than the entry emits no spans, only metrics
``queueing``   requests wait for a free worker; one that would wait over 1 s is rejected
``unrelated``  a transient fault in another service, at a random time (faulted runs only)
``all``        all of the above
=============  ===============================================================================

The unrelated fault is a transient, like a pod restart or a pause: an error burst (5-20% of
requests fail) or a slowdown (+50 to 300 ms), lasting 2-10 s and starting anywhere in the
run. It is big enough to be detected. It is a distraction, not a second incident: the
benchmark scores the planted fault.

Each scenario's choices for these knobs (the untraced service, the unrelated fault) come
from their own random stream, seeded by the scenario's seed, and are drawn the same way in
every setting. So ``untraced`` and ``all`` hide the same service for the same seed, and the
planted fault and the traffic are the same in every setting.
"""

import random
from typing import Literal, get_args

from tracehound.sim import Fault, Realism, Topology
from tracehound.sim.faults import FaultKind

Setting = Literal["clean", "skew", "parallel", "untraced", "queueing", "unrelated", "all"]
SETTINGS: tuple[Setting, ...] = get_args(Setting)
SKEW_MS = 10.0
QUEUE_LIMIT_MS = 1000.0
UNRELATED_KINDS: tuple[FaultKind, ...] = ("error", "latency")


def realism_for(
    setting: Setting, seed: int, topology: Topology, cause: str | None, duration_s: float
) -> tuple[Realism, tuple[Fault, ...]]:
    """The realism and the unrelated faults of one scenario under ``setting``.

    ``cause`` is the planted fault's service (None for a healthy run, which gets no unrelated
    fault: it would no longer be healthy).

    >>> from tracehound.sim import example
    >>> realism, extra = realism_for("all", 1, example("shop"), "cart", 600.0)
    >>> realism.untraced, realism.clock_skew_ms, [(f.kind, f.service, f.at) for f in extra]
    (('catalog-db',), 10.0, [('latency', 'payments-db', 380.986)])
    """
    if setting not in SETTINGS:
        raise ValueError(f"unknown realism setting {setting!r}; use one of {SETTINGS}")
    rng = random.Random(f"tracehound-realism-{seed}")
    hidden = rng.choice([s for s in topology.service_names if s != topology.entry])
    unrelated = _unrelated_fault(rng, topology, cause, duration_s)
    on = {knob: setting in (knob, "all") for knob in SETTINGS}
    realism = Realism(
        clock_skew_ms=SKEW_MS if on["skew"] else 0.0,
        parallel_calls=on["parallel"],
        untraced=(hidden,) if on["untraced"] else (),
        queueing=on["queueing"],
        queue_limit_ms=QUEUE_LIMIT_MS,
    )
    extra = (unrelated,) if on["unrelated"] and cause is not None else ()
    return realism, extra


def _unrelated_fault(
    rng: random.Random, topology: Topology, cause: str | None, duration_s: float
) -> Fault:
    service = rng.choice([s for s in topology.service_names if s != cause])
    kind = rng.choice(UNRELATED_KINDS)
    strength = rng.uniform(0.05, 0.2) if kind == "error" else rng.uniform(50.0, 300.0)
    lasts = rng.uniform(2.0, 10.0)
    at = rng.uniform(0.0, max(0.0, duration_s - lasts))
    return Fault(kind, service, round(at, 3), round(lasts, 3), round(strength, 3))
