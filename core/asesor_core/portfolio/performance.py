"""Performance and risk statistics from monthly price histories.

For each fund (against its benchmark) and for the portfolio (against its composite
benchmark):

- **Returns** year to date and over 1, 3, 5 and 10 years, cumulative and, from one year,
  annualised; and the return of each full calendar year.
- **Risk** over 1, 3 and 5 years: annualised volatility, maximum drawdown and Sharpe ratio;
  against the benchmark, Jensen's alpha, beta, tracking error and information ratio.

And between the funds of a portfolio, the **correlation** of their monthly returns (the main
measure of diversification) and the **diversification ratio**.

Conventions, as in most fund factsheets:

- Statistics are floats, not `Decimal`: they come from simulated histories and are never
  amounts of money. Returns, volatility, alpha, tracking error and drawdowns are fractions
  (0.05 is 5 %); the presentation turns them into percentages.
- Monthly returns are simple returns. Standard deviations are sample ones (n - 1) and are
  annualised with the square root of 12; mean monthly figures are annualised by 12.
- Excess returns are over the risk-free rate (the cash rate history). Alpha and beta come
  from the regression of the fund's excess returns on its benchmark's; the information
  ratio is the annualised mean active return over the tracking error.
- A window the history does not cover gives `None` ("N/D" when shown), never a number.
"""

import math
from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from enum import StrEnum
from itertools import combinations
from typing import TYPE_CHECKING

import numpy as np
from pydantic import BaseModel, ConfigDict

from asesor_core.portfolio.history import (
    PriceHistory,
    composite_benchmark_history,
    portfolio_history,
)

if TYPE_CHECKING:
    from asesor_core.portfolio.data import FundHistoryProvider

MONTHS_PER_YEAR = 12
RISK_MONTHS = (12, 36, 60)
ZERO = 1e-12  # a standard deviation below this is treated as zero


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Period(StrEnum):
    YTD = "ytd"
    Y1 = "1y"
    Y3 = "3y"
    Y5 = "5y"
    Y10 = "10y"


_PERIOD_MONTHS = {Period.Y1: 12, Period.Y3: 36, Period.Y5: 60, Period.Y10: 120}


def period_months(period: Period, end: date) -> int:
    """Months in `period` up to the month end `end` (year to date: since 31 December)."""
    return end.month if period is Period.YTD else _PERIOD_MONTHS[period]


class PeriodReturn(_Frozen):
    period: Period
    months: int
    cumulative: float | None
    annualised: float | None  # periods of one year or more, year to date excluded


def period_return(history: PriceHistory, period: Period) -> PeriodReturn:
    months = period_months(period, history.end)
    if len(history.values) - 1 < months:
        return PeriodReturn(period=period, months=months, cumulative=None, annualised=None)
    cumulative = history.values[-1] / history.values[-1 - months] - 1
    annualised = (
        (1 + cumulative) ** (MONTHS_PER_YEAR / months) - 1
        if period is not Period.YTD and months >= MONTHS_PER_YEAR
        else None
    )
    return PeriodReturn(period=period, months=months, cumulative=cumulative, annualised=annualised)


def calendar_year_returns(history: PriceHistory) -> dict[int, float]:
    """Return of every calendar year the history covers in full, oldest first."""
    by_date = dict(zip(history.dates, history.values, strict=True))
    returns: dict[int, float] = {}
    for year in range(history.start.year + 1, history.end.year + 1):
        first, last = by_date.get(date(year - 1, 12, 31)), by_date.get(date(year, 12, 31))
        if first is not None and last is not None:
            returns[year] = last / first - 1
    return returns


def monthly_returns(
    history: PriceHistory, months: int, end: date | None = None
) -> np.ndarray | None:
    """The last `months` monthly returns up to `end` (default: the history's end), or `None`
    if the history does not cover them."""
    end = end or history.end
    try:
        last = history.dates.index(end)
    except ValueError:
        return None
    if months < 2 or last < months:
        return None
    values = np.array(history.values[last - months : last + 1])
    return values[1:] / values[:-1] - 1


def _std(returns: np.ndarray) -> float:
    return float(np.std(returns, ddof=1))


def volatility(history: PriceHistory, months: int) -> float | None:
    """Annualised volatility of the last `months` monthly returns."""
    returns = monthly_returns(history, months)
    return None if returns is None else _std(returns) * math.sqrt(MONTHS_PER_YEAR)


def max_drawdown(history: PriceHistory, months: int) -> float | None:
    """Largest fall from a previous high within the last `months` months (zero or negative)."""
    if len(history.values) - 1 < months:
        return None
    values = np.array(history.values[-1 - months :])
    return float(np.min(values / np.maximum.accumulate(values) - 1))


class RiskStats(_Frozen):
    months: int
    volatility: float | None
    max_drawdown: float | None
    sharpe: float | None
    alpha: float | None
    beta: float | None
    tracking_error: float | None
    information_ratio: float | None


def risk_stats(
    history: PriceHistory,
    months: int,
    risk_free: PriceHistory,
    benchmark: PriceHistory | None = None,
) -> RiskStats:
    """Risk of `history` over its last `months` months; against `benchmark` if given."""
    stats: dict[str, float | None] = dict.fromkeys(
        (
            "volatility",
            "max_drawdown",
            "sharpe",
            "alpha",
            "beta",
            "tracking_error",
            "information_ratio",
        )
    )
    returns = monthly_returns(history, months)
    cash = monthly_returns(risk_free, months, history.end)
    if returns is None:
        return RiskStats(months=months, **stats)
    stats["volatility"] = _std(returns) * math.sqrt(MONTHS_PER_YEAR)
    stats["max_drawdown"] = max_drawdown(history, months)
    if cash is not None:
        excess = returns - cash
        if _std(excess) > ZERO:
            stats["sharpe"] = (
                float(np.mean(excess))
                * MONTHS_PER_YEAR
                / (_std(excess) * math.sqrt(MONTHS_PER_YEAR))
            )
    bench = None if benchmark is None else monthly_returns(benchmark, months, history.end)
    if bench is not None:
        active = returns - bench
        tracking_error = _std(active) * math.sqrt(MONTHS_PER_YEAR)
        stats["tracking_error"] = tracking_error
        if tracking_error > ZERO:
            stats["information_ratio"] = float(np.mean(active)) * MONTHS_PER_YEAR / tracking_error
        if cash is not None and _std(bench - cash) > ZERO:
            fund_excess, bench_excess = returns - cash, bench - cash
            beta = float(np.cov(fund_excess, bench_excess, ddof=1)[0, 1]) / float(
                np.var(bench_excess, ddof=1)
            )
            alpha = float(np.mean(fund_excess)) - beta * float(np.mean(bench_excess))
            stats["beta"], stats["alpha"] = beta, alpha * MONTHS_PER_YEAR
    return RiskStats(months=months, **stats)


class SeriesPerformance(_Frozen):
    """Returns and risk of one history: a fund, an index, the portfolio or its benchmark."""

    name: str
    start: date
    end: date
    returns: tuple[PeriodReturn, ...]
    calendar_years: dict[int, float]
    risk: dict[int, RiskStats]  # by window in months: 12, 36 and 60

    def period(self, period: Period) -> PeriodReturn:
        return next(item for item in self.returns if item.period is period)


def series_performance(
    history: PriceHistory,
    risk_free: PriceHistory,
    benchmark: PriceHistory | None = None,
    risk_months: tuple[int, ...] = RISK_MONTHS,
) -> SeriesPerformance:
    return SeriesPerformance(
        name=history.name,
        start=history.start,
        end=history.end,
        returns=tuple(period_return(history, period) for period in Period),
        calendar_years=calendar_year_returns(history),
        risk={months: risk_stats(history, months, risk_free, benchmark) for months in risk_months},
    )


# --- Diversification ------------------------------------------------------------------------


class CorrelationMatrix(_Frozen):
    """Correlation of the funds' monthly returns over the same `months` months."""

    isins: tuple[str, ...]
    months: int
    end: date
    values: tuple[tuple[float | None, ...], ...]

    def get(self, isin_a: str, isin_b: str) -> float | None:
        return self.values[self.isins.index(isin_a)][self.isins.index(isin_b)]

    def pairs(self) -> tuple[tuple[str, str, float | None], ...]:
        """Every pair of funds once, the most correlated first (pairs without data last)."""
        pairs = [(a, b, self.get(a, b)) for a, b in combinations(self.isins, 2)]
        return tuple(
            sorted(pairs, key=lambda pair: -math.inf if pair[2] is None else pair[2], reverse=True)
        )


def _correlation(a: np.ndarray | None, b: np.ndarray | None) -> float | None:
    if a is None or b is None or _std(a) <= ZERO or _std(b) <= ZERO:
        return None
    return max(-1.0, min(1.0, float(np.corrcoef(a, b)[0, 1])))


def correlation_matrix(histories: Mapping[str, PriceHistory], months: int) -> CorrelationMatrix:
    """Correlations over the last `months` months the histories share (`None` without data)."""
    end = min(history.end for history in histories.values())
    returns = {isin: monthly_returns(history, months, end) for isin, history in histories.items()}
    isins = tuple(histories)
    # Each pair is computed once, so the matrix is exactly symmetric.
    values: dict[tuple[str, str], float | None] = {}
    for i, a in enumerate(isins):
        for b in isins[i:]:
            values[a, b] = values[b, a] = _correlation(returns[a], returns[b])
    return CorrelationMatrix(
        isins=isins,
        months=months,
        end=end,
        values=tuple(tuple(values[a, b] for b in isins) for a in isins),
    )


class Diversification(_Frozen):
    """How much the funds offset each other, over the portfolio's last `months` months.

    `weighted_volatility` is the weighted average of the funds' annualised volatilities: the
    portfolio's volatility if every fund moved exactly with the others. `portfolio_volatility`
    is the real one, lower when they do not.
    """

    months: int
    weighted_volatility: float
    portfolio_volatility: float

    @property
    def ratio(self) -> float:
        """Diversification ratio: 1 if the funds move together, higher the more they offset
        each other."""
        return self.weighted_volatility / self.portfolio_volatility

    @property
    def risk_reduction(self) -> float:
        """Share of the weighted average volatility that diversification removes (1 - 1/ratio)."""
        return 1 - self.portfolio_volatility / self.weighted_volatility


def diversification(
    weights: Mapping[str, Decimal],
    histories: Mapping[str, PriceHistory],
    portfolio: PriceHistory,
    months: int,
) -> Diversification | None:
    """Both volatilities over the portfolio's last `months` months (`None` without the
    history of every fund, or if the portfolio does not move at all)."""
    portfolio_returns = monthly_returns(portfolio, months)
    if portfolio_returns is None or _std(portfolio_returns) <= ZERO:
        return None
    total = float(sum(weights.values(), Decimal(0)))
    average = 0.0
    for isin, weight in weights.items():
        returns = monthly_returns(histories[isin], months, portfolio.end)
        if returns is None:
            return None
        average += float(weight) / total * _std(returns)
    annual = math.sqrt(MONTHS_PER_YEAR)
    return Diversification(
        months=months,
        weighted_volatility=average * annual,
        portfolio_volatility=_std(portfolio_returns) * annual,
    )


# --- The whole analysis ---------------------------------------------------------------------


class PerformanceAnalysis(_Frozen):
    default_months: int
    funds: dict[str, SeriesPerformance]  # each fund against its benchmark
    benchmarks: dict[str, SeriesPerformance]  # each fund's benchmark, by name
    portfolio: SeriesPerformance  # against the composite benchmark
    composite_benchmark: SeriesPerformance
    portfolio_history: PriceHistory
    benchmark_history: PriceHistory
    correlations: CorrelationMatrix
    diversification: Diversification | None


def analyse_performance(
    weights: Mapping[str, Decimal], provider: "FundHistoryProvider", default_months: int
) -> PerformanceAnalysis:
    """Returns, risk and diversification of a portfolio with its current weights."""
    risk_free = provider.get_risk_free_history()
    navs = {isin: provider.get_nav_history(isin) for isin in weights}
    benchmark_names = {isin: provider.get_fund(isin).benchmark for isin in weights}
    indices = {name: provider.get_benchmark_history(name) for name in benchmark_names.values()}
    portfolio = portfolio_history(weights, provider)
    composite = composite_benchmark_history(weights, provider)
    risk_months = tuple(sorted({*RISK_MONTHS, default_months}))
    return PerformanceAnalysis(
        default_months=default_months,
        funds={
            isin: series_performance(nav, risk_free, indices[benchmark_names[isin]], risk_months)
            for isin, nav in navs.items()
        },
        benchmarks={
            name: series_performance(index, risk_free, None, risk_months)
            for name, index in indices.items()
        },
        portfolio=series_performance(portfolio, risk_free, composite, risk_months),
        composite_benchmark=series_performance(composite, risk_free, None, risk_months),
        portfolio_history=portfolio,
        benchmark_history=composite,
        correlations=correlation_matrix(navs, default_months),
        diversification=diversification(weights, navs, portfolio, default_months),
    )
