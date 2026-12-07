"""Fit of a whole portfolio with the client: fund by fund and as a portfolio.

Each fund goes through the product fit rules (`assess_fit`). The portfolio is then judged
with a portfolio approach (ESMA35-43-3448, para. 62): a fund outside its positive target
market can be held for diversification if the portfolio as a whole is suitable. Here that
means three checks (`config/portfolio_v1.yaml`):

- PF-DIV: every fund outside its target market is outside only for reasons a portfolio
  approach can justify; client type and knowledge never qualify (para. 64).
- PF-DIV-MAX: those funds together stay within the share of the portfolio the firm allows.
- PF-RISK: the portfolio's indicative risk stays within the firm's maximum SRI for the
  client's profile.

**The indicative risk is an approximation.** The PRIIPs summary risk indicator (SRI) is a
class assigned from each product's market and credit risk; it is not additive, so the
weighted average of the funds' SRIs is not the SRI the portfolio would have. It is used
only as a rough indicator and presented as such. # TODO-VERIFY: a sounder measure would
compute the portfolio's volatility from return series, which the demo dataset does not
have.
"""

from collections.abc import Mapping
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from asesor_core.portfolio.data import FundDataProvider
from asesor_core.portfolio.metrics import validate_weights
from asesor_core.portfolio.rules import PortfolioRuleId, PortfolioRules
from asesor_core.suitability.fit import (
    FitAssessment,
    FitOutcome,
    FitRules,
    FitStage,
    assess_fit,
)
from asesor_core.suitability.products import ClientType
from asesor_core.suitability.profile import AssessmentStatus, SuitabilityAssessment


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class PortfolioFitOutcome(StrEnum):
    SUITABLE = "suitable"
    SUITABLE_WITH_DIVERSIFICATION = "suitable_with_diversification"
    SUITABLE_IF_PREFERENCES_ADAPTED = "suitable_if_preferences_adapted"
    NOT_SUITABLE = "not_suitable"
    PENDING_CLARIFICATION = "pending_clarification"


class PortfolioCheck(_Frozen):
    rule_id: PortfolioRuleId
    passed: bool
    params: dict[str, Decimal | int | str] = Field(default_factory=dict)


class FundFit(_Frozen):
    isin: str
    weight_pct: Decimal
    fit: FitAssessment
    justifiable: bool = Field(
        description="Outside its target market only for reasons diversification can justify"
    )

    @property
    def outside_target_market(self) -> bool:
        return self.fit.outcome is FitOutcome.NOT_SUITABLE

    @property
    def preferences_unmet(self) -> bool:
        return any(c.stage is FitStage.SUSTAINABILITY for c in self.fit.failed_checks)


class PortfolioFit(_Frozen):
    outcome: PortfolioFitOutcome
    funds: tuple[FundFit, ...]
    checks: tuple[PortfolioCheck, ...]
    indicative_sri: Decimal
    max_sri: int
    outside_target_market_pct: Decimal
    preferences_unmet_pct: Decimal
    rules_version: str

    @property
    def failed_checks(self) -> tuple[PortfolioCheck, ...]:
        return tuple(check for check in self.checks if not check.passed)


def indicative_sri(weights: Mapping[str, Decimal], provider: FundDataProvider) -> Decimal:
    """Weighted average of the funds' SRIs: a rough indicator, not the portfolio's SRI."""
    validate_weights(weights)
    total = sum(weights.values(), Decimal(0))
    return (
        sum((weight * provider.get_fund(isin).sri for isin, weight in weights.items()), Decimal(0))
        / total
    )


def risk_check(
    weights: Mapping[str, Decimal],
    provider: FundDataProvider,
    fit_rules: FitRules,
    profile_level: int,
) -> PortfolioCheck:
    """PF-RISK on its own: usable with just a profile level, before a full assessment."""
    risk = indicative_sri(weights, provider)
    max_sri = fit_rules.max_sri_by_profile[profile_level]
    return PortfolioCheck(
        rule_id=PortfolioRuleId.RISK,
        passed=risk <= max_sri,
        params={"indicative_sri": risk, "max_sri": max_sri},
    )


def assess_portfolio_fit(
    assessment: SuitabilityAssessment,
    weights: Mapping[str, Decimal],
    provider: FundDataProvider,
    fit_rules: FitRules,
    rules: PortfolioRules,
    client_type: ClientType = ClientType.RETAIL,
) -> PortfolioFit:
    """Whether the portfolio fits the client, with each fund's fit and the portfolio checks."""
    validate_weights(weights)
    justifiable_rules = set(rules.diversification.justifiable_rules)

    funds: list[FundFit] = []
    for isin, weight in weights.items():
        fit = assess_fit(assessment, provider.get_fund(isin), fit_rules, client_type)
        failed = {c.rule_id for c in fit.failed_checks if c.stage is not FitStage.SUSTAINABILITY}
        funds.append(
            FundFit(
                isin=isin,
                weight_pct=weight,
                fit=fit,
                justifiable=fit.outcome is FitOutcome.NOT_SUITABLE and failed <= justifiable_rules,
            )
        )

    unjustifiable = [f.isin for f in funds if f.outside_target_market and not f.justifiable]
    outside_pct = sum((f.weight_pct for f in funds if f.outside_target_market), Decimal(0))
    unmet_pct = sum((f.weight_pct for f in funds if f.preferences_unmet), Decimal(0))
    max_outside = rules.diversification.max_outside_target_market_pct
    risk = risk_check(weights, provider, fit_rules, assessment.profile.level)

    checks = (
        PortfolioCheck(
            rule_id=PortfolioRuleId.DIVERSIFICATION,
            passed=not unjustifiable,
            params={"funds_isins": ",".join(unjustifiable)},
        ),
        PortfolioCheck(
            rule_id=PortfolioRuleId.DIVERSIFICATION_MAX,
            passed=outside_pct <= max_outside,
            params={"outside_pct": outside_pct, "max_pct": max_outside},
        ),
        risk,
    )

    if assessment.status is not AssessmentStatus.COMPLETE:
        outcome = PortfolioFitOutcome.PENDING_CLARIFICATION
    elif not all(check.passed for check in checks):
        outcome = PortfolioFitOutcome.NOT_SUITABLE
    elif outside_pct > 0:
        outcome = PortfolioFitOutcome.SUITABLE_WITH_DIVERSIFICATION
    elif unmet_pct > 0:
        outcome = PortfolioFitOutcome.SUITABLE_IF_PREFERENCES_ADAPTED
    else:
        outcome = PortfolioFitOutcome.SUITABLE

    return PortfolioFit(
        outcome=outcome,
        funds=tuple(funds),
        checks=checks,
        indicative_sri=Decimal(risk.params["indicative_sri"]),
        max_sri=int(risk.params["max_sri"]),
        outside_target_market_pct=outside_pct,
        preferences_unmet_pct=unmet_pct,
        rules_version=rules.version,
    )
