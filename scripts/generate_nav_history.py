"""Generate the synthetic monthly history of the example funds and their benchmarks.

The funds in `data/examples/funds.yaml` are fictitious, so their past is synthetic too. This
script builds it from a small factor model, with a fixed seed so that it always writes the
same files:

- **Factors**: monthly returns of equity by region, a technology and a value style, euro
  and global bonds, short-term bonds, with fixed means, volatilities and correlations, plus
  two market episodes (the COVID crash and recovery of 2020, the fall of equities and bonds
  with the rise in interest rates of 2022) and a cash rate that follows a plausible path
  (negative until mid-2022, then up and back down).
- **Benchmarks**: fixed mixes of the factors, rebalanced monthly. Their names are those of
  real indices, but the values are not: like the funds' holdings, they are illustrative.
- **Funds**: an index fund follows its index minus its ongoing charges, with a small
  tracking error. An actively managed fund has a beta to its benchmark, a gross alpha before
  charges and a larger tracking error. Each fund's last value is its `nav` at `nav_date`.

The random part of the factor returns has its sample mean removed in every 5-year block, so
that 5- and 10-year returns come from the stated means and the two episodes, not from a
lucky or unlucky draw; the episodes are added afterwards, so they really lower the years
they happen in. The parameters are chosen so that each fund's volatility falls in the band
of its SRI, the two funds that track the MSCI World move almost together, and bonds and
equities are only loosely correlated. The tests check those properties and that the files
match this script.

Run it from the project root:

    uv run python scripts/generate_nav_history.py
"""

import math
from datetime import date
from itertools import pairwise
from pathlib import Path

import numpy as np

from asesor_core.common.paths import EXAMPLES_DIR
from asesor_core.portfolio.data import (
    BENCHMARK_HISTORY_PATH,
    NAV_HISTORY_PATH,
    RISK_FREE,
    Fund,
    load_funds,
)
from asesor_core.portfolio.history import (
    BASE_VALUE,
    PriceHistory,
    month_end,
    next_month_end,
    write_histories,
)

# The first seed (counting from 1) whose history passes `implausibilities`: a random draw
# can give implausible years (an index up 50 %, or not falling in 2022), so the seed is
# chosen, openly, by the checks at the end of this file.
SEED = 123
START = month_end(2016, 11)
END = month_end(2026, 11)  # every fund's nav_date
DEMEAN_MONTHS = 60

# --- Factors ------------------------------------------------------------------------------

# Annual mean (simple, in EUR) and volatility. Style factors are excess returns.
FACTORS: dict[str, tuple[float, float]] = {
    "us_equity": (0.110, 0.16),
    "europe_equity": (0.080, 0.15),
    "japan_equity": (0.070, 0.15),
    "pacific_equity": (0.070, 0.17),
    "em_equity": (0.065, 0.17),
    "technology": (0.035, 0.12),
    "value": (0.000, 0.06),
    "euro_bonds": (0.015, 0.055),
    "global_bonds": (0.015, 0.055),
    "short_bonds": (0.012, 0.015),
}
EQUITY = ("us_equity", "europe_equity", "japan_equity", "pacific_equity", "em_equity")
CORRELATIONS: dict[tuple[str, str], float] = {
    ("us_equity", "europe_equity"): 0.75,
    ("us_equity", "japan_equity"): 0.60,
    ("us_equity", "pacific_equity"): 0.65,
    ("us_equity", "em_equity"): 0.65,
    ("europe_equity", "japan_equity"): 0.60,
    ("europe_equity", "pacific_equity"): 0.65,
    ("europe_equity", "em_equity"): 0.65,
    ("japan_equity", "pacific_equity"): 0.60,
    ("japan_equity", "em_equity"): 0.55,
    ("pacific_equity", "em_equity"): 0.75,
    # Technology is a high-beta part of the US market: its excess return rises with it.
    ("us_equity", "technology"): 0.40,
    ("euro_bonds", "global_bonds"): 0.85,
    ("euro_bonds", "short_bonds"): 0.60,
    ("global_bonds", "short_bonds"): 0.55,
    **{(equity, "euro_bonds"): 0.10 for equity in EQUITY},
    **{(equity, "global_bonds"): 0.10 for equity in EQUITY},
    **{(equity, "short_bonds"): 0.05 for equity in EQUITY},
}

# Added to the factor returns in given months: (year, month) -> {factor: return}. The
# means above include them: over 10 years they lower each factor's return.
_EQUITY_SHOCK = {
    (2020, 2): -0.08,
    (2020, 3): -0.13,
    (2020, 4): 0.10,
    **{(2020, month): 0.035 for month in range(5, 9)},
    **{(2022, month): -0.025 for month in range(1, 10)},
}
_BOND_SHOCK = {(2020, 3): -0.015, **{(2022, month): -0.016 for month in range(1, 11)}}
SHOCKS: dict[tuple[int, int], dict[str, float]] = {}
for key, shock in _EQUITY_SHOCK.items():
    SHOCKS.setdefault(key, {}).update(dict.fromkeys(EQUITY, shock))
for key, shock in _BOND_SHOCK.items():
    SHOCKS.setdefault(key, {}).update({"euro_bonds": shock, "global_bonds": shock})
    SHOCKS[key]["short_bonds"] = shock / 6

# Annual cash rate at some month ends; linear in between.
CASH_RATE: list[tuple[date, float]] = [
    (START, -0.0035),
    (month_end(2022, 6), -0.0055),
    (month_end(2023, 3), 0.0300),
    (month_end(2023, 10), 0.0390),
    (month_end(2024, 5), 0.0390),
    (month_end(2025, 6), 0.0190),
    (END, 0.0190),
]

# --- Benchmarks ---------------------------------------------------------------------------

# Simple mixes of factors (and "cash"), rebalanced monthly.
INDICES: dict[str, dict[str, float]] = {
    "MSCI World": {
        "us_equity": 0.72,
        "europe_equity": 0.16,
        "japan_equity": 0.06,
        "pacific_equity": 0.06,
    },
    "S&P 500": {"us_equity": 1.0},
    "MSCI Emerging Markets": {"em_equity": 1.0},
    "MSCI Europe Value": {"europe_equity": 1.0, "value": 1.0},
    "MSCI World Information Technology": {
        "us_equity": 0.85,
        "europe_equity": 0.06,
        "japan_equity": 0.04,
        "em_equity": 0.05,
        "technology": 1.0,
    },
    "Bloomberg Euro Aggregate": {"euro_bonds": 1.0},
    "Bloomberg Euro Aggregate 1-3 Year": {"short_bonds": 1.0},
    "Bloomberg Global Aggregate (EUR hedged)": {"global_bonds": 1.0},
    RISK_FREE: {"cash": 1.0},
}
# Mixes of indices, rebalanced monthly.
BLENDS: dict[str, dict[str, float]] = {
    "80% MSCI World + 20% Bloomberg Euro Aggregate": {
        "MSCI World": 0.8,
        "Bloomberg Euro Aggregate": 0.2,
    },
    "25% MSCI World + 75% Bloomberg Euro Aggregate": {
        "MSCI World": 0.25,
        "Bloomberg Euro Aggregate": 0.75,
    },
}

# --- Funds --------------------------------------------------------------------------------

# beta to the benchmark, gross alpha before charges (annual), tracking error (annual) and
# launch date (None: older than the history). Index funds have beta 1 and no alpha.
FUND_MODEL: dict[str, tuple[float, float, float, date | None]] = {
    "AAFND0000019": (1.15, 0.000, 0.030, None),  # flexible multi-asset
    "AAFND0000027": (1.10, 0.000, 0.015, None),  # moderate multi-asset
    "AAFND0000035": (1.00, 0.003, 0.035, None),  # global equity select
    "AAFND0000043": (1.00, 0.000, 0.0010, None),  # MSCI World index fund
    "AAFND0000050": (1.00, 0.000, 0.0030, None),  # emerging markets index fund
    "AAFND0000068": (1.00, 0.000, 0.0008, None),  # MSCI World ETF
    "AAFND0000076": (1.00, 0.000, 0.0015, None),  # S&P 500 index fund
    "AAFND0000084": (1.00, 0.000, 0.0040, None),  # short-term bonds
    "AAFND0000092": (1.00, 0.000, 0.0005, None),  # money market
    "AAFND0000100": (1.00, 0.000, 0.0015, month_end(2022, 1)),  # global bonds index fund
    "AAFND0000118": (1.05, 0.030, 0.040, None),  # European value
    "AAFND0000126": (1.05, 0.000, 0.050, None),  # global technology
    "AAFND0000134": (0.90, 0.020, 0.015, None),  # flexible euro bonds
}

# Each fund's own random stream for its tracking error. The numbers are the last digits of
# the ISINs the series were first generated with (prefix ZZ, until December 2026), kept so
# that renaming a fund does not change its history.
NOISE_STREAMS: dict[str, int] = {
    "AAFND0000019": 13,
    "AAFND0000027": 21,
    "AAFND0000035": 39,
    "AAFND0000043": 47,
    "AAFND0000050": 54,
    "AAFND0000068": 62,
    "AAFND0000076": 70,
    "AAFND0000084": 88,
    "AAFND0000092": 96,
    "AAFND0000100": 104,
    "AAFND0000118": 112,
    "AAFND0000126": 120,
    "AAFND0000134": 138,
}


def month_ends(start: date = START, end: date = END) -> list[date]:
    days = [start]
    while days[-1] < end:
        days.append(next_month_end(days[-1]))
    return days


def cash_rates(days: list[date]) -> np.ndarray:
    """Monthly cash return for each month after the first date."""
    knots = [(day - START).days for day, _ in CASH_RATE]
    rates = [rate for _, rate in CASH_RATE]
    annual = np.interp([(day - START).days for day in days[1:]], knots, rates)
    return annual / 12


def factor_returns(days: list[date], seed: int = SEED) -> dict[str, np.ndarray]:
    """Monthly simple returns of each factor, plus "cash"."""
    names = list(FACTORS)
    correlation = np.eye(len(names))
    for (a, b), value in CORRELATIONS.items():
        i, j = names.index(a), names.index(b)
        correlation[i, j] = correlation[j, i] = value
    vols = np.array([FACTORS[name][1] for name in names]) / math.sqrt(12)
    covariance = np.outer(vols, vols) * correlation
    draws = np.random.default_rng(seed).standard_normal((len(days) - 1, len(names)))
    log_returns = draws @ np.linalg.cholesky(covariance).T
    # Remove the random part's mean in each 5-year block, so that over 5 and 10 years each
    # factor earns its stated mean plus the episodes, not a lucky or unlucky draw.
    for block in range(0, len(log_returns), DEMEAN_MONTHS):
        rows = slice(block, block + DEMEAN_MONTHS)
        log_returns[rows] -= log_returns[rows].mean(axis=0)
    for month, day in enumerate(days[1:]):
        for name, shock in SHOCKS.get((day.year, day.month), {}).items():
            log_returns[month, names.index(name)] += math.log1p(shock)
    for k, name in enumerate(names):
        mean, vol = FACTORS[name]
        log_returns[:, k] += math.log(1 + mean) / 12 - vol**2 / 24
    returns = {name: np.expm1(log_returns[:, k]) for k, name in enumerate(names)}
    returns["cash"] = cash_rates(days)
    return returns


def _mix(parts: dict[str, np.ndarray], weights: dict[str, float]) -> np.ndarray:
    """Monthly returns of a mix rebalanced to `weights` every month."""
    total = np.zeros_like(next(iter(parts.values())))
    for name, weight in weights.items():
        total += weight * parts[name]
    return total


def index_returns(factors: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    indices = {name: _mix(factors, mix) for name, mix in INDICES.items()}
    for name, mix in BLENDS.items():
        indices[name] = _mix(indices, mix)
    return indices


def fund_returns(
    fund: Fund, benchmark: np.ndarray, cash: np.ndarray, months: int, seed: int = SEED
) -> np.ndarray:
    beta, alpha, tracking_error, _ = FUND_MODEL[fund.isin]
    noise = np.random.default_rng([seed, NOISE_STREAMS[fund.isin]]).standard_normal(months)
    charges = float(fund.ter_pct) / 100
    return (
        cash
        + beta * (benchmark - cash)
        + (alpha - charges) / 12
        + tracking_error / math.sqrt(12) * noise
    )


def _history(name: str, days: list[date], returns: np.ndarray, last: float) -> PriceHistory:
    """Values that compound `returns` and end at `last`, rounded to 4 decimal places."""
    growth = np.concatenate([[1.0], np.cumprod(1 + returns)])
    values = [round(float(value), 4) for value in last * growth / growth[-1]]
    return PriceHistory(name=name, dates=tuple(days), values=tuple(values))


def histories(
    funds_path: Path | None = None, seed: int = SEED
) -> tuple[list[PriceHistory], list[PriceHistory]]:
    """The funds' NAV histories and the benchmark histories."""
    funds = load_funds() if funds_path is None else load_funds(funds_path)
    days = month_ends()
    factors = factor_returns(days, seed)
    indices = index_returns(factors)

    benchmarks = []
    for name, returns in indices.items():
        growth = np.concatenate([[1.0], np.cumprod(1 + returns)])
        values = tuple(round(BASE_VALUE * float(value), 4) for value in growth)
        benchmarks.append(PriceHistory(name=name, dates=tuple(days), values=values))

    navs = []
    for fund in funds:
        if fund.nav_date != END:
            raise ValueError(f"{fund.isin}: nav_date must be {END}")
        if fund.benchmark not in indices:
            raise ValueError(f"{fund.isin}: no model for the benchmark {fund.benchmark!r}")
        months = len(days) - 1
        returns = fund_returns(fund, indices[fund.benchmark], factors["cash"], months, seed)
        launch = FUND_MODEL[fund.isin][3] or START
        first = days.index(launch)
        navs.append(_history(fund.isin, days[first:], returns[first:], float(fund.nav)))

    return navs, benchmarks


def generate(funds_path: Path | None = None) -> tuple[str, str]:
    """The NAV and benchmark history files, as CSV text."""
    navs, benchmarks = histories(funds_path)
    return write_histories(navs), write_histories(benchmarks)


# --- Plausibility -------------------------------------------------------------------------

# SRI market risk classes by VaR-equivalent volatility (Delegated Regulation (EU) 2017/653,
# Annex II, Part 1, point 11). Plain annualised volatility is used here as an approximation.
SRI_VOLATILITY_BANDS: dict[int, tuple[float, float]] = {
    1: (0.0, 0.005),
    2: (0.005, 0.05),
    3: (0.05, 0.12),
    4: (0.12, 0.20),
    5: (0.20, 0.30),
    6: (0.30, 0.80),
    7: (0.80, math.inf),
}
EQUITY_INDICES = (
    "MSCI World",
    "S&P 500",
    "MSCI Emerging Markets",
    "MSCI Europe Value",
    "MSCI World Information Technology",
)
BOND_INDICES = (
    "Bloomberg Euro Aggregate",
    "Bloomberg Euro Aggregate 1-3 Year",
    "Bloomberg Global Aggregate (EUR hedged)",
)
EQUITY_YEAR_RANGE = (-0.25, 0.35)
TECHNOLOGY_YEAR_RANGE = (-0.40, 0.60)  # about twice as volatile as the broad indices
BOND_YEAR_RANGE = (-0.18, 0.12)
# Any 12 months in a row of a fund, by its SRI: the riskier the fund, the wider the range.
FUND_ROLLING_YEAR_RANGE: dict[int, tuple[float, float]] = {
    1: (-0.02, 0.06),
    2: (-0.10, 0.15),
    3: (-0.25, 0.30),
    4: (-0.40, 0.60),
    5: (-0.55, 0.85),
}


def annual_volatility(history: PriceHistory, months: int = 60) -> float:
    returns = np.array(history.returns()[-months:])
    return float(returns.std(ddof=1)) * math.sqrt(12)


def correlation(a: PriceHistory, b: PriceHistory, months: int = 36) -> float:
    return float(np.corrcoef(a.returns()[-months:], b.returns()[-months:])[0, 1])


def calendar_year_returns(history: PriceHistory) -> dict[int, float]:
    """Return of each full calendar year in the history."""
    year_ends = {
        day.year: value
        for day, value in zip(history.dates, history.values, strict=True)
        if day.month == 12
    }
    return {
        year: year_ends[year] / year_ends[year - 1] - 1
        for year in year_ends
        if year - 1 in year_ends
    }


def rolling_year_returns(history: PriceHistory) -> list[float]:
    """Return over every 12 months in a row."""
    values = history.values
    return [values[i] / values[i - 12] - 1 for i in range(12, len(values))]


def _change(history: PriceHistory, start: date, end: date) -> float:
    values = dict(zip(history.dates, history.values, strict=True))
    return values[end] / values[start] - 1


def implausibilities(
    funds: list[Fund], navs: list[PriceHistory], benchmarks: list[PriceHistory]
) -> list[str]:
    """What makes a generated history implausible; empty if nothing does.

    Each fund's volatility (5 years, or its whole history if shorter) is in the band of its
    SRI; no calendar year of an equity or bond index, and no 12 months of a fund, are
    extreme; equities fall in the first quarter of 2020 and end the year up; every equity
    and bond index falls in 2022; funds that track the same
    index move together; bonds and equities are loosely correlated; developed and emerging
    equities are clearly correlated, and so are technology and US equities.
    """
    problems: list[str] = []
    nav = {history.name: history for history in navs}
    index = {history.name: history for history in benchmarks}
    for fund in funds:
        low, high = SRI_VOLATILITY_BANDS[fund.sri]
        volatility = annual_volatility(nav[fund.isin])
        if not low <= volatility < high:
            problems.append(f"{fund.isin}: volatility {volatility:.1%} outside SRI {fund.sri}")
        low, high = FUND_ROLLING_YEAR_RANGE[fund.sri]
        extremes = [
            value for value in rolling_year_returns(nav[fund.isin]) if not low <= value <= high
        ]
        if extremes:
            problems.append(f"{fund.isin}: {max(extremes, key=abs):.1%} in 12 months")
    for names, (low, high) in (
        (EQUITY_INDICES[:-1], EQUITY_YEAR_RANGE),
        (EQUITY_INDICES[-1:], TECHNOLOGY_YEAR_RANGE),
        (BOND_INDICES, BOND_YEAR_RANGE),
    ):
        for name in names:
            for year, value in calendar_year_returns(index[name]).items():
                if not low <= value <= high:
                    problems.append(f"{name}: {value:.1%} in {year}")
    by_index: dict[str, list[str]] = {}
    for fund in funds:
        if fund.tracked_index is not None:
            by_index.setdefault(fund.tracked_index, []).append(fund.isin)
    for isins in by_index.values():
        for a, b in pairwise(isins):
            if correlation(nav[a], nav[b]) < 0.99:
                problems.append(f"{a} and {b} track the same index but do not move together")
    world, bonds = index["MSCI World"], index["Bloomberg Euro Aggregate"]
    if _change(world, month_end(2019, 12), month_end(2020, 3)) > -0.10:
        problems.append("Equities do not fall in the first quarter of 2020")
    if calendar_year_returns(world)[2020] <= 0:
        problems.append("Equities do not recover in 2020")
    for name in (*EQUITY_INDICES, *BOND_INDICES):
        if calendar_year_returns(index[name])[2022] >= 0:
            problems.append(f"{name} does not fall in 2022")
    if calendar_year_returns(world)[2022] > -0.05 or calendar_year_returns(bonds)[2022] > -0.08:
        problems.append("Equities and bonds do not both fall clearly in 2022")
    if abs(correlation(index["MSCI World"], index["Bloomberg Euro Aggregate"])) > 0.4:
        problems.append("Bonds and equities are too correlated")
    if correlation(index["MSCI World"], index["MSCI Emerging Markets"]) < 0.5:
        problems.append("Developed and emerging equities are too loosely correlated")
    if correlation(index["S&P 500"], index["MSCI World Information Technology"]) < 0.75:
        problems.append("Technology and US equities are too loosely correlated")
    return problems


def main() -> None:
    navs, benchmarks = generate()
    NAV_HISTORY_PATH.write_text(navs, encoding="utf-8", newline="\n")
    BENCHMARK_HISTORY_PATH.write_text(benchmarks, encoding="utf-8", newline="\n")
    print(f"Written {NAV_HISTORY_PATH.relative_to(EXAMPLES_DIR.parents[1])}")
    print(f"Written {BENCHMARK_HISTORY_PATH.relative_to(EXAMPLES_DIR.parents[1])}")


if __name__ == "__main__":
    main()
