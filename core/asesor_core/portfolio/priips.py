"""PRIIPs market risk measure for Category 2 products (Delegated Regulation (EU) 2017/653).

Annex II, Part 1 sets how a product's market risk class (MRM, 1 to 7) is found from its
price history:

- Returns are natural logarithms of consecutive prices (point 11), over the past 5 years;
  with monthly prices, the 5 years are required (points 9 and 10).
- The 97.5 % VaR in return space comes from the Cornish-Fisher expansion over the number of
  trading periods in the recommended holding period, with the volatility, skew and excess
  kurtosis of the observed returns (point 12).
- The VaR is turned into a VaR-equivalent volatility (VEV) over the holding period in years
  (point 13, as replaced by Delegated Regulation (EU) 2021/2268).
- The class is the VEV band (point 2, as replaced by 2021/2268: a band includes its lower
  limit), one class higher when only monthly prices are available (point 15).

The bands, the extra class and the history needed are in `config/portfolio_v1.yaml`; the
formulas are the regulation's own and live here.
"""

import math

import numpy as np

# Point 12: Cornish-Fisher expansion of the 2.5 % quantile of the return distribution.
_Z = -1.96
_SKEW = 0.474
_KURTOSIS = -0.0687
_SKEW_SQUARED = 0.146
# Point 13: 3.842 = 1.96 ** 2 (rounded as in the regulation).
_VEV_CONSTANT = 3.842


class InsufficientReturnsError(ValueError):
    """Too few returns, or returns with no dispersion, to measure market risk."""


def log_returns(prices: np.ndarray) -> np.ndarray:
    """Natural logarithm of each price over the previous one (point 11)."""
    if len(prices) < 2 or np.any(prices <= 0):
        raise InsufficientReturnsError("log returns need at least two positive prices")
    return np.log(prices[1:] / prices[:-1])


def return_moments(returns: np.ndarray) -> tuple[float, float, float]:
    """Volatility, skew and excess kurtosis of the returns, per period (point 12).

    The moments are central and divided by the number of observations (M0), as the
    regulation defines them, not the sample estimators with M0 - 1.
    """
    if len(returns) < 2:
        raise InsufficientReturnsError("the moments need at least two returns")
    deviations = returns - returns.mean()
    m2 = float(np.mean(deviations**2))
    if m2 <= 0:
        raise InsufficientReturnsError("returns without dispersion have no VaR")
    sigma = math.sqrt(m2)
    skew = float(np.mean(deviations**3)) / sigma**3
    excess_kurtosis = float(np.mean(deviations**4)) / sigma**4 - 3
    return sigma, skew, excess_kurtosis


def cornish_fisher_var(returns: np.ndarray, periods: float) -> float:
    """VaR in return space over `periods` trading periods (point 12).

    `periods` is the number of observation periods in the recommended holding period, e.g.
    12 per year for monthly returns.
    """
    if periods <= 0:
        raise ValueError("the holding period must have at least part of one period")
    sigma, skew, kurtosis = return_moments(returns)
    root = math.sqrt(periods)
    expansion = (
        _Z
        + _SKEW * skew / root
        + _KURTOSIS * kurtosis / periods
        + _SKEW_SQUARED * skew**2 / periods
    )
    return sigma * root * expansion - 0.5 * sigma**2 * periods


def var_equivalent_volatility(
    returns: np.ndarray, holding_years: float, periods_per_year: int
) -> float:
    """VaR-equivalent volatility (VEV) as a fraction (0.15 = 15 %), per point 13."""
    if holding_years <= 0:
        raise ValueError("the recommended holding period must be positive")
    var = cornish_fisher_var(returns, holding_years * periods_per_year)
    return (math.sqrt(_VEV_CONSTANT - 2 * var) + _Z) / math.sqrt(holding_years)
