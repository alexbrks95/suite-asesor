"""The whole analysis of a portfolio in one result, shared by the app, the PDF and the API.

`analyse_portfolio` runs every metric once: value and weights, ongoing charges, their
cumulative effect over time and whether each fund earns them, exposure, overlap and repeated
holdings, performance, risk and correlation, the indicative risk class and alerts. The fit
with the client is separate (`fit.assess_portfolio_fit`) because it needs a suitability
assessment.
"""

from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from asesor_core.portfolio.alerts import Alert, portfolio_alerts
from asesor_core.portfolio.data import FundHistoryProvider, Region, Sector
from asesor_core.portfolio.fees import (
    CostJustification,
    FeeProjection,
    cost_justification,
    project_fee_cost,
    reference_ter,
)
from asesor_core.portfolio.fit import IndicativeRisk, indicative_risk
from asesor_core.portfolio.metrics import (
    FundOverlap,
    RepeatedHolding,
    exposure_by_region,
    exposure_by_sector,
    pairwise_overlaps,
    portfolio_weights,
    position_values,
    repeated_holdings,
    weighted_ter,
)
from asesor_core.portfolio.model import Portfolio
from asesor_core.portfolio.performance import PerformanceAnalysis, analyse_performance
from asesor_core.portfolio.rules import PortfolioRules


class PortfolioAnalysis(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    values: dict[str, Decimal]
    total_value: Decimal
    weights: dict[str, Decimal]
    ter_pct: Decimal
    fees: FeeProjection
    costs: tuple[CostJustification, ...]  # by weight, largest first
    regions: dict[Region, Decimal]
    sectors: dict[Sector, Decimal]
    overlaps: tuple[FundOverlap, ...]
    repeated_holdings: tuple[RepeatedHolding, ...]
    performance: PerformanceAnalysis
    risk: IndicativeRisk
    alerts: tuple[Alert, ...]
    rules_version: str


def analyse_portfolio(
    portfolio: Portfolio, provider: FundHistoryProvider, rules: PortfolioRules
) -> PortfolioAnalysis:
    values = position_values(portfolio, provider)
    total = sum(values.values(), Decimal(0))
    weights = portfolio_weights(portfolio, provider)
    ter = weighted_ter(weights, provider)
    return PortfolioAnalysis(
        values=values,
        total_value=total,
        weights=weights,
        ter_pct=ter,
        fees=project_fee_cost(
            total, ter, reference_ter(weights, provider, rules), rules.fee_projection
        ),
        costs=cost_justification(
            sorted(weights, key=lambda isin: weights[isin], reverse=True), provider, rules
        ),
        regions=exposure_by_region(weights, provider),
        sectors=exposure_by_sector(weights, provider),
        overlaps=pairwise_overlaps(weights, provider),
        repeated_holdings=repeated_holdings(weights, provider),
        performance=analyse_performance(weights, provider, rules.analysis.default_months),
        risk=indicative_risk(weights, provider, rules.risk_class),
        alerts=portfolio_alerts(weights, provider, rules),
        rules_version=rules.version,
    )
