"""Tests for monthly price histories, the synthetic demo data and portfolio histories."""

import math
from datetime import date
from decimal import Decimal
from pathlib import Path

import numpy as np
import pytest
from hypothesis import given
from hypothesis import strategies as st
from pydantic import ValidationError

from asesor_core.portfolio.data import (
    BENCHMARK_HISTORY_PATH,
    FUNDS_PATH,
    NAV_HISTORY_PATH,
    RISK_FREE,
    Fund,
    FundHistoryProvider,
    FundsError,
    LocalFundDataProvider,
    UnknownFundError,
    load_funds,
)
from asesor_core.portfolio.history import (
    BASE_VALUE,
    HistoryError,
    PriceHistory,
    composite_benchmark_history,
    month_end,
    next_month_end,
    portfolio_history,
    read_histories,
    rebalanced_history,
    write_histories,
)
from scripts.generate_nav_history import (
    SRI_VOLATILITY_BANDS,
    annual_volatility,
    correlation,
    generate,
    histories,
    implausibilities,
)

PROVIDER = LocalFundDataProvider()
WORLD_INDEX_FUND, WORLD_ETF = "ZZFND0000047", "ZZFND0000062"
SHORT_BONDS, YOUNG_FUND = "ZZFND0000088", "ZZFND0000104"


def history(name: str, start: date, *values: float) -> PriceHistory:
    dates = [start]
    while len(dates) < len(values):
        dates.append(next_month_end(dates[-1]))
    return PriceHistory(name=name, dates=tuple(dates), values=values)


JAN = month_end(2025, 1)


# --- Dates and the history model ------------------------------------------------------------


def test_month_ends() -> None:
    assert month_end(2024, 2) == date(2024, 2, 29)
    assert next_month_end(date(2025, 12, 31)) == date(2026, 1, 31)
    assert next_month_end(date(2025, 1, 31)) == date(2025, 2, 28)


def test_returns_and_since() -> None:
    prices = history("x", JAN, 100, 110, 99)
    assert prices.returns() == pytest.approx((0.10, -0.10))
    later = prices.since(next_month_end(JAN))
    assert later.values == (110, 99)
    assert (later.start, later.end) == (month_end(2025, 2), month_end(2025, 3))
    with pytest.raises(HistoryError):
        prices.since(date(2030, 1, 31))


@pytest.mark.parametrize(
    ("dates", "values"),
    [
        ((date(2025, 1, 30), date(2025, 2, 28)), (1.0, 1.0)),  # not a month end
        ((JAN, month_end(2025, 3)), (1.0, 1.0)),  # a gap
        ((JAN, month_end(2025, 2)), (1.0, 0.0)),  # not positive
        ((JAN, month_end(2025, 2)), (1.0, math.nan)),
        ((JAN, month_end(2025, 2)), (1.0,)),  # lengths differ
        ((JAN,), (1.0,)),  # a single value
    ],
)
def test_invalid_histories(dates: tuple[date, ...], values: tuple[float, ...]) -> None:
    with pytest.raises(ValidationError):
        PriceHistory(name="x", dates=dates, values=values)


# --- CSV files ------------------------------------------------------------------------------


def test_write_and_read_back(tmp_path: Path) -> None:
    old = history("old", JAN, 1, 2, 3)
    young = history("young", month_end(2025, 2), 10.5, 11.25)
    path = tmp_path / "h.csv"
    path.write_text(write_histories([old, young]), encoding="utf-8")

    assert path.read_text(encoding="utf-8").splitlines()[1] == "2025-01-31,1.0000,"
    assert read_histories(path) == {"old": old, "young": young}


@pytest.mark.parametrize(
    "text",
    [
        "day,a\n2025-01-31,1\n",  # no date column
        "date\n2025-01-31\n",  # no series
        "date,a\n2025-01-31,1\n2025-02-28,\n2025-03-31,1\n",  # a gap
        "date,a\n2025-01-31,1\n2025-02-28,abc\n",  # not a number
        "date,a\n2025-01-31,1\n2025-03-31,1\n",  # dates not consecutive
    ],
)
def test_invalid_files(tmp_path: Path, text: str) -> None:
    path = tmp_path / "h.csv"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(HistoryError):
        read_histories(path)


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(HistoryError):
        read_histories(tmp_path / "nope.csv")


# --- The demo data --------------------------------------------------------------------------


def test_every_fund_history_ends_at_its_nav() -> None:
    for fund in PROVIDER.list_funds():
        nav = PROVIDER.get_nav_history(fund.isin)
        assert nav.end == fund.nav_date
        assert Decimal(str(nav.values[-1])) == fund.nav
        benchmark = PROVIDER.get_benchmark_history(fund.benchmark)
        assert benchmark.start <= nav.start and benchmark.end == nav.end


def test_ten_years_of_monthly_data_and_one_younger_fund() -> None:
    histories_ = {fund.isin: PROVIDER.get_nav_history(fund.isin) for fund in PROVIDER.list_funds()}
    assert len(histories_[WORLD_INDEX_FUND].returns()) == 120
    young = histories_[YOUNG_FUND]
    assert young.start == month_end(2022, 1)
    assert len(young.returns()) < 60  # no 5-year figures for it


def test_risk_free_history() -> None:
    cash = PROVIDER.get_risk_free_history()
    assert cash.name == RISK_FREE
    assert cash.start <= min(PROVIDER.get_nav_history(f.isin).start for f in PROVIDER.list_funds())


def test_unknown_series() -> None:
    with pytest.raises(UnknownFundError):
        PROVIDER.get_nav_history("ZZFND0000005")
    with pytest.raises(HistoryError):
        PROVIDER.get_benchmark_history("Not an index")


def test_provider_implements_the_history_protocol() -> None:
    assert isinstance(PROVIDER, FundHistoryProvider)


def test_an_index_fund_is_compared_with_the_index_it_tracks() -> None:
    fund = PROVIDER.get_fund(WORLD_INDEX_FUND)
    with pytest.raises(ValidationError, match="index it tracks"):
        Fund.model_validate(fund.model_dump() | {"benchmark": "S&P 500"})


def test_volatility_is_in_the_band_of_each_fund_sri() -> None:
    for fund in PROVIDER.list_funds():
        low, high = SRI_VOLATILITY_BANDS[fund.sri]
        assert low <= annual_volatility(PROVIDER.get_nav_history(fund.isin)) < high, fund.isin


def test_index_funds_move_with_their_index_and_bonds_apart_from_equities() -> None:
    world = PROVIDER.get_nav_history(WORLD_INDEX_FUND)
    assert correlation(world, PROVIDER.get_nav_history(WORLD_ETF)) > 0.99
    assert abs(correlation(world, PROVIDER.get_nav_history(SHORT_BONDS))) < 0.4
    index = PROVIDER.get_benchmark_history("MSCI World")
    active = PROVIDER.get_nav_history("ZZFND0000039")  # active fund, same benchmark
    assert correlation(world, index) > correlation(active, index)


def test_the_files_match_the_generator() -> None:
    navs, benchmarks = generate()
    assert NAV_HISTORY_PATH.read_text(encoding="utf-8") == navs
    assert BENCHMARK_HISTORY_PATH.read_text(encoding="utf-8") == benchmarks


def test_the_demo_history_is_plausible() -> None:
    navs, benchmarks = histories()
    assert implausibilities(list(load_funds()), navs, benchmarks) == []


def test_another_seed_can_be_implausible() -> None:
    """The checks are not vacuous: the seed is chosen because others fail them."""
    navs, benchmarks = histories(seed=1)
    assert implausibilities(list(load_funds()), navs, benchmarks)


# --- Provider checks ------------------------------------------------------------------------


def _write(tmp_path: Path, name: str, text: str) -> Path:
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return path


def _provider(tmp_path: Path, navs: str | None = None, benchmarks: str | None = None) -> None:
    LocalFundDataProvider(
        FUNDS_PATH,
        _write(tmp_path, "n.csv", navs or NAV_HISTORY_PATH.read_text(encoding="utf-8")),
        _write(tmp_path, "b.csv", benchmarks or BENCHMARK_HISTORY_PATH.read_text(encoding="utf-8")),
    )


def test_provider_rejects_a_history_that_does_not_end_at_the_nav(tmp_path: Path) -> None:
    text = NAV_HISTORY_PATH.read_text(encoding="utf-8")
    last = text.splitlines()[-1]
    changed = text.replace(last, last.replace("14.2350", "14.2351"))
    with pytest.raises(FundsError, match="does not end at its NAV"):
        _provider(tmp_path, navs=changed)


def test_provider_rejects_a_missing_fund_history(tmp_path: Path) -> None:
    rows = [line.split(",") for line in NAV_HISTORY_PATH.read_text(encoding="utf-8").splitlines()]
    text = "\n".join(",".join(row[:-1]) for row in rows) + "\n"
    with pytest.raises(FundsError, match="No NAV history"):
        _provider(tmp_path, navs=text)


def test_provider_rejects_missing_benchmarks(tmp_path: Path) -> None:
    rows = BENCHMARK_HISTORY_PATH.read_text(encoding="utf-8").splitlines()
    header = rows[0].split(",")
    for name, message in ((RISK_FREE, "risk-free"), ("MSCI World", "benchmark")):
        k = header.index(name)
        text = "\n".join(",".join(c for i, c in enumerate(r.split(",")) if i != k) for r in rows)
        with pytest.raises(FundsError, match=message):
            _provider(tmp_path, benchmarks=text + "\n")


def test_provider_rejects_a_benchmark_shorter_than_the_fund(tmp_path: Path) -> None:
    rows = BENCHMARK_HISTORY_PATH.read_text(encoding="utf-8").splitlines()
    k = rows[0].split(",").index("MSCI World")
    lines = [rows[0]]
    for number, row in enumerate(rows[1:]):
        cells = row.split(",")
        if number < 3:
            cells[k] = ""  # the index starts three months after the funds
        lines.append(",".join(cells))
    with pytest.raises(FundsError, match="does not cover"):
        _provider(tmp_path, benchmarks="\n".join(lines) + "\n")


def test_provider_reports_an_unreadable_history_file(tmp_path: Path) -> None:
    with pytest.raises(FundsError):
        LocalFundDataProvider(FUNDS_PATH, tmp_path / "nope.csv", BENCHMARK_HISTORY_PATH)


# --- Portfolio histories --------------------------------------------------------------------


class InMemoryHistories:
    """Two funds with hand-made histories that share one benchmark."""

    def __init__(self, navs: dict[str, PriceHistory], benchmark: PriceHistory) -> None:
        base = PROVIDER.get_fund("ZZFND0000039")  # an actively managed fund
        self._funds = {
            isin: base.model_copy(update={"isin": isin, "benchmark": benchmark.name})
            for isin in navs
        }
        self._navs = navs
        self._benchmark = benchmark

    def get_fund(self, isin: str) -> Fund:
        return self._funds[isin]

    def list_funds(self) -> tuple[Fund, ...]:
        return tuple(self._funds.values())

    def get_nav_history(self, isin: str) -> PriceHistory:
        return self._navs[isin]

    def get_benchmark_history(self, benchmark: str) -> PriceHistory:
        return self._benchmark

    def get_risk_free_history(self) -> PriceHistory:
        return self._benchmark


A, B = "ZZFND0000013", "ZZFND0000021"


def test_portfolio_history_by_hand() -> None:
    provider = InMemoryHistories(
        {A: history(A, JAN, 100, 110, 99), B: history(B, JAN, 50, 50, 55)},
        history("Index", JAN, 10, 10, 10),
    )
    result = portfolio_history({A: Decimal(60), B: Decimal(40)}, provider)

    # Month 1: 0.6 x 10 % + 0.4 x 0 % = +6 %; month 2: 0.6 x -10 % + 0.4 x +10 % = -2 %.
    assert result.values == pytest.approx((100, 106, 103.88))
    assert result.dates == (JAN, month_end(2025, 2), month_end(2025, 3))


def test_portfolio_history_starts_with_its_youngest_fund() -> None:
    feb = month_end(2025, 2)
    provider = InMemoryHistories(
        {A: history(A, JAN, 100, 110, 121), B: history(B, feb, 50, 55)},
        history("Index", JAN, 10, 11, 12),
    )
    weights = {A: Decimal(50), B: Decimal(50)}

    result = portfolio_history(weights, provider)
    benchmark = composite_benchmark_history(weights, provider)

    assert result.start == benchmark.start == feb
    assert result.values == pytest.approx((100, 110))
    # Both funds share the benchmark, so the composite is the index itself, rebased.
    assert benchmark.values == pytest.approx((100, 100 * 12 / 11))


def test_histories_that_do_not_overlap() -> None:
    histories_ = {
        "a": history("a", JAN, 1, 2),
        "b": history("b", month_end(2025, 6), 1, 2),
    }
    with pytest.raises(HistoryError, match="do not overlap"):
        rebalanced_history("x", {"a": Decimal(1), "b": Decimal(1)}, histories_)
    with pytest.raises(HistoryError, match="No weights"):
        rebalanced_history("x", {}, histories_)


def test_demo_portfolios_have_a_history_and_a_composite_benchmark() -> None:
    world = PROVIDER.get_nav_history(WORLD_INDEX_FUND)
    weights = {WORLD_INDEX_FUND: Decimal(70), YOUNG_FUND: Decimal(30)}
    result = portfolio_history(weights, PROVIDER)
    benchmark = composite_benchmark_history(weights, PROVIDER)
    assert result.start == benchmark.start == month_end(2022, 1)
    assert result.end == benchmark.end == world.end
    assert result.values[0] == benchmark.values[0] == BASE_VALUE


@given(st.lists(st.floats(min_value=-0.3, max_value=0.3), min_size=1, max_size=24))
def test_one_fund_portfolio_is_the_fund_rebased(returns: list[float]) -> None:
    values = [100.0]
    for r in returns:
        values.append(values[-1] * (1 + r))
    fund = history(A, JAN, *values)
    provider = InMemoryHistories({A: fund}, fund.model_copy(update={"name": "Index"}))

    result = portfolio_history({A: Decimal(100)}, provider)

    assert np.allclose(result.values, values)
