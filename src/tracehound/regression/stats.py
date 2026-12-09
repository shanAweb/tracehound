"""Statistics for comparing one run with a few baseline runs, over many checks at once.

**Moderated variance** (Smyth 2004, the method behind limma for gene expression, which has the
same shape of problem: many quantities, few replicates). With 3 baseline runs each check's
variance rests on 2 degrees of freedom, and a t-test on 2 degrees of freedom is very weak: on
dev seeds it missed 12 of 80 clean +30% regressions. Checks of the same signal across services
vary alike, so each check's variance is shrunk toward a prior estimated from all of them,
which adds the prior's degrees of freedom. A check whose spread really is larger keeps most of
it: the prior's weight shrinks when the variances disagree.

**Holm's step-down correction** keeps the chance that a clean run fails *any* of its checks
under ``alpha``, whatever the number of checks.
"""

import math
from collections.abc import Sequence

import numpy as np
from scipy import special


def prior(variances: Sequence[float], df: int) -> tuple[float, float]:
    """``(d0, s0_squared)``: the prior's degrees of freedom and variance, estimated from the
    sample variances (each with ``df`` degrees of freedom) of checks expected to vary alike.

    ``d0`` is ``inf`` when the variances agree more than sampling alone would make them, and
    0 when there are too few positive variances to say.
    """
    positive = np.array([v for v in variances if v > 0], dtype=float)
    if len(positive) < 3:
        return 0.0, 0.0
    e = np.log(positive) - special.digamma(df / 2) + math.log(df / 2)
    excess = float(np.var(e, ddof=1) - special.polygamma(1, df / 2))
    if excess <= 0:
        return math.inf, float(np.exp(np.mean(e)))
    d0 = 2 * _trigamma_inverse(excess)
    return d0, float(np.exp(np.mean(e) + special.digamma(d0 / 2) - math.log(d0 / 2)))


def moderate(variance: float, df: int, d0: float, s0: float) -> tuple[float, float]:
    """The moderated variance and its degrees of freedom.

    >>> moderate(4.0, 2, 2.0, 1.0)
    (2.5, 4.0)
    """
    if math.isinf(d0):
        return s0, math.inf
    if d0 <= 0:
        return variance, float(df)
    return (d0 * s0 + df * variance) / (d0 + df), df + d0


def holm(p_values: Sequence[float]) -> list[float]:
    """Holm-adjusted p-values, in the input's order.

    >>> holm([0.01, 0.04, 0.03])
    [0.03, 0.06, 0.06]
    """
    order = sorted(range(len(p_values)), key=lambda i: p_values[i])
    adjusted = [0.0] * len(p_values)
    running = 0.0
    for rank, i in enumerate(order):
        running = max(running, min(1.0, (len(p_values) - rank) * p_values[i]))
        adjusted[i] = round(running, 15)
    return adjusted


def _trigamma_inverse(y: float) -> float:
    """x such that trigamma(x) = y, by Newton's method (Smyth's algorithm)."""
    if y > 1e7:
        return 1 / math.sqrt(y)
    if y < 1e-6:
        return 1 / y
    x = 0.5 + 1 / y
    for _ in range(50):
        tri = float(special.polygamma(1, x))
        step = tri * (1 - tri / y) / float(special.polygamma(2, x))
        x += step
        if -step / x < 1e-8:
            break
    return x
