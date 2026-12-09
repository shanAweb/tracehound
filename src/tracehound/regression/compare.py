"""Compare a candidate run with baseline runs: one check per service and signal.

For each check, the baseline runs give a mean and a spread. The candidate fails the check when
it is worse than the baseline by more than chance (a moderated t-test, Holm-corrected over all
checks, see ``guard.stats``) **and** by more than a minimum change (``MIN_CHANGE``): a real but
tiny difference is not a regression. Latency, self time and throughput are compared as ratios
(on a log scale), error rate and utilization as differences.
"""

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass

import numpy as np
from scipy import stats

from tracehound import _format as fmt
from tracehound.detect.signals import BAD_DIRECTION, SELF_TIME, Direction
from tracehound.regression.stats import holm, moderate, prior
from tracehound.regression.summary import SIGNALS, RunSummary

# signal -> (kind, smallest change worth failing a build for): relative or absolute.
MIN_CHANGE: dict[str, tuple[str, float]] = {
    fmt.LATENCY_P50: ("relative", 0.05),
    fmt.LATENCY_P95: ("relative", 0.05),
    fmt.LATENCY_P99: ("relative", 0.05),
    SELF_TIME: ("relative", 0.05),
    fmt.THROUGHPUT: ("relative", 0.20),
    fmt.ERROR_RATE: ("absolute", 0.01),
    fmt.UTILIZATION: ("absolute", 0.05),
}


@dataclass(frozen=True)
class Check:
    """One signal of one service: the baseline runs' values, the candidate's, and the verdict.

    Attributes
    ----------
    service, signal : str
        What was compared, e.g. ``"cart"`` and ``"latency_p50_ms"``.
    direction : {"up", "down"}
        Which way is worse (``"down"`` for throughput).
    baseline : tuple of float
        The value in each baseline run.
    candidate : float
        The candidate's value.
    change : float
        How much worse, relative (``0.3`` = 30%) or absolute (``0.01`` = one percentage
        point) as ``MIN_CHANGE`` says for the signal. Negative is better.
    t, df : float
        The moderated t statistic and its degrees of freedom.
    p, p_holm : float
        The one-sided p-value, and the same corrected for the number of checks (Holm).
    material : bool
        The change is at least the minimum change.
    regressed : bool
        ``material`` and ``p_holm <= alpha``.
    """

    service: str
    signal: str
    direction: Direction
    baseline: tuple[float, ...]
    candidate: float
    change: float
    t: float
    df: float
    p: float
    p_holm: float
    material: bool
    regressed: bool


def compare(
    candidate: RunSummary, baseline: Sequence[RunSummary], alpha: float = 0.05
) -> tuple[Check, ...]:
    """Every check present in the candidate and in all baseline runs, sorted by service and
    signal. Needs at least 2 baseline runs (Guard asks for 3)."""
    if len(baseline) < 2:
        raise ValueError("need at least 2 baseline runs to measure their spread")
    keys = sorted(
        key
        for key in candidate.values
        if key[1] in SIGNALS and all(key in run.values for run in baseline)
    )
    k, df = len(baseline), len(baseline) - 1
    scaled = {key: _scaled(key[1], [run.values[key] for run in baseline], candidate.values[key])
              for key in keys}  # fmt: skip
    by_signal: dict[str, list[float]] = defaultdict(list)
    for (_, signal), (values, _) in scaled.items():
        by_signal[signal].append(float(np.var(values, ddof=1)))
    priors = {signal: prior(variances, df) for signal, variances in by_signal.items()}
    rows = []
    for key in keys:
        service, signal = key
        values, value = scaled[key]
        sign = 1.0 if BAD_DIRECTION[signal] == "up" else -1.0
        variance, dof = moderate(float(np.var(values, ddof=1)), df, *priors[signal])
        worse = sign * (value - float(np.mean(values)))
        if variance > 0:
            t = worse / math.sqrt(variance * (1 + 1 / k))
            p = float(stats.norm.sf(t) if math.isinf(dof) else stats.t.sf(t, dof))
        else:
            t, p = (math.inf, 0.0) if worse > 0 else (0.0, 1.0)
        rows.append((key, t, dof, p))
    adjusted = holm([p for _, _, _, p in rows])
    checks = []
    for (key, t, dof, p), p_holm in zip(rows, adjusted, strict=True):
        service, signal = key
        before = tuple(run.values[key] for run in baseline)
        change = _change(signal, float(np.mean(before)), candidate.values[key])
        material = change >= MIN_CHANGE[signal][1]
        checks.append(Check(service, signal, BAD_DIRECTION[signal], before,
                            candidate.values[key], change, t, dof, p, p_holm, material,
                            material and p_holm <= alpha))  # fmt: skip
    return tuple(checks)


def _scaled(signal: str, before: list[float], after: float) -> tuple[list[float], float]:
    """Values on the scale the test uses: logs for ratio signals when all are positive."""
    if MIN_CHANGE[signal][0] == "relative" and min(before) > 0 and after > 0:
        return [math.log(v) for v in before], math.log(after)
    return before, after


def _change(signal: str, mean: float, value: float) -> float:
    """How much worse ``value`` is than ``mean``: relative or absolute; negative is better."""
    kind, _ = MIN_CHANGE[signal]
    worse = value - mean if BAD_DIRECTION[signal] == "up" else mean - value
    if kind == "absolute":
        return worse
    return worse / abs(mean) if mean else (math.inf if worse > 0 else 0.0)
