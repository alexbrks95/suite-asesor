"""Tests for returns, risk, correlation and diversification (`portfolio/performance.py`)."""

import math
from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from asesor_core.common.clients import load_clients
from asesor_core.portfolio.data import LocalFundDataProvider
from asesor_core.portfolio.history import (
    PriceHistory,
    month_end,
    next_month_end,
    rebalanced_history,
)
from asesor_core.portfolio.metrics import portfolio_weights, repeated_holdings
from asesor_core.portfolio.performance import (
    CorrelationMatrix,
    Period,
    analyse_performance,
    calendar_year_returns,
    correlation_matrix,
    diversification,
    max_drawdown,
    monthly_returns,
    period_months,
    period_return,
    risk_stats,
    volatility,
)

PROVIDER = LocalFundDataProvider()
CLIENTS = load_clients()
START = month_end(2024, 12)


def history(returns: list[float], name: str = "fund", start: date = START) -> PriceHistory:
    """A base-100 history with the given monthly returns."""
    dates, values = [start], [100.0]
    for value in returns:
        dates.append(next_month_end(dates[-1]))
        values.append(values[-1] * (1 + value))
    return PriceHistory(name=name, dates=tuple(dates), values=tuple(values))


def cash(months: int, monthly: float = 0.0) -> PriceHistory:
    return history([monthly] * months, "cash")


# --- Returns --------------------------------------------------------------------------------


def test_period_months() -> None:
    assert period_months(Period.YTD, month_end(2026, 11)) == 11
    assert period_months(Period.YTD, month_end(2026, 12)) == 12
    assert [period_months(p, month_end(2026, 11)) for p in list(Period)[1:]] == [12, 36, 60, 120]


def test_returns_by_hand() -> None:
    # +10%, -10%, +10%: 100 -> 110 -> 99 -> 108.9, ending at 31 March 2025.
    h = history([0.10, -0.10, 0.10])

    ytd = period_return(h, Period.YTD)
    assert (ytd.months, ytd.annualised) == (3, None)
    assert ytd.cumulative == pytest.approx(0.089)
    one_year = period_return(h, Period.Y1)
    assert (one_year.cumulative, one_year.annualised) == (None, None)


def test_annualised_return() -> None:
    # 24 months that compound to +21%: 10% a year.
    h = history([1.21 ** (1 / 24) - 1] * 24)

    two_years_back = period_return(h, Period.Y1)
    assert two_years_back.cumulative == pytest.approx(0.10)
    assert two_years_back.annualised == pytest.approx(0.10)
    assert period_return(h, Period.Y3).cumulative is None


def test_calendar_years_only_full_ones() -> None:
    # From 31 December 2024: 2025 is full, 2026 is not.
    h = history([0.01] * 12 + [-0.02] * 3)

    years = calendar_year_returns(h)
    assert list(years) == [2025]
    assert years[2025] == pytest.approx(1.01**12 - 1)


def test_volatility_and_drawdown_by_hand() -> None:
    h = history([0.10, -0.10, 0.10])

    # Sample variance of (0.1, -0.1, 0.1) is 0.04 / 3; x 12 = 0.16.
    assert volatility(h, 3) == pytest.approx(0.4)
    assert max_drawdown(h, 3) == pytest.approx(99 / 110 - 1)
    assert volatility(h, 4) is None and max_drawdown(h, 4) is None


def test_sharpe_ratio_by_hand() -> None:
    h = history([0.10, -0.10, 0.10])

    stats = risk_stats(h, 3, cash(3))
    # Mean excess 0.1 / 3 a month = 0.4 a year, over a volatility of 0.4.
    assert stats.sharpe == pytest.approx(1.0)
    assert stats.alpha is None and stats.beta is None and stats.tracking_error is None


def test_beta_alpha_and_tracking_error_by_hand() -> None:
    bench = [0.01, -0.02, 0.03, 0.00, 0.02, -0.01]
    benchmark = history(bench, "index")

    doubled = risk_stats(history([2 * b for b in bench]), 6, cash(6), benchmark)
    assert doubled.beta == pytest.approx(2.0)
    assert doubled.alpha == pytest.approx(0.0, abs=1e-12)

    ahead = risk_stats(history([b + 0.001 for b in bench]), 6, cash(6), benchmark)
    assert ahead.beta == pytest.approx(1.0)
    assert ahead.alpha == pytest.approx(0.012)  # 0.1% a month, x 12
    assert ahead.tracking_error == pytest.approx(0.0, abs=1e-12)
    assert ahead.information_ratio is None  # no tracking error to divide by

    noisy = [b + n for b, n in zip(bench, [0.002, -0.001, 0.0, 0.003, -0.002, 0.001], strict=True)]
    stats = risk_stats(history(noisy), 6, cash(6), benchmark)
    active = [n - b for n, b in zip(noisy, bench, strict=True)]
    mean = sum(active) / 6
    te = math.sqrt(sum((a - mean) ** 2 for a in active) / 5 * 12)
    assert stats.tracking_error == pytest.approx(te)
    assert stats.information_ratio == pytest.approx(mean * 12 / te)


def test_alpha_is_over_the_risk_free_rate() -> None:
    # A fund that earns the cash rate exactly has beta 0 and alpha 0 to any benchmark.
    benchmark = history([0.01, -0.02, 0.03, 0.00], "index")
    stats = risk_stats(history([0.002] * 4), 4, cash(4, 0.002), benchmark)

    assert stats.beta == pytest.approx(0.0, abs=1e-12)
    assert stats.alpha == pytest.approx(0.0, abs=1e-12)


def test_monthly_returns_need_the_end_date() -> None:
    h = history([0.01, 0.02, 0.03])

    # Up to February: the returns of January and February.
    assert monthly_returns(h, 2, month_end(2025, 2)) == pytest.approx([0.01, 0.02])
    assert monthly_returns(h, 1) is None  # one return has no standard deviation
    assert monthly_returns(h, 2, month_end(2030, 1)) is None


def test_a_short_benchmark_gives_no_relative_figures() -> None:
    benchmark = history([0.01, 0.02], "index", start=month_end(2025, 1))
    stats = risk_stats(history([0.01, -0.01, 0.02]), 3, cash(3), benchmark)

    assert stats.volatility is not None
    assert stats.beta is None and stats.tracking_error is None


# --- Correlation and diversification --------------------------------------------------------


def test_correlation_by_hand() -> None:
    a = history([0.01, 0.02, 0.03, -0.01], "A")
    b = history([0.02, 0.04, 0.06, -0.02], "B")
    c = history([-0.01, -0.02, -0.03, 0.01], "C")
    flat = history([0.0] * 4, "D")

    matrix = correlation_matrix({"A": a, "B": b, "C": c, "D": flat}, 4)

    assert matrix.get("A", "B") == pytest.approx(1.0)
    assert matrix.get("A", "C") == pytest.approx(-1.0)
    assert matrix.get("A", "D") is None  # a series that does not move has no correlation
    assert matrix.get("A", "A") == pytest.approx(1.0)
    # Most correlated first, pairs without a figure last.
    pairs = matrix.pairs()
    assert pairs[0][:2] == ("A", "B")
    assert {pair[:2] for pair in pairs[-3:]} == {("A", "D"), ("B", "D"), ("C", "D")}
    assert all(pair[2] is None for pair in pairs[-3:])


def test_correlation_needs_the_window() -> None:
    a = history([0.01, 0.02, 0.03], "A")
    matrix = correlation_matrix({"A": a, "B": history([0.02, 0.01, 0.0], "B")}, 12)

    assert matrix.get("A", "B") is None and matrix.get("A", "A") is None


def test_diversification_ratio_by_hand() -> None:
    # Two uncorrelated series with the same volatility, 50/50: the ratio is the square root of 2.
    a = history([0.1, -0.1, 0.1, -0.1], "A")
    b = history([0.1, 0.1, -0.1, -0.1], "B")
    weights = {"A": Decimal(50), "B": Decimal(50)}
    portfolio = rebalanced_history("portfolio", weights, {"A": a, "B": b})

    result = diversification(weights, {"A": a, "B": b}, portfolio, 4)
    assert result is not None
    assert result.ratio == pytest.approx(math.sqrt(2))
    assert result.weighted_volatility == pytest.approx(result.portfolio_volatility * math.sqrt(2))
    # 1 - 1/sqrt(2): diversification removes about 29 % of the risk.
    assert result.risk_reduction == pytest.approx(1 - 1 / math.sqrt(2))
    assert result.months == 4


def test_a_fund_shorter_than_the_window_gives_no_diversification_ratio() -> None:
    a = history([0.1, -0.1, 0.1, -0.1], "A")
    b = history([0.1, -0.1], "B", start=month_end(2025, 2))
    weights = {"A": Decimal(50), "B": Decimal(50)}
    portfolio = history([0.1, -0.05, 0.02, 0.01], "portfolio")

    assert diversification(weights, {"A": a, "B": b}, portfolio, 4) is None


def test_a_perfect_hedge_has_no_diversification_ratio() -> None:
    a = history([0.1, -0.1, 0.1], "A")
    b = history([-0.1, 0.1, -0.1], "B")
    weights = {"A": Decimal(50), "B": Decimal(50)}
    portfolio = rebalanced_history("portfolio", weights, {"A": a, "B": b})

    assert diversification(weights, {"A": a, "B": b}, portfolio, 3) is None


# --- Properties -----------------------------------------------------------------------------

monthly = st.floats(min_value=-0.2, max_value=0.2, allow_nan=False)
series = st.lists(monthly, min_size=12, max_size=36).filter(
    lambda values: max(values) - min(values) > 1e-3
)


@given(series)
@settings(max_examples=50, deadline=None)
def test_a_fund_against_itself(returns: list[float]) -> None:
    h = history(returns)
    stats = risk_stats(h, len(returns), cash(len(returns), 0.001), h)

    assert stats.beta == pytest.approx(1.0)
    assert stats.alpha == pytest.approx(0.0, abs=1e-9)
    assert stats.tracking_error == 0
    assert stats.information_ratio is None


@given(st.lists(series, min_size=2, max_size=4))
@settings(max_examples=50, deadline=None)
def test_correlations_are_bounded_and_symmetric(returns: list[list[float]]) -> None:
    months = min(len(r) for r in returns)
    histories = {f"F{i}": history(r[:months], f"F{i}") for i, r in enumerate(returns)}

    matrix = correlation_matrix(histories, months)
    for a in matrix.isins:
        for b in matrix.isins:
            value = matrix.get(a, b)
            assert value == matrix.get(b, a)
            assert value is None or -1 <= value <= 1


@given(st.lists(series, min_size=2, max_size=4), st.data())
@settings(max_examples=50, deadline=None)
def test_portfolio_volatility_is_at_most_the_weighted_average(
    returns: list[list[float]], data: st.DataObject
) -> None:
    months = min(len(r) for r in returns)
    histories = {f"F{i}": history(r[:months], f"F{i}") for i, r in enumerate(returns)}
    weights = {
        isin: Decimal(data.draw(st.integers(min_value=1, max_value=100))) for isin in histories
    }
    portfolio = rebalanced_history("portfolio", weights, histories)

    result = diversification(weights, histories, portfolio, months)
    assert result is None or result.ratio >= 1 - 1e-9
    assert result is None or 0 - 1e-9 <= result.risk_reduction < 1


# --- The demo data --------------------------------------------------------------------------


def test_case_2_performance() -> None:
    # Case 2: two MSCI World funds, an emerging markets fund and an active bond fund.
    portfolio = CLIENTS[1].portfolio
    assert portfolio is not None
    weights = portfolio_weights(portfolio, PROVIDER)
    perf = analyse_performance(weights, PROVIDER, 36)

    assert set(perf.funds) == set(weights)
    assert set(perf.benchmarks) == {
        "MSCI World",
        "MSCI Emerging Markets",
        "Bloomberg Euro Aggregate",
    }
    assert set(perf.portfolio.risk) == {12, 36, 60}
    world, etf = perf.funds["AAFND0000043"], perf.funds["AAFND0000068"]
    # Index funds: beta about 1 and a tracking error of a few basis points against the index.
    for fund in (world, etf):
        stats = fund.risk[36]
        assert stats.beta == pytest.approx(1.0, abs=0.01)
        assert stats.tracking_error is not None and stats.tracking_error < 0.002
        assert stats.alpha is not None and stats.alpha < 0  # their charges
    assert perf.correlations.get("AAFND0000043", "AAFND0000068") == pytest.approx(1.0, abs=0.001)
    assert perf.diversification is not None and 1 <= perf.diversification.ratio < 1.2
    assert perf.diversification.portfolio_volatility == pytest.approx(
        perf.portfolio.risk[36].volatility
    )
    # The portfolio follows its composite benchmark closely: mostly index funds.
    stats = perf.portfolio.risk[36]
    assert stats.beta == pytest.approx(1.0, abs=0.02)
    assert perf.portfolio.period(Period.Y10).annualised is not None


def test_every_figure_of_a_young_fund_is_missing_before_its_launch() -> None:
    perf = analyse_performance({"AAFND0000100": Decimal(100)}, PROVIDER, 36)
    fund = perf.funds["AAFND0000100"]

    assert fund.start == month_end(2022, 1)
    assert fund.period(Period.Y3).cumulative is not None
    assert fund.period(Period.Y5).cumulative is None
    assert fund.period(Period.Y10).annualised is None
    assert fund.risk[60].volatility is None and fund.risk[36].volatility is not None
    assert 2022 not in fund.calendar_years and 2023 in fund.calendar_years


def test_correlation_matrix_type() -> None:
    perf = analyse_performance({"AAFND0000043": Decimal(100)}, PROVIDER, 36)
    assert isinstance(perf.correlations, CorrelationMatrix)
    assert perf.correlations.pairs() == ()


# --- Repeated holdings ----------------------------------------------------------------------


def test_repeated_holdings_add_up_across_funds() -> None:
    portfolio = CLIENTS[2].portfolio  # technology fund and S&P 500 fund
    assert portfolio is not None
    weights = portfolio_weights(portfolio, PROVIDER)
    holdings = repeated_holdings(weights, PROVIDER)

    tech, sp500 = PROVIDER.get_fund("AAFND0000126"), PROVIDER.get_fund("AAFND0000076")
    nvidia = holdings[0]
    assert nvidia.name == "NVIDIA" and nvidia.isins == ("AAFND0000126", "AAFND0000076")
    by_name = {
        fund.isin: {h.name: h.weight_pct for h in fund.top_holdings} for fund in (tech, sp500)
    }
    expected = sum(
        (weights[isin] * by_name[isin]["NVIDIA"] / 100 for isin in nvidia.isins), Decimal(0)
    )
    assert nvidia.portfolio_pct == expected
    assert [h.portfolio_pct for h in holdings] == sorted(
        (h.portfolio_pct for h in holdings), reverse=True
    )
    assert all(len(h.isins) >= 2 for h in holdings)


def test_one_fund_repeats_nothing() -> None:
    assert repeated_holdings({"AAFND0000043": Decimal(100)}, PROVIDER) == ()
