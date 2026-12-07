"""The blame walk: a random walk over the call graph, from anomalous callers to anomalous callees.

A walker starts at an anomalous service, picked in proportion to its strength. There it asks
"could one of my callees have caused this?" An anomalous callee can explain only the part of
the caller's anomalous time during which it was anomalous too, so the walker moves on with
probability ``alpha`` x the share of the caller's anomalous time that its anomalous callees
cover, to one of them in proportion to strength x overlap. Otherwise it stops and blames the
service it is at. Blame therefore collects where a fault began: at anomalous services whose
trouble no anomalous callee explains.

Faults travel from callee to caller, so the walk must go the other way, from caller to callee.
On the chain ``checkout -> cart -> payments-db`` with all three anomalous at once, walking the
call graph blames payments-db; walking it reversed blames checkout, the victim (see the tests).

When every callee covers its caller's whole anomaly (or ``active`` is not given), this is a
personalized PageRank with restart probability ``1 - alpha``: the shares are the same. The
difference is a callee that was anomalous for only part of the time. PageRank would let the
walker stay at the caller and try again on every step, so a callee covering 22% of its caller's
anomaly took 0.53 of the blame against the caller's 0.35 (a dev seed); here the caller keeps
the share that its callees do not cover.
"""

from collections.abc import Iterable, Mapping

import numpy as np

from tracehound.localize.periods import Periods, length, overlap

ALPHA = 0.85  # PageRank's usual damping; 0.5 or 0.99 moves dev Top-1 by at most 1 of 160


def blame_walk(
    edges: Iterable[tuple[str, str]],
    strength: Mapping[str, float],
    active: Mapping[str, Periods] | None = None,
    alpha: float = ALPHA,
) -> dict[str, float]:
    """Share of blame for every service in ``strength`` (they sum to 1).

    ``edges`` are ``(caller, callee)`` pairs. ``strength`` maps each anomalous service to the
    strength of its evidence (> 0). ``active`` maps each to the periods in which it was
    anomalous; without it, every anomalous callee explains its caller's whole anomaly. The
    expected visits are solved exactly as a linear system, so no iteration count or tolerance
    affects the result.

    >>> chain = [("checkout", "cart"), ("cart", "payments-db")]
    >>> shares = blame_walk(chain, {"checkout": 1.0, "cart": 1.0, "payments-db": 1.0})
    >>> {s: round(v, 2) for s, v in shares.items()}
    {'cart': 0.09, 'checkout': 0.05, 'payments-db': 0.86}
    >>> brief = {"checkout": ((0, 100),), "cart": ((0, 100),), "payments-db": ((40, 50),)}
    >>> shares = blame_walk(chain, {"checkout": 1.0, "cart": 1.0, "payments-db": 1.0}, brief)
    >>> {s: round(v, 2) for s, v in shares.items()}  # payments-db explains 10% of cart's time
    {'cart': 0.56, 'checkout': 0.05, 'payments-db': 0.39}
    """
    if not 0 < alpha < 1:
        raise ValueError(f"alpha must be between 0 and 1, got {alpha}")
    if not strength:
        return {}
    if min(strength.values()) <= 0:
        raise ValueError("strength must be positive")
    nodes = sorted(strength)
    index = {s: i for i, s in enumerate(nodes)}
    callees: dict[str, list[str]] = {}
    for caller, callee in sorted(set(edges)):
        if caller in index and callee in index and caller != callee:
            callees.setdefault(caller, []).append(callee)
    move = np.zeros((len(nodes), len(nodes)))
    for caller, found in callees.items():
        reach = _reach(caller, found, strength, active)
        for callee, p in reach.items():
            move[index[caller], index[callee]] = alpha * p
    start = np.array([strength[s] for s in nodes]) / sum(strength.values())
    visits = np.linalg.solve((np.eye(len(nodes)) - move).T, start)
    blame = visits * (1.0 - move.sum(axis=1))  # the walker stops where it does not move on
    blame /= blame.sum()
    return {s: float(blame[index[s]]) for s in nodes}


def _reach(
    caller: str,
    callees: list[str],
    strength: Mapping[str, float],
    active: Mapping[str, Periods] | None,
) -> dict[str, float]:
    """Probability (before ``alpha``) that the walker moves from ``caller`` to each callee."""
    if active is None:
        share = dict.fromkeys(callees, 1.0)
        covered = 1.0
    else:
        mine = active[caller]
        whole = length(mine)
        if whole == 0:
            return {}
        share = {c: length(overlap(mine, active[c])) / whole for c in callees}
        either = tuple(p for c in callees for p in active[c])
        covered = length(overlap(mine, either)) / whole
    weight = {c: strength[c] * share[c] for c in callees}
    total = sum(weight.values())
    return {c: covered * w / total for c, w in weight.items() if w > 0} if total > 0 else {}
