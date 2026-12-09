"""Moderated variances and Holm's correction."""

import math

import pytest
from scipy import special

from tracehound.regression.stats import _trigamma_inverse, holm, moderate, prior


def test_variances_that_agree_give_an_infinitely_strong_prior() -> None:
    # With 2 degrees of freedom the mean log sample variance sits log(e^gamma) below the log
    # of the true variance; the prior corrects for that (as limma's fitFDist does).
    d0, s0 = prior([1.0, 1.0, 1.0, 1.0], df=2)
    assert math.isinf(d0) and s0 == pytest.approx(math.exp(-float(special.digamma(1))))


def test_variances_that_disagree_give_a_finite_prior_between_them() -> None:
    d0, s0 = prior([0.01, 1.0, 100.0, 0.1, 10.0, 3.0], df=2)
    assert 0 < d0 < math.inf and 0.01 < s0 < 100.0


def test_too_few_positive_variances_give_no_prior() -> None:
    assert prior([0.0, 1.0, 2.0], df=2) == (0.0, 0.0)
    assert moderate(4.0, 2, 0.0, 0.0) == (4.0, 2.0)  # no prior: the check's own variance


def test_moderation_pulls_a_variance_toward_the_prior_and_adds_its_degrees_of_freedom() -> None:
    assert moderate(4.0, 2, 6.0, 1.0) == pytest.approx((1.75, 8.0))
    assert moderate(4.0, 2, math.inf, 1.0) == (1.0, math.inf)


def test_holm_adjusts_in_order_and_never_lowers_a_p_value() -> None:
    raw = [0.04, 0.001, 0.02, 0.5]
    adjusted = holm(raw)
    assert adjusted == pytest.approx([0.08, 0.004, 0.06, 0.5])
    assert all(a >= r for a, r in zip(adjusted, raw, strict=True)) and holm([]) == []


def test_trigamma_inverse_inverts_trigamma() -> None:
    for x in (0.3, 1.0, 5.0, 40.0):
        assert _trigamma_inverse(float(special.polygamma(1, x))) == pytest.approx(x, rel=1e-6)
