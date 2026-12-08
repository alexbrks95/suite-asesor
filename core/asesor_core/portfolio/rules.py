"""Portfolio analysis rules and assumptions (`config/portfolio_v1.yaml`).

Results carry rule ids and parameters, never sentences: `portfolio_message` turns them into
text in the chosen language when they are shown.
"""

from collections.abc import Mapping
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from asesor_core.common.config import ConfigError, load_versioned_yaml
from asesor_core.common.i18n import (
    Language,
    LocalizedText,
    format_number,
    format_percent,
    translate,
)
from asesor_core.common.paths import CONFIG_DIR
from asesor_core.portfolio.data import FundCategory, FundDataProvider
from asesor_core.suitability.fit import RuleId

PORTFOLIO_RULES_PATH = CONFIG_DIR / "portfolio_v1.yaml"

# Failures a portfolio approach may justify. Client type and knowledge (TM-TYPE, TM-KNW and
# POL-CPX, which depends on knowledge) never can (ESMA35-43-3448, para. 64).
JUSTIFIABLE_RULES = frozenset(
    {RuleId.CAPACITY, RuleId.TOLERANCE, RuleId.OBJECTIVE, RuleId.HORIZON, RuleId.MAX_SRI}
)


class PortfolioStage(StrEnum):
    PORTFOLIO_FIT = "portfolio_fit"
    ALERT = "alert"


class PortfolioRuleId(StrEnum):
    """Every rule the code applies. The YAML must define exactly these."""

    DIVERSIFICATION = "PF-DIV"
    DIVERSIFICATION_MAX = "PF-DIV-MAX"
    RISK = "PF-RISK"
    SAME_INDEX = "ALR-IDX"
    CORRELATION = "ALR-CORR"
    HOLDING = "ALR-HLD"
    REGION = "ALR-REG"
    SECTOR = "ALR-SEC"
    CONCENTRATION = "ALR-CONC"
    TER = "ALR-TER"


_STAGE_PREFIX = {PortfolioStage.PORTFOLIO_FIT: "PF-", PortfolioStage.ALERT: "ALR-"}


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class FeeAssumptions(_Frozen):
    gross_return_pct: Decimal = Field(ge=-50, le=50)
    horizons_years: tuple[int, ...] = Field(min_length=1)

    @field_validator("horizons_years")
    @classmethod
    def _increasing(cls, years: tuple[int, ...]) -> tuple[int, ...]:
        if list(years) != sorted(set(years)) or not all(1 <= year <= 60 for year in years):
            raise ValueError("horizons_years must be increasing and within 1..60")
        return years


class Diversification(_Frozen):
    justifiable_rules: tuple[RuleId, ...]
    max_outside_target_market_pct: Decimal = Field(ge=0, le=100)

    @field_validator("justifiable_rules")
    @classmethod
    def _only_justifiable(cls, rules: tuple[RuleId, ...]) -> tuple[RuleId, ...]:
        not_allowed = sorted(set(rules) - JUSTIFIABLE_RULES)
        if not_allowed:
            raise ValueError(f"Diversification cannot justify failing {not_allowed}")
        return rules


class CostReference(_Frozen):
    """Reference ongoing charges for each fund category (an internal policy, not a law)."""

    ter_by_category_pct: dict[FundCategory, Decimal]

    @field_validator("ter_by_category_pct")
    @classmethod
    def _every_category(cls, refs: dict[FundCategory, Decimal]) -> dict[FundCategory, Decimal]:
        missing = sorted(set(FundCategory) - set(refs))
        if missing:
            raise ValueError(f"ter_by_category_pct has no reference for {missing}")
        if any(not 0 <= ter <= 10 for ter in refs.values()):
            raise ValueError("ter_by_category_pct values must be within 0..10")
        return refs


class AnalysisWindow(_Frozen):
    default_months: int = Field(ge=12, le=120)


class RiskClassConfig(_Frozen):
    """PRIIPs market risk classes 1 to 7: VEV bands, the history they need and the
    holding period of a portfolio (see `asesor_core.portfolio.priips`)."""

    months: int = Field(ge=12, le=120)
    min_months: int = Field(ge=12, le=120)
    volatility_bands_pct: tuple[Decimal, ...] = Field(min_length=6, max_length=6)
    monthly_data_class_increase: int = Field(
        ge=0, le=2, description="Extra classes when only monthly prices are available"
    )
    min_holding_years: Decimal = Field(
        gt=0, le=30, description="Floor of the portfolio's recommended holding period"
    )

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.min_months > self.months:
            raise ValueError("min_months cannot exceed months")
        bands = list(self.volatility_bands_pct)
        if bands != sorted(set(bands)) or bands[0] <= 0:
            raise ValueError("volatility_bands_pct must be positive and increasing")
        return self


class AlertThresholds(_Frozen):
    correlation: Decimal = Field(gt=0, le=1)
    holding_pct: Decimal = Field(gt=0, le=100)
    region_pct: Decimal = Field(gt=0, le=100)
    sector_pct: Decimal = Field(gt=0, le=100)
    fund_weight_pct: Decimal = Field(gt=0, le=100)


class PortfolioRule(_Frozen):
    id: PortfolioRuleId
    stage: PortfolioStage
    source: str = Field(min_length=1)
    description: LocalizedText
    message: LocalizedText


class PortfolioRules(_Frozen):
    version: str
    fee_projection: FeeAssumptions
    cost_reference: CostReference
    diversification: Diversification
    analysis: AnalysisWindow
    risk_class: RiskClassConfig
    alert_thresholds: AlertThresholds
    rules: tuple[PortfolioRule, ...]

    @model_validator(mode="after")
    def _check(self) -> Self:
        ids = [rule.id for rule in self.rules]
        if sorted(ids) != sorted(PortfolioRuleId):
            raise ValueError("the rules must define every PortfolioRuleId exactly once")
        for rule in self.rules:
            if not rule.id.startswith(_STAGE_PREFIX[rule.stage]):
                raise ValueError(f"{rule.id}: stage {rule.stage} does not match its prefix")
        return self

    def rule(self, rule_id: str) -> PortfolioRule:
        for rule in self.rules:
            if rule.id == rule_id:
                return rule
        raise KeyError(f"unknown portfolio rule {rule_id!r}")

    def rule_ids(self) -> tuple[str, ...]:
        return tuple(rule.id.value for rule in self.rules)


def load_portfolio_rules(path: Path = PORTFOLIO_RULES_PATH) -> PortfolioRules:
    """Load and validate the portfolio rules from their versioned YAML file."""
    config = load_versioned_yaml(path)
    try:
        return PortfolioRules.model_validate({"version": config.version, **config.content})
    except ValueError as error:
        raise ConfigError(f"Invalid portfolio rules in {path}:\n{error}") from error


Params = Mapping[str, Decimal | int | str]


class RuleResult(Protocol):
    """A portfolio check or an alert: a rule id and the values behind it."""

    @property
    def rule_id(self) -> PortfolioRuleId: ...

    @property
    def params(self) -> Params: ...


def portfolio_message(
    result: RuleResult, rules: PortfolioRules, provider: FundDataProvider, lang: Language
) -> str:
    """User-facing text for a check or an alert, in `lang`.

    `*_pct` values become percentages (with two decimal places for ongoing charges, as
    elsewhere), `correlation` a number with two decimal places, `holding_years` one with
    one decimal place, `*_isin` and `*_isins` values
    fund names, `region` and `sector` translated labels, and `basis` (how the risk class was
    found) a translated phrase that can use the other values. Other values are shown as
    they are.
    """
    pct_decimals = 2 if result.rule_id is PortfolioRuleId.TER else 1
    params: dict[str, object] = {}
    for name, value in result.params.items():
        if name == "basis":
            continue
        if name.endswith("_isins") and isinstance(value, str):
            params[name] = ", ".join(
                provider.get_fund(isin).name.get(lang) for isin in value.split(",") if isin
            )
        elif name.endswith("_isin") and isinstance(value, str):
            params[name] = provider.get_fund(value).name.get(lang)
        elif name in ("region", "sector"):
            params[name] = translate(f"portfolio.{name}.{value}", lang)
        elif name.endswith("_pct") and isinstance(value, Decimal):
            params[name] = format_percent(value, lang, decimals=pct_decimals)
        elif name == "correlation" and isinstance(value, Decimal):
            params[name] = format_number(value, lang, decimals=2)
        elif name == "holding_years" and isinstance(value, Decimal):
            params[name] = format_number(value, lang, decimals=1)
        else:
            params[name] = value
    if "basis" in result.params:
        params["basis"] = translate(
            f"portfolio.risk_basis.{result.params['basis']}", lang, **params
        )
    return rules.rule(result.rule_id).message.get(lang).format(**params)
