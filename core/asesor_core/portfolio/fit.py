"""Fit of a whole portfolio with the client: fund by fund and as a portfolio.

Each fund goes through the product fit rules (`assess_fit`). The portfolio is then judged
with a portfolio approach (ESMA35-43-3448, para. 62): a fund outside its positive target
market can be held for diversification if the portfolio as a whole is suitable. Here that
means three checks (`config/portfolio_v1.yaml`):

- PF-DIV: every fund outside its target market is outside only for reasons a portfolio
  approach can justify; client type and knowledge never qualify (para. 64).
- PF-DIV-MAX: those funds together stay within the share of the portfolio the firm allows.
- PF-RISK: the portfolio's indicative risk class stays within the firm's maximum SRI for
  the client's profile.

**The indicative risk class is an approximation.** The PRIIPs summary risk indicator (SRI)
of a product combines a market risk class, set by bands of VaR-equivalent volatility, with
a credit risk class (Delegated Regulation (EU) 2017/653, Annex II). The SRI is not additive,
so the funds' SRIs cannot be averaged. Instead, the portfolio's history (its current
weights, rebalanced monthly) gives an annualised volatility, and the class is the band that
holds it: over 5 years when the history has them, otherwise over every month available if
there are at least 3 years. With less history, the class falls back to the highest SRI
among the funds, and says so. # TODO-VERIFY: plain historical volatility only approximates
the PRIIPs VaR-equivalent volatility, and credit risk is left out (see the YAML).
"""

from bisect import bisect_right
from collections.abc import Mapping, Sequence
from decimal import Decimal
from enum import StrEnum
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field

from asesor_core.portfolio.history import portfolio_history
from asesor_core.portfolio.metrics import validate_weights
from asesor_core.portfolio.performance import volatility
from asesor_core.portfolio.rules import PortfolioRuleId, PortfolioRules, RiskClassConfig
from asesor_core.suitability.fit import (
    FitAssessment,
    FitOutcome,
    FitRules,
    FitStage,
    assess_fit,
)
from asesor_core.suitability.products import ClientType
from asesor_core.suitability.profile import AssessmentStatus, SuitabilityAssessment

if TYPE_CHECKING:
    from asesor_core.portfolio.data import FundHistoryProvider


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class PortfolioFitOutcome(StrEnum):
    SUITABLE = "suitable"
    SUITABLE_WITH_DIVERSIFICATION = "suitable_with_diversification"
    SUITABLE_IF_PREFERENCES_ADAPTED = "suitable_if_preferences_adapted"
    NOT_SUITABLE = "not_suitable"
    PENDING_CLARIFICATION = "pending_clarification"


class RiskBasis(StrEnum):
    VOLATILITY = "volatility"
    MAX_FUND_SRI = "max_fund_sri"


class IndicativeRisk(_Frozen):
    """The portfolio's indicative risk class (1-7) and how it was found."""

    risk_class: int = Field(ge=1, le=7)
    basis: RiskBasis
    volatility_pct: Decimal | None = None  # annualised, 0-100
    months: int | None = None  # months of returns behind the volatility
    short_history: bool = False  # fewer months than the configured window
    min_months: int

    def params(self) -> dict[str, Decimal | int | str]:
        """The values a rule message needs to say what the class is based on."""
        params: dict[str, Decimal | int | str] = {
            "risk_class": self.risk_class,
            "basis": self.basis.value,
        }
        if self.volatility_pct is not None and self.months is not None:
            params |= {"volatility_pct": self.volatility_pct, "months": self.months}
        else:
            params["min_months"] = self.min_months
        return params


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
    risk: IndicativeRisk
    max_sri: int
    outside_target_market_pct: Decimal
    preferences_unmet_pct: Decimal
    rules_version: str

    @property
    def failed_checks(self) -> tuple[PortfolioCheck, ...]:
        return tuple(check for check in self.checks if not check.passed)


def volatility_risk_class(volatility_pct: Decimal, bands_pct: Sequence[Decimal]) -> int:
    """Class 1 below the first band limit, class 7 from the last one; a limit opens a class."""
    return bisect_right(list(bands_pct), volatility_pct) + 1


def indicative_risk(
    weights: Mapping[str, Decimal], provider: "FundHistoryProvider", config: RiskClassConfig
) -> IndicativeRisk:
    """The risk class of the portfolio's volatility, or the funds' highest SRI without history."""
    validate_weights(weights)
    history = portfolio_history(weights, provider)
    available = len(history.values) - 1
    if available < config.min_months:
        return IndicativeRisk(
            risk_class=max(provider.get_fund(isin).sri for isin in weights),
            basis=RiskBasis.MAX_FUND_SRI,
            short_history=True,
            min_months=config.min_months,
        )
    months = min(available, config.months)
    annual = volatility(history, months)
    assert annual is not None  # the history covers `months`
    volatility_pct = Decimal(str(annual * 100))
    return IndicativeRisk(
        risk_class=volatility_risk_class(volatility_pct, config.volatility_bands_pct),
        basis=RiskBasis.VOLATILITY,
        volatility_pct=volatility_pct,
        months=months,
        short_history=months < config.months,
        min_months=config.min_months,
    )


def _risk_check(risk: IndicativeRisk, max_sri: int) -> PortfolioCheck:
    return PortfolioCheck(
        rule_id=PortfolioRuleId.RISK,
        passed=risk.risk_class <= max_sri,
        params=risk.params() | {"max_sri": max_sri},
    )


def risk_check(
    weights: Mapping[str, Decimal],
    provider: "FundHistoryProvider",
    fit_rules: FitRules,
    rules: PortfolioRules,
    profile_level: int,
) -> PortfolioCheck:
    """PF-RISK on its own: usable with just a profile level, before a full assessment."""
    risk = indicative_risk(weights, provider, rules.risk_class)
    return _risk_check(risk, fit_rules.max_sri_by_profile[profile_level])


def assess_portfolio_fit(
    assessment: SuitabilityAssessment,
    weights: Mapping[str, Decimal],
    provider: "FundHistoryProvider",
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
    risk = indicative_risk(weights, provider, rules.risk_class)
    max_sri = fit_rules.max_sri_by_profile[assessment.profile.level]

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
        _risk_check(risk, max_sri),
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
        risk=risk,
        max_sri=max_sri,
        outside_target_market_pct=outside_pct,
        preferences_unmet_pct=unmet_pct,
        rules_version=rules.version,
    )
