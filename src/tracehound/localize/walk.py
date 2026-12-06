"""The blame walk: a personalized PageRank over the call graph, walking from callers to callees.

A walker starts at an anomalous service, picked in proportion to the evidence of its anomaly.
At each step it asks "could one of my callees have caused this?" and moves to an anomalous
callee, again picked in proportion to evidence. A service with no anomalous callee keeps the
walker. With probability ``1 - alpha`` per step, the walker starts over. Blame is the share of
time the walker spends at each anomalous service, so it collects in anomalous services that
no anomalous callee can explain: where a fault began.

Faults travel from callee to caller, so the walk must go the other way, from caller to callee.
On the chain ``checkout -> cart -> payments-db`` with all three anomalous, walking the call
graph blames payments-db; walking it reversed blames checkout, the victim (see the tests).
"""

from collections.abc import Iterable, Mapping

import numpy as np

ALPHA = 0.85  # PageRank's usual damping; dev seeds gave the same ranking from 0.5 to 0.99


def blame_walk(
    edges: Iterable[tuple[str, str]], evidence: Mapping[str, float], alpha: float = ALPHA
) -> dict[str, float]:
    """Share of blame for every service in ``evidence`` (they sum to 1).

    ``edges`` are ``(caller, callee)`` pairs. ``evidence`` maps each anomalous service to the
    strength of its anomaly (> 0). Services in ``edges`` without evidence only pass the walker
    on. The stationary visits are solved exactly as a linear system, so no iteration count or
    tolerance affects the result.

    >>> shares = blame_walk([("checkout", "cart"), ("cart", "payments-db")],
    ...                     {"checkout": 1.0, "cart": 1.0, "payments-db": 1.0})
    >>> {s: round(v, 2) for s, v in shares.items()}
    {'cart': 0.09, 'checkout': 0.05, 'payments-db': 0.86}
    """
    if not 0 < alpha < 1:
        raise ValueError(f"alpha must be between 0 and 1, got {alpha}")
    if not evidence:
        return {}
    if min(evidence.values()) <= 0:
        raise ValueError("evidence must be positive")
    edges = sorted(set(edges))
    nodes = sorted({s for edge in edges for s in edge} | set(evidence))
    index = {s: i for i, s in enumerate(nodes)}
    weights = np.zeros((len(nodes), len(nodes)))
    for caller, callee in edges:
        if callee in evidence and callee != caller:
            weights[index[caller], index[callee]] = evidence[callee]
    stuck = np.flatnonzero(weights.sum(axis=1) == 0)
    weights[stuck, stuck] = 1.0  # no anomalous callee: the walker stays
    step = weights / weights.sum(axis=1, keepdims=True)
    restart = np.array([evidence.get(s, 0.0) for s in nodes])
    restart /= restart.sum()
    # Stationary visits v satisfy v = (1 - alpha) * restart + alpha * v @ step.
    visits = np.linalg.solve((np.eye(len(nodes)) - alpha * step).T, (1 - alpha) * restart)
    total = sum(visits[index[s]] for s in evidence)
    return {s: float(visits[index[s]] / total) for s in sorted(evidence)}
