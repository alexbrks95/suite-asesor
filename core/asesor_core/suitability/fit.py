"""Fit of a product with a client's suitability assessment.

`assess_fit` runs every check of `config/product_fit_v1.yaml` and returns a traceable
result: each check carries the id of its rule and the values it compared. It never
produces sentences; `fit_message` turns a failed check into text in the chosen language.

Outcomes:
- `pending_clarification`: the assessment has unresolved inconsistencies (FIT-PEND).
- `not_suitable`: a target market (TM-*) or firm policy (POL-*) check fails.
- `suitable_if_preferences_adapted`: only sustainability checks (SUS-*) fail. Under
  ESMA35-43-3172, para. 82, the product may only be recommended if the client adapts their
  sustainability preferences for this recommendation, and that must be documented.
- `suitable`: every check passes.
"""

from enum import StrEnum
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from asesor_core.common.config import ConfigError, load_versioned_yaml
from asesor_core.common.i18n import Language, LocalizedText, format_years, translate
from asesor_core.common.paths import CONFIG_DIR
from asesor_core.suitability.products import ClientType, Product, ReturnProfile
from asesor_core.suitability.profile import AssessmentStatus, SuitabilityAssessment

FIT_RULES_PATH = CONFIG_DIR / "product_fit_v1.yaml"

PROFILE_LEVELS = tuple(range(1, 6))


class FitStage(StrEnum):
    CLARIFICATION = "clarification"
    TARGET_MARKET = "target_market"
    FIRM_POLICY = "firm_policy"
    SUSTAINABILITY = "sustainability"


class RuleId(StrEnum):
    """Every rule the code applies. The YAML must define exactly these."""

    PENDING = "FIT-PEND"
    CLIENT_TYPE = "TM-TYPE"
    KNOWLEDGE = "TM-KNW"
    CAPACITY = "TM-CAP"
    TOLERANCE = "TM-TOL"
    OBJECTIVE = "TM-OBJ"
    HORIZON = "TM-HOR"
    MAX_SRI = "POL-SRI"
    COMPLEX = "POL-CPX"
    TAXONOMY = "SUS-TAX"
    SFDR = "SUS-SFDR"
    PAI_ENVIRONMENT = "SUS-PAI-ENV"
    PAI_SOCIAL = "SUS-PAI-SOC"


_STAGE_PREFIX = {
    FitStage.CLARIFICATION: "FIT-",
    FitStage.TARGET_MARKET: "TM-",
    FitStage.FIRM_POLICY: "POL-",
    FitStage.SUSTAINABILITY: "SUS-",
}


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class FitRule(_Frozen):
    id: RuleId
    stage: FitStage
    source: str = Field(min_length=1)
    description: LocalizedText
    message: LocalizedText


class FitRules(_Frozen):
    version: str
    horizon_min_years: dict[int, int]
    objective_return_profiles: dict[str, tuple[ReturnProfile, ...]]
    max_sri_by_profile: dict[int, int]
    rules: tuple[FitRule, ...]

    @model_validator(mode="after")
    def _check(self) -> Self:
        if not self.objective_return_profiles or not all(self.objective_return_profiles.values()):
            raise ValueError("objective_return_profiles must map every objective to a profile")

        for name, table, low, high in (
            ("horizon_min_years", self.horizon_min_years, 0, 50),
            ("max_sri_by_profile", self.max_sri_by_profile, 1, 7),
        ):
            if tuple(sorted(table)) != PROFILE_LEVELS:
                raise ValueError(f"{name} must have exactly the levels 1..5")
            values = [table[level] for level in PROFILE_LEVELS]
            if values != sorted(values) or not all(low <= v <= high for v in values):
                raise ValueError(f"{name} values must be non-decreasing within {low}..{high}")

        ids = [rule.id for rule in self.rules]
        if sorted(ids) != sorted(RuleId):
            raise ValueError("the rules must define every RuleId exactly once")
        for rule in self.rules:
            if not rule.id.startswith(_STAGE_PREFIX[rule.stage]):
                raise ValueError(f"{rule.id}: stage {rule.stage} does not match its prefix")
        return self

    def rule(self, rule_id: str) -> FitRule:
        for rule in self.rules:
            if rule.id == rule_id:
                return rule
        raise KeyError(f"unknown fit rule {rule_id!r}")

    def rule_ids(self) -> tuple[str, ...]:
        return tuple(rule.id.value for rule in self.rules)


def load_fit_rules(path: Path = FIT_RULES_PATH) -> FitRules:
    """Load and validate the product fit rules from their versioned YAML file."""
    config = load_versioned_yaml(path)
    try:
        return FitRules.model_validate({"version": config.version, **config.content})
    except ValueError as error:
        raise ConfigError(f"Invalid product fit rules in {path}:\n{error}") from error


class FitOutcome(StrEnum):
    SUITABLE = "suitable"
    SUITABLE_IF_PREFERENCES_ADAPTED = "suitable_if_preferences_adapted"
    NOT_SUITABLE = "not_suitable"
    PENDING_CLARIFICATION = "pending_clarification"


class FitCheck(_Frozen):
    rule_id: RuleId
    passed: bool
    params: dict[str, int | str] = Field(default_factory=dict)

    @property
    def stage(self) -> FitStage:
        return next(s for s, prefix in _STAGE_PREFIX.items() if self.rule_id.startswith(prefix))


class FitAssessment(_Frozen):
    isin: str
    outcome: FitOutcome
    checks: tuple[FitCheck, ...]
    questionnaire_version: str
    rules_version: str

    @property
    def failed_checks(self) -> tuple[FitCheck, ...]:
        return tuple(check for check in self.checks if not check.passed)


def _sustainability_checks(assessment: SuitabilityAssessment, product: Product) -> list[FitCheck]:
    """Checks for the preferences the client set; none if they are sustainability-neutral."""
    preferences = assessment.profile.sustainability
    if not preferences.has_preferences:  # ESMA35-43-3172, para. 85
        return []
    checks: list[FitCheck] = []
    for rule_id, client_pct, product_pct in (
        (RuleId.TAXONOMY, preferences.min_taxonomy_pct, product.taxonomy_pct),
        (RuleId.SFDR, preferences.min_sustainable_pct, product.sustainable_pct),
    ):
        if client_pct > 0:
            checks.append(
                FitCheck(
                    rule_id=rule_id,
                    passed=product_pct >= client_pct,
                    params={"client_pct": client_pct, "product_pct": product_pct},
                )
            )
    if preferences.pai_environment:
        checks.append(FitCheck(rule_id=RuleId.PAI_ENVIRONMENT, passed=product.pai_environment))
    if preferences.pai_social:
        checks.append(FitCheck(rule_id=RuleId.PAI_SOCIAL, passed=product.pai_social))
    return checks


def assess_fit(
    assessment: SuitabilityAssessment,
    product: Product,
    rules: FitRules,
    client_type: ClientType = ClientType.RETAIL,
) -> FitAssessment:
    """Whether `product` fits the client, with every check and the rule behind it."""
    profile = assessment.profile
    market = product.target_market
    client_years = rules.horizon_min_years[profile.horizon_level]
    max_sri = rules.max_sri_by_profile[profile.level]
    try:
        sought = rules.objective_return_profiles[profile.objective]
    except KeyError as error:
        raise ValueError(f"No return profiles for objective {profile.objective!r}") from error

    def level_check(rule_id: RuleId, client_level: int, required_level: int) -> FitCheck:
        return FitCheck(
            rule_id=rule_id,
            passed=client_level >= required_level,
            params={"client_level": client_level, "required_level": required_level},
        )

    checks = [
        FitCheck(
            rule_id=RuleId.PENDING,
            passed=assessment.status is AssessmentStatus.COMPLETE,
            params={"rules": ", ".join(i.rule_id for i in assessment.inconsistencies)},
        ),
        FitCheck(rule_id=RuleId.CLIENT_TYPE, passed=client_type in market.client_types),
        level_check(RuleId.KNOWLEDGE, profile.knowledge_level, market.min_knowledge_level),
        level_check(RuleId.CAPACITY, profile.capacity_level, market.min_capacity_level),
        level_check(RuleId.TOLERANCE, profile.tolerance_level, market.min_risk_tolerance_level),
        FitCheck(
            rule_id=RuleId.OBJECTIVE,
            passed=bool(set(sought) & set(market.return_profiles)),
            params={
                "client_profiles": ",".join(sought),
                "product_profiles": ",".join(market.return_profiles),
            },
        ),
        FitCheck(
            rule_id=RuleId.HORIZON,
            passed=client_years >= product.recommended_holding_years,
            params={
                "client_years": client_years,
                "product_years": product.recommended_holding_years,
            },
        ),
        FitCheck(
            rule_id=RuleId.MAX_SRI,
            passed=product.sri <= max_sri,
            params={"sri": product.sri, "max_sri": max_sri},
        ),
        FitCheck(
            rule_id=RuleId.COMPLEX,
            passed=not product.complex or profile.complex_products_allowed,
        ),
        *_sustainability_checks(assessment, product),
    ]

    failed_stages = {check.stage for check in checks if not check.passed}
    if FitStage.CLARIFICATION in failed_stages:
        outcome = FitOutcome.PENDING_CLARIFICATION
    elif failed_stages & {FitStage.TARGET_MARKET, FitStage.FIRM_POLICY}:
        outcome = FitOutcome.NOT_SUITABLE
    elif FitStage.SUSTAINABILITY in failed_stages:
        outcome = FitOutcome.SUITABLE_IF_PREFERENCES_ADAPTED
    else:
        outcome = FitOutcome.SUITABLE

    return FitAssessment(
        isin=product.isin,
        outcome=outcome,
        checks=tuple(checks),
        questionnaire_version=profile.questionnaire_version,
        rules_version=rules.version,
    )


def fit_message(check: FitCheck, rules: FitRules, lang: Language) -> str:
    """User-facing reason for a failed check, in `lang`.

    Besides the check's own parameters, every `<name>_years` value is offered as
    `<name>_period` in words ("1 año", "menos de 1 año"), so messages never read "1 años",
    and every `<name>_profiles` value (comma-separated return profile ids) is replaced by
    its translated labels.
    """
    params: dict[str, object] = dict(check.params)
    for name, value in check.params.items():
        if name.endswith("_years") and isinstance(value, int):
            params[name.removesuffix("_years") + "_period"] = format_years(value, lang)
        elif name.endswith("_profiles") and isinstance(value, str):
            params[name] = ", ".join(
                translate(f"suitability.return_profile.{profile}", lang)
                for profile in value.split(",")
            )
    return rules.rule(check.rule_id).message.get(lang).format(**params)
