"""Rule-based alerts about a portfolio's costs, concentration and overlap.

Each alert names its rule (`config/portfolio_v1.yaml`) and the values behind it; the
thresholds live in the same file. Alerts describe the portfolio in plain language and
never recommend a product.

Overlap between two funds raises one alert at most: ALR-IDX if both track the same index
(their top 10 only show a fraction of an overlap that is almost total), otherwise ALR-OVL if
their top 10 holdings overlap above the threshold or share enough names. Government debt
and cash are not counted as sector concentration.
"""

from collections.abc import Mapping
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from asesor_core.portfolio.data import FundDataProvider, Sector
from asesor_core.portfolio.metrics import (
    exposure_by_region,
    exposure_by_sector,
    pairwise_overlaps,
    validate_weights,
    weighted_ter,
)
from asesor_core.portfolio.rules import PortfolioRuleId, PortfolioRules

NOT_CONCENTRATION_SECTORS = frozenset({Sector.GOVERNMENT, Sector.CASH})


class Alert(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: PortfolioRuleId
    params: dict[str, Decimal | int | str] = Field(default_factory=dict)


def portfolio_alerts(
    weights: Mapping[str, Decimal], provider: FundDataProvider, rules: PortfolioRules
) -> tuple[Alert, ...]:
    """Every alert the portfolio raises: costs, then concentration, then overlap."""
    validate_weights(weights)
    limits = rules.alert_thresholds
    alerts: list[Alert] = []

    ter = weighted_ter(weights, provider)
    if ter > limits.ter_pct:  # the message says "above"
        alerts.append(
            Alert(
                rule_id=PortfolioRuleId.TER,
                params={"ter_pct": ter, "threshold_pct": limits.ter_pct},
            )
        )

    for isin, weight in sorted(weights.items(), key=lambda item: item[1], reverse=True):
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

    for overlap in pairwise_overlaps(weights, provider):
        fund_a = provider.get_fund(overlap.isin_a)
        fund_b = provider.get_fund(overlap.isin_b)
        pair: dict[str, Decimal | int | str] = {
            "fund_a_isin": overlap.isin_a,
            "fund_b_isin": overlap.isin_b,
        }
        if fund_a.tracked_index and fund_a.tracked_index == fund_b.tracked_index:
            alerts.append(
                Alert(
                    rule_id=PortfolioRuleId.SAME_INDEX,
                    params=pair | {"index": fund_a.tracked_index},
                )
            )
        elif (
            overlap.overlap_pct >= limits.overlap_pct
            or len(overlap.common_holdings) >= limits.common_holdings
        ):
            alerts.append(
                Alert(
                    rule_id=PortfolioRuleId.OVERLAP,
                    params=pair
                    | {"common": len(overlap.common_holdings), "overlap_pct": overlap.overlap_pct},
                )
            )

    return tuple(alerts)
