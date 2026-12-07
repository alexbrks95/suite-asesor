"""Rule-based alerts about a portfolio's costs, concentration, repeated holdings and
correlation.

Each alert names its rule (`config/portfolio_v1.yaml`) and the values behind it; the
thresholds live in the same file. Alerts describe the portfolio in plain language and
never recommend a product.

A pair of funds raises one alert at most: ALR-IDX if both track the same index, otherwise
ALR-CORR if their monthly returns are highly correlated. A security that several funds hold
raises ALR-HLD when, added up, it weighs enough in the portfolio. Government debt and cash
are not counted as sector concentration.

ALR-TER is about each fund, not the portfolio's average: a fund whose ongoing charges are
above the reference for its category *and* whose net alpha against its own benchmark has
been negative over 5 years (3 if it is younger; no alert with less history). High charges
that the results have made up for raise no alert.
"""

from collections.abc import Mapping
from decimal import Decimal
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field

from asesor_core.portfolio.data import HUNDRED, Sector
from asesor_core.portfolio.fees import cost_justification
from asesor_core.portfolio.metrics import (
    exposure_by_region,
    exposure_by_sector,
    repeated_holdings,
    validate_weights,
)
from asesor_core.portfolio.performance import correlation_matrix
from asesor_core.portfolio.rules import PortfolioRuleId, PortfolioRules

if TYPE_CHECKING:
    from asesor_core.portfolio.data import FundHistoryProvider

NOT_CONCENTRATION_SECTORS = frozenset({Sector.GOVERNMENT, Sector.CASH})


class Alert(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: PortfolioRuleId
    params: dict[str, Decimal | int | str] = Field(default_factory=dict)


def portfolio_alerts(
    weights: Mapping[str, Decimal], provider: "FundHistoryProvider", rules: PortfolioRules
) -> tuple[Alert, ...]:
    """Every alert the portfolio raises: costs, concentration, repeated holdings, then pairs
    of funds."""
    validate_weights(weights)
    limits = rules.alert_thresholds
    alerts: list[Alert] = []

    by_weight = sorted(weights, key=lambda isin: weights[isin], reverse=True)
    for cost in cost_justification(by_weight, provider, rules):
        if cost.unjustified and cost.net_alpha is not None and cost.months is not None:
            alerts.append(
                Alert(
                    rule_id=PortfolioRuleId.TER,
                    params={
                        "fund_isin": cost.isin,
                        "ter_pct": cost.ter_pct,
                        "reference_pct": cost.reference_ter_pct,
                        "alpha_pct": Decimal(str(cost.net_alpha)) * HUNDRED,
                        "months": cost.months,
                    },
                )
            )

    for isin in by_weight:
        weight = weights[isin]
        if weight >= limits.fund_weight_pct:
            alerts.append(
                Alert(
                    rule_id=PortfolioRuleId.CONCENTRATION,
                    params={"fund_isin": isin, "weight_pct": weight},
                )
            )

    for region, share in exposure_by_region(weights, provider).items():
        if share >= limits.region_pct:
            alerts.append(
                Alert(
                    rule_id=PortfolioRuleId.REGION,
                    params={"region": region.value, "exposure_pct": share},
                )
            )

    for sector, share in exposure_by_sector(weights, provider).items():
        if sector not in NOT_CONCENTRATION_SECTORS and share >= limits.sector_pct:
            alerts.append(
                Alert(
                    rule_id=PortfolioRuleId.SECTOR,
                    params={"sector": sector.value, "exposure_pct": share},
                )
            )

    for holding in repeated_holdings(weights, provider):
        if holding.portfolio_pct >= limits.holding_pct:
            alerts.append(
                Alert(
                    rule_id=PortfolioRuleId.HOLDING,
                    params={
                        "holding": holding.name,
                        "funds_isins": ",".join(holding.isins),
                        "weight_pct": holding.portfolio_pct,
                    },
                )
            )

    months = rules.analysis.default_months
    navs = {isin: provider.get_nav_history(isin) for isin in weights}
    for isin_a, isin_b, correlation in correlation_matrix(navs, months).pairs():
        index_a = provider.get_fund(isin_a).tracked_index
        pair: dict[str, Decimal | int | str] = {"fund_a_isin": isin_a, "fund_b_isin": isin_b}
        if index_a and index_a == provider.get_fund(isin_b).tracked_index:
            alerts.append(
                Alert(rule_id=PortfolioRuleId.SAME_INDEX, params=pair | {"index": index_a})
            )
        elif correlation is not None and correlation >= limits.correlation:
            alerts.append(
                Alert(
                    rule_id=PortfolioRuleId.CORRELATION,
                    params=pair | {"correlation": Decimal(str(correlation)), "months": months},
                )
            )

    return tuple(alerts)
