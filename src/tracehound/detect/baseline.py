"""A signal's normal level and noise, estimated from its baseline window, and scores against it."""

from typing import NamedTuple

import numpy as np
import numpy.typing as npt
from scipy.special import ndtri

MAD_TO_SIGMA = 1.4826  # MAD x 1.4826 estimates the standard deviation of normal data
RELATIVE_SCALE_FLOOR = 0.01  # noise is never taken as below 1% of the level
ABSOLUTE_SCALE_FLOOR = 1e-9  # ... nor as zero, which would make every change infinite


class Baseline(NamedTuple):
    """Normal ``level`` and noise ``scale`` of a signal, from ``n`` baseline points."""

    level: float
    scale: float
    n: int


def estimate(values: npt.NDArray[np.float64]) -> Baseline:
    """Robust level and scale: median and MAD, so outliers in the baseline do not matter.

    When over half the points share one value, MAD is 0. This is typical of error rates, which
    are mostly exactly 0. Then the mean and standard deviation are used: for rare counts the
    median (0) sits below the true mean and would make pure noise look like a rise.

    >>> estimate(np.array([10.0, 11.0, 9.0, 10.0, 50.0]))
    Baseline(level=10.0, scale=1.4826, n=5)
    """
    median = float(np.median(values))
    scale = MAD_TO_SIGMA * float(np.median(np.abs(values - median)))
    level = median
    if scale == 0:
        level, scale = float(np.mean(values)), float(np.std(values))
    floor = max(RELATIVE_SCALE_FLOOR * abs(level), ABSOLUTE_SCALE_FLOOR)
    return Baseline(level, max(scale, floor), len(values))


def normal_scores(
    values: npt.NDArray[np.float64], reference: npt.NDArray[np.float64]
) -> npt.NDArray[np.float64]:
    """Where each value falls within ``reference``, as a standard normal score.

    A value's mid-rank among the ``n`` reference values gives a probability ``p`` strictly
    between 0 and 1, and the score is the normal quantile of ``p``. When the values come from
    the same distribution as the reference, the scores are standard normal *whatever the shape
    of that distribution*: skewed, heavy-tailed or bimodal. A value above every reference value
    scores ``ndtri(1 - 0.5 / (n + 1))``, about 2.9 for ``n = 300``.

    >>> normal_scores(np.array([1.0, 2.5, 9.0]), np.array([3.0, 1.0, 2.0])).round(2)
    array([-0.67,  0.32,  1.15])
    """
    ordered = np.sort(reference)
    below = np.searchsorted(ordered, values, side="left")
    at_or_below = np.searchsorted(ordered, values, side="right")
    p = (below + 0.5 * (at_or_below - below) + 0.5) / (len(ordered) + 1)
    return np.asarray(ndtri(p), dtype=np.float64)
