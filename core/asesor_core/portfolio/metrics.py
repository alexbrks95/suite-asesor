"""Base portfolio metrics: value, weights, ongoing charges, exposure, overlap and repeated
holdings.

Every figure is a percentage (0-100) or an amount in euros, as an unrounded `Decimal`:
rounding happens only when a result is shown.

Weights are passed as `{isin: weight_pct}`. They come either from a `Portfolio` held in
units (`portfolio_weights`) or straight from the user, e.g. a target portfolio; both go
through `validate_weights`.

**Overlap is a lower bound.** Only each fund's top 10 holdings are known, so the overlap
between two funds is the sum, over the holdings they share in those lists, of the smaller
of the two weights. Positions outside the top 10 may overlap too, so the true overlap can
only be higher: two funds tracking the same index overlap almost 100%, but their top 10
show only the weight of those ten names. The same goes for **repeated holdings**: the
weight of a security that several funds hold, counted only where it is in their top 10.

Overlap and repeated holdings point to specific securities held twice. Whether the funds
really diversify each other is measured by the correlation of their returns
(`performance.py`).
"""

from collections.abc import Callable, Iterable, Mapping
from decimal import Decimal
from itertools import combinations

from pydantic import BaseModel, ConfigDict

from asesor_core.portfolio.data import HUNDRED, Fund, FundDataProvider, Region, Sector
from asesor_core.portfolio.model import Portfolio

WEIGHTS_TOLERANCE = Decimal("0.01")


class WeightsError(ValueError):
    """The weights are negative, empty or do not add up to 100%."""


def validate_weights(
    weights: Mapping[str, Decimal], tolerance: Decimal = WEIGHTS_TOLERANCE
) -> None:
    """Raise `WeightsError` unless the weights are positive and add up to 100%."""
    if not weights:
        raise WeightsError("A portfolio needs at least one weight")
    if any(weight <= 0 for weight in weights.values()):
        raise WeightsError("Every weight must be positive")
    total = sum(weights.values(), Decimal(0))
    if abs(total - HUNDRED) > tolerance:
        raise WeightsError(f"Weights must add up to 100%, not {total}%")


def position_values(portfolio: Portfolio, provider: FundDataProvider) -> dict[str, Decimal]:
    """Market value of each position in euros: units x the fund's latest NAV."""
    return {
        position.isin: position.units * provider.get_fund(position.isin).nav
        for position in portfolio.positions
    }


def portfolio_value(portfolio: Portfolio, provider: FundDataProvider) -> Decimal:
    return sum(position_values(portfolio, provider).values(), Decimal(0))


def portfolio_weights(portfolio: Portfolio, provider: FundDataProvider) -> dict[str, Decimal]:
    """Weight of each position in % of the portfolio's market value."""
    values = position_values(portfolio, provider)
    total = sum(values.values(), Decimal(0))
    return {isin: value / total * HUNDRED for isin, value in values.items()}


def weighted_ter(weights: Mapping[str, Decimal], provider: FundDataProvider) -> Decimal:
    """Ongoing charges of the whole portfolio, in % per year."""
    validate_weights(weights)
    return sum(
        (weight * provider.get_fund(isin).ter_pct / HUNDRED for isin, weight in weights.items()),
        Decimal(0),
    )


def _exposure[K](
    weights: Mapping[str, Decimal],
    provider: FundDataProvider,
    breakdown: Callable[[Fund], Mapping[K, Decimal]],
) -> dict[K, Decimal]:
    validate_weights(weights)
    exposure: dict[K, Decimal] = {}
    for isin, weight in weights.items():
        for key, share in breakdown(provider.get_fund(isin)).items():
            exposure[key] = exposure.get(key, Decimal(0)) + weight * share / HUNDRED
    return dict(sorted(exposure.items(), key=lambda item: item[1], reverse=True))


def exposure_by_region(
    weights: Mapping[str, Decimal], provider: FundDataProvider
) -> dict[Region, Decimal]:
    """Look-through exposure of the portfolio to each region, in %, largest first."""
    return _exposure(weights, provider, lambda fund: fund.regions)


def exposure_by_sector(
    weights: Mapping[str, Decimal], provider: FundDataProvider
) -> dict[Sector, Decimal]:
    """Look-through exposure of the portfolio to each sector, in %, largest first."""
    return _exposure(weights, provider, lambda fund: fund.sectors)


class FundOverlap(BaseModel):
    """Overlap between two funds' top 10 holdings (a lower bound of the true overlap)."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    isin_a: str
    isin_b: str
    overlap_pct: Decimal
    common_holdings: tuple[str, ...]


def fund_overlap(fund_a: Fund, fund_b: Fund) -> FundOverlap:
    """Sum of the smaller weight of every holding both funds have in their top 10."""
    weights_b = {holding.name: holding.weight_pct for holding in fund_b.top_holdings}
    common = [h for h in fund_a.top_holdings if h.name in weights_b]
    return FundOverlap(
        isin_a=fund_a.isin,
        isin_b=fund_b.isin,
        overlap_pct=sum((min(h.weight_pct, weights_b[h.name]) for h in common), Decimal(0)),
        common_holdings=tuple(h.name for h in common),
    )


def pairwise_overlaps(isins: Iterable[str], provider: FundDataProvider) -> tuple[FundOverlap, ...]:
    """Overlap of every pair of funds, highest first."""
    funds = [provider.get_fund(isin) for isin in dict.fromkeys(isins)]
    overlaps = (fund_overlap(a, b) for a, b in combinations(funds, 2))
    return tuple(sorted(overlaps, key=lambda overlap: overlap.overlap_pct, reverse=True))


class RepeatedHolding(BaseModel):
    """A security in the top 10 of several funds, with its weight in the whole portfolio."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str
    isins: tuple[str, ...]
    portfolio_pct: Decimal


def repeated_holdings(
    weights: Mapping[str, Decimal], provider: FundDataProvider
) -> tuple[RepeatedHolding, ...]:
    """Holdings in the top 10 of two funds or more, heaviest in the portfolio first.

    The weight is a lower bound: a fund may hold the security outside its top 10.
    """
    validate_weights(weights)
    parts: dict[str, list[tuple[str, Decimal]]] = {}
    for isin, weight in weights.items():
        for holding in provider.get_fund(isin).top_holdings:
            parts.setdefault(holding.name, []).append((isin, weight * holding.weight_pct / HUNDRED))
    repeated = [
        RepeatedHolding(
            name=name,
            isins=tuple(isin for isin, _ in funds),
            portfolio_pct=sum((share for _, share in funds), Decimal(0)),
        )
        for name, funds in parts.items()
        if len(funds) >= 2
    ]
    return tuple(sorted(repeated, key=lambda holding: (-holding.portfolio_pct, holding.name)))
