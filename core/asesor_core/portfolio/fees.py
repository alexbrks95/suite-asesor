"""Costs of a portfolio: what the ongoing charges cost, and whether each fund earns them.

Two separate questions, neither of which compares the portfolio with an index portfolio:

1. **The cumulative effect of costs** (`project_fee_cost`), from today's value and at the
   same gross return:
   - the portfolio with its current ongoing charges;
   - the same portfolio with the **typical charges of its funds' categories** (each fund at
     the reference TER of its category, `config/portfolio_v1.yaml`), a realistic and neutral
     alternative: same kinds of funds, typical prices, no assumption that the client should
     index;
   - the euros the current charges take, including the return they would have earned (the
     value with no charges at all minus the value with the current ones). A portfolio is never
     free, so the value without charges is only used to measure this, never shown as an
     alternative.
   Each year a value grows by (gross return - TER), so with a constant return the yearly
   **reduction in yield** is the TER itself. This follows the idea of the MiFID II
   illustration of the cumulative effect of costs on return (Delegated Regulation (EU)
   2017/565, art. 50(10): the effect of the overall costs on the return, any anticipated
   spikes or fluctuations in the costs, and a description). Only ongoing charges are
   counted: subscription and redemption fees, transaction costs and advice fees are not in
   the dataset, so there are no spikes to show. It is an illustration under fixed
   assumptions, not a forecast.

2. **Whether each fund earns its charges** (`cost_justification`): its results net of
   charges against its own benchmark, from the monthly histories. Jensen's alpha is already
   net of the TER, so a positive alpha means the fund has more than covered its charges over
   the period; a negative one, that they were not made up for. The TER is also compared with
   the reference for the fund's category, so that an actively managed bond fund is compared
   with bond funds, not with an index fund. Past results only: they say nothing certain about
   the future.
"""

from collections.abc import Iterable, Mapping
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field

from asesor_core.portfolio.data import HUNDRED, FundCategory
from asesor_core.portfolio.performance import Period, RiskStats, period_return, risk_stats
from asesor_core.portfolio.rules import FeeAssumptions, PortfolioRules

if TYPE_CHECKING:
    from asesor_core.portfolio.data import FundDataProvider, FundHistoryProvider

JUSTIFICATION_MONTHS = (60, 36)  # 5 years, or 3 if the fund is younger


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


# --- 1. Cumulative effect of costs ----------------------------------------------------------


def reference_ter(
    weights: Mapping[str, Decimal], provider: "FundDataProvider", rules: PortfolioRules
) -> Decimal:
    """Weighted TER the portfolio would have with each fund at its category's reference."""
    references = rules.cost_reference.ter_by_category_pct
    return (
        sum(
            (
                weight * references[provider.get_fund(isin).category]
                for isin, weight in weights.items()
            ),
            Decimal(0),
        )
        / HUNDRED
    )


class FeeProjectionYear(_Frozen):
    year: int = Field(ge=0)
    value_with_costs: Decimal  # current charges
    value_reference: Decimal  # each fund at the typical charges of its category
    value_without_costs: Decimal  # only to measure what the charges take

    @property
    def fee_cost(self) -> Decimal:
        """Euros the current charges have taken by this year, with the return they would have
        earned."""
        return self.value_without_costs - self.value_with_costs

    @property
    def cost_vs_reference(self) -> Decimal:
        """Euros the current charges cost over typical ones; negative if they are lower."""
        return self.value_reference - self.value_with_costs


class FeeProjection(_Frozen):
    initial_value: Decimal
    ter_pct: Decimal
    reference_ter_pct: Decimal
    gross_return_pct: Decimal
    years: tuple[FeeProjectionYear, ...] = Field(description="Year 0 to the last horizon")
    horizons_years: tuple[int, ...]

    def at(self, year: int) -> FeeProjectionYear:
        return self.years[year]

    @property
    def horizons(self) -> tuple[FeeProjectionYear, ...]:
        return tuple(self.at(year) for year in self.horizons_years)

    @property
    def net_return_pct(self) -> Decimal:
        return self.gross_return_pct - self.ter_pct

    @property
    def reduction_in_yield_pct(self) -> Decimal:
        """Yearly return lost to the charges: with a constant return, the TER."""
        return self.gross_return_pct - self.net_return_pct

    @property
    def cheaper_than_reference(self) -> bool:
        return self.ter_pct < self.reference_ter_pct


def project_fee_cost(
    initial_value: Decimal,
    ter_pct: Decimal,
    reference_ter_pct: Decimal,
    assumptions: FeeAssumptions,
) -> FeeProjection:
    """Yearly value of the portfolio with its charges, with typical ones and with none."""
    gross = assumptions.gross_return_pct
    growth = {
        "with": 1 + (gross - ter_pct) / HUNDRED,
        "reference": 1 + (gross - reference_ter_pct) / HUNDRED,
        "without": 1 + gross / HUNDRED,
    }
    values = dict.fromkeys(growth, initial_value)
    years = []
    for year in range(assumptions.horizons_years[-1] + 1):
        if year:
            values = {name: value * growth[name] for name, value in values.items()}
        years.append(
            FeeProjectionYear(
                year=year,
                value_with_costs=values["with"],
                value_reference=values["reference"],
                value_without_costs=values["without"],
            )
        )

    return FeeProjection(
        initial_value=initial_value,
        ter_pct=ter_pct,
        reference_ter_pct=reference_ter_pct,
        gross_return_pct=gross,
        years=tuple(years),
        horizons_years=assumptions.horizons_years,
    )


# --- 2. Whether each fund earns its charges -------------------------------------------------


class CostVerdict(StrEnum):
    COVERED = "covered"  # net alpha zero or positive: results have covered the charges
    NOT_COVERED = "not_covered"  # net alpha negative
    NO_DATA = "no_data"  # less than 3 years of history: no judgement


class CostJustification(_Frozen):
    isin: str
    category: FundCategory
    ter_pct: Decimal
    reference_ter_pct: Decimal
    months: int | None  # window of the verdict: 60, 36, or None without enough history
    net_alpha: float | None  # against the benchmark, after charges (fraction; `_net_alpha`)
    information_ratio: float | None
    excess_return: dict[Period, float | None]  # annualised fund - benchmark, 3 and 5 years
    verdict: CostVerdict

    @property
    def above_reference(self) -> bool:
        return self.ter_pct > self.reference_ter_pct

    @property
    def unjustified(self) -> bool:
        """Charges above the category's reference, not made up for by the results."""
        return self.above_reference and self.verdict is CostVerdict.NOT_COVERED


def _net_alpha(stats: RiskStats) -> float | None:
    """Jensen's alpha; for a fund compared with the cash rate itself (a money market fund),
    where beta cannot be estimated, the annualised mean return over its benchmark."""
    if stats.alpha is not None:
        return stats.alpha
    if stats.information_ratio is not None and stats.tracking_error is not None:
        return stats.information_ratio * stats.tracking_error
    return None


def cost_justification(
    isins: Iterable[str], provider: "FundHistoryProvider", rules: PortfolioRules
) -> tuple[CostJustification, ...]:
    """For each fund: its charges against its category and its results against its index."""
    risk_free = provider.get_risk_free_history()
    results = []
    for isin in isins:
        fund = provider.get_fund(isin)
        nav = provider.get_nav_history(isin)
        benchmark = provider.get_benchmark_history(fund.benchmark)
        stats, alpha = None, None
        for months in JUSTIFICATION_MONTHS:
            stats = risk_stats(nav, months, risk_free, benchmark)
            alpha = _net_alpha(stats)
            if alpha is not None:
                break
        excess: dict[Period, float | None] = {}
        for period in (Period.Y3, Period.Y5):
            own, index = period_return(nav, period), period_return(benchmark, period)
            excess[period] = (
                own.annualised - index.annualised
                if own.annualised is not None and index.annualised is not None
                else None
            )
        if stats is None or alpha is None:
            verdict = CostVerdict.NO_DATA
        else:
            verdict = CostVerdict.COVERED if alpha >= 0 else CostVerdict.NOT_COVERED
        results.append(
            CostJustification(
                isin=isin,
                category=fund.category,
                ter_pct=fund.ter_pct,
                reference_ter_pct=rules.cost_reference.ter_by_category_pct[fund.category],
                months=stats.months if stats and alpha is not None else None,
                net_alpha=alpha,
                information_ratio=stats.information_ratio if stats and alpha is not None else None,
                excess_return=excess,
                verdict=verdict,
            )
        )
    return tuple(results)
