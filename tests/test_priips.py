"""PRIIPs market risk measure (Delegated Regulation (EU) 2017/653, Annex II, Part 1)."""

import math

import numpy as np
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from asesor_core.portfolio.priips import (
    InsufficientReturnsError,
    cornish_fisher_var,
    log_returns,
    return_moments,
    var_equivalent_volatility,
)


def _symmetric(sigma: float, count: int = 60) -> np.ndarray:
    """Returns of +sigma and -sigma alternately: no skew, volatility sigma."""
    return np.array([sigma if i % 2 else -sigma for i in range(count)])


def test_log_returns_are_natural_logarithms_of_consecutive_prices() -> None:
    returns = log_returns(np.array([100.0, 110.0, 99.0]))

    assert returns == pytest.approx([math.log(1.1), math.log(0.9)])


@pytest.mark.parametrize("prices", [[100.0], [100.0, 0.0], [100.0, -5.0]])
def test_log_returns_need_positive_prices(prices: list[float]) -> None:
    with pytest.raises(InsufficientReturnsError):
        log_returns(np.array(prices))


def test_moments_divide_by_the_number_of_observations() -> None:
    sigma, skew, kurtosis = return_moments(_symmetric(0.04))

    assert sigma == pytest.approx(0.04)  # population, not sample (M0 - 1)
    assert skew == pytest.approx(0)
    assert kurtosis == pytest.approx(-2)  # two-point distribution: M4 / sigma^4 = 1


@pytest.mark.parametrize("returns", [[0.01], [0.02, 0.02, 0.02]])
def test_moments_need_dispersion(returns: list[float]) -> None:
    with pytest.raises(InsufficientReturnsError):
        return_moments(np.array(returns))


def test_var_follows_the_cornish_fisher_formula() -> None:
    returns = np.array([0.03, -0.05, 0.01, 0.02, -0.01, 0.04, -0.02, 0.0])
    sigma, skew, kurtosis = return_moments(returns)
    n = 36

    expected = (
        sigma
        * math.sqrt(n)
        * (-1.96 + 0.474 * skew / math.sqrt(n) - 0.0687 * kurtosis / n + 0.146 * skew**2 / n)
        - 0.5 * sigma**2 * n
    )
    assert cornish_fisher_var(returns, n) == pytest.approx(expected)


def test_var_needs_a_holding_period() -> None:
    with pytest.raises(ValueError, match="holding period"):
        cornish_fisher_var(_symmetric(0.04), 0)
    with pytest.raises(ValueError, match="holding period"):
        var_equivalent_volatility(_symmetric(0.04), 0, 12)


def test_normal_returns_give_the_annualised_volatility() -> None:
    # Without skew or excess kurtosis the VEV reduces to sigma * sqrt(periods per year), as
    # point 13 intends. Normal returns from a fixed seed come close.
    rng = np.random.default_rng(7)
    returns = rng.normal(0.005, 0.04, 200_000)
    sigma = float(np.std(returns))

    vev = var_equivalent_volatility(returns, 5, 12)

    assert vev == pytest.approx(sigma * math.sqrt(12), rel=0.01)


def test_fat_tails_and_negative_skew_raise_the_vev() -> None:
    # Same volatility, but losses are rarer and larger: the VaR is worse than for symmetric
    # returns, so the VEV is higher.
    symmetric = _symmetric(0.04, 100)
    crashes = np.array([0.01] * 94 + [-0.10] * 6)
    crashes = crashes - crashes.mean()
    crashes *= 0.04 / np.std(crashes)

    assert return_moments(crashes)[1] < 0
    assert var_equivalent_volatility(crashes, 1, 12) > var_equivalent_volatility(symmetric, 1, 12)


@settings(max_examples=60, deadline=None)
@given(
    sigma=st.floats(min_value=0.001, max_value=0.15),
    years=st.floats(min_value=1, max_value=10),
)
def test_vev_of_symmetric_returns_is_close_to_the_annualised_volatility(
    sigma: float, years: float
) -> None:
    vev = var_equivalent_volatility(_symmetric(sigma), years, 12)

    # The negative excess kurtosis of +/- sigma returns only nudges the VaR, and less so the
    # longer the holding period.
    assert vev > 0
    assert vev == pytest.approx(sigma * math.sqrt(12), rel=0.05)
