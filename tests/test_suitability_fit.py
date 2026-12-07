"""Tests for the fit of a product with a client's suitability assessment."""

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from asesor_core.common.clients import load_clients
from asesor_core.common.config import ConfigError, load_versioned_yaml
from asesor_core.common.i18n import Language, translate
from asesor_core.common.paths import PROJECT_ROOT
from asesor_core.suitability.fit import (
    FIT_RULES_PATH,
    FitOutcome,
    FitRules,
    FitStage,
    RuleId,
    assess_fit,
    fit_message,
    load_fit_rules,
)
from asesor_core.suitability.products import ClientType, Product, load_products
from asesor_core.suitability.profile import Answers, SuitabilityAssessment, assess_suitability
from asesor_core.suitability.questionnaire import load_questionnaire

QUESTIONNAIRE = load_questionnaire()
RULES = load_fit_rules()
PRODUCTS = {product.isin: product for product in load_products()}
CLIENT_ANSWERS = [client.suitability_answers or {} for client in load_clients()]

# Client 2: profile 3; knowledge 2, capacity 4, tolerance 3, horizon 5 (10+ years);
# objective retirement; wants >= 10% SFDR sustainable investments and climate PAI.
BALANCED = CLIENT_ANSWERS[1]

# A product that fits client 2 exactly at every limit.
BASE_PRODUCT = Product.model_validate(
    {
        "isin": "ZZPRD0000013",
        "name": {"es": "Producto de prueba", "en": "Test product"},
        "product_type": "mixed_fund",
        "sri": 4,
        "complex": False,
        "recommended_holding_years": 10,
        "sfdr_article": 8,
        "taxonomy_pct": 0,
        "sustainable_pct": 10,
        "pai_environment": True,
        "pai_social": False,
        "target_market": {
            "client_types": ["retail"],
            "min_knowledge_level": 2,
            "min_capacity_level": 4,
            "min_risk_tolerance_level": 3,
            "return_profiles": ["growth"],
        },
    }
)


def assessment(**changes: str) -> SuitabilityAssessment:
    return assess_suitability(
        Answers(questionnaire_version="1", choices={**BALANCED, **changes}), QUESTIONNAIRE
    )


def product(**changes: Any) -> Product:
    data = BASE_PRODUCT.model_dump()
    data["target_market"].update(changes.pop("target_market", {}))
    return Product.model_validate({**data, **changes})


def failed_ids(result) -> list[str]:
    return [check.rule_id for check in result.failed_checks]


# --- Configuration ---------------------------------------------------------------------


def test_rules_load() -> None:
    assert RULES.version == "1"
    assert set(RULES.rule_ids()) == {rule_id.value for rule_id in RuleId}


def test_every_rule_has_a_source_and_bilingual_texts() -> None:
    for rule in RULES.rules:
        assert rule.source.strip()
        for text in (rule.description, rule.message):
            assert text.es and text.en


def test_messages_have_the_same_placeholders_in_both_languages() -> None:
    def placeholders(text: str) -> set[str]:
        return set(re.findall(r"\{(\w+)\}", text))

    for rule in RULES.rules:
        assert placeholders(rule.message.es) == placeholders(rule.message.en), rule.id


def test_every_fit_rule_is_in_the_regulatory_matrix() -> None:
    matrix = (PROJECT_ROOT / "docs" / "regulatory_matrix.md").read_text(encoding="utf-8")

    missing = [rule_id for rule_id in RULES.rule_ids() if f"| {rule_id} |" not in matrix]
    assert missing == [], f"add these rules to docs/regulatory_matrix.md: {missing}"


@pytest.fixture
def raw() -> dict[str, Any]:
    config = load_versioned_yaml(FIT_RULES_PATH)
    return {"version": config.version, **yaml.safe_load(yaml.safe_dump(config.content))}


def test_missing_rule(raw: dict[str, Any]) -> None:
    raw["rules"] = raw["rules"][1:]

    with pytest.raises(ValidationError, match="every RuleId"):
        FitRules.model_validate(raw)


def test_stage_must_match_prefix(raw: dict[str, Any]) -> None:
    raw["rules"][1]["stage"] = "sustainability"

    with pytest.raises(ValidationError, match="does not match its prefix"):
        FitRules.model_validate(raw)


@pytest.mark.parametrize("table", ["horizon_min_years", "max_sri_by_profile"])
def test_tables_need_every_level(raw: dict[str, Any], table: str) -> None:
    del raw[table][5]

    with pytest.raises(ValidationError, match=re.escape("levels 1..5")):
        FitRules.model_validate(raw)


def test_tables_must_not_decrease(raw: dict[str, Any]) -> None:
    raw["max_sri_by_profile"][5] = 1

    with pytest.raises(ValidationError, match="non-decreasing"):
        FitRules.model_validate(raw)


def test_sri_table_within_the_priips_scale(raw: dict[str, Any]) -> None:
    raw["max_sri_by_profile"][5] = 8

    with pytest.raises(ValidationError, match=re.escape("1..7")):
        FitRules.model_validate(raw)


def test_load_invalid_rules_file(tmp_path: Path, raw: dict[str, Any]) -> None:
    config = load_versioned_yaml(FIT_RULES_PATH)
    raw["rules"] = []
    document = {
        "version": config.version,
        "validity": {"valid_from": config.validity.valid_from},
        "source": list(config.source),
        "last_reviewed": config.last_reviewed,
        **{key: value for key, value in raw.items() if key != "version"},
    }
    path = tmp_path / "fit.yaml"
    path.write_text(yaml.safe_dump(document, allow_unicode=True), encoding="utf-8")

    with pytest.raises(ConfigError, match="Invalid product fit rules"):
        load_fit_rules(path)


def test_unknown_rule_lookup() -> None:
    with pytest.raises(KeyError):
        RULES.rule("NOPE")


def test_outcome_and_stage_labels_exist() -> None:
    for lang in Language:
        for outcome in FitOutcome:
            assert translate(f"suitability.fit.outcome.{outcome.value}", lang)
        for stage in FitStage:
            assert translate(f"suitability.fit.stage.{stage.value}", lang)


# --- Base case ---------------------------------------------------------------------------


def test_base_product_is_suitable() -> None:
    result = assess_fit(assessment(), BASE_PRODUCT, RULES)

    assert result.outcome is FitOutcome.SUITABLE
    assert result.failed_checks == ()
    assert result.isin == BASE_PRODUCT.isin
    assert (result.questionnaire_version, result.rules_version) == ("1", "1")
    assert [check.rule_id for check in result.checks] == [
        "FIT-PEND",
        "TM-TYPE",
        "TM-KNW",
        "TM-CAP",
        "TM-TOL",
        "TM-OBJ",
        "TM-HOR",
        "POL-SRI",
        "POL-CPX",
        "SUS-SFDR",
        "SUS-PAI-ENV",
    ]


# --- One case per target market dimension -------------------------------------------------


@pytest.mark.parametrize("client_type", [ClientType.PROFESSIONAL, ClientType.ELIGIBLE_COUNTERPARTY])
def test_tm_type(client_type: ClientType) -> None:
    result = assess_fit(assessment(), BASE_PRODUCT, RULES, client_type=client_type)

    assert result.outcome is FitOutcome.NOT_SUITABLE
    assert failed_ids(result) == ["TM-TYPE"]


@pytest.mark.parametrize(
    ("rule_id", "market", "params"),
    [
        ("TM-KNW", {"min_knowledge_level": 3}, {"client_level": 2, "required_level": 3}),
        ("TM-CAP", {"min_capacity_level": 5}, {"client_level": 4, "required_level": 5}),
        ("TM-TOL", {"min_risk_tolerance_level": 4}, {"client_level": 3, "required_level": 4}),
        (
            "TM-OBJ",
            {"return_profiles": ("speculation",)},
            {"client_profiles": "preservation,income,growth", "product_profiles": "speculation"},
        ),
    ],
)
def test_target_market_dimension_fails_one_level_above(
    rule_id: str, market: dict[str, Any], params: dict[str, int]
) -> None:
    result = assess_fit(assessment(), product(target_market=market), RULES)

    assert result.outcome is FitOutcome.NOT_SUITABLE
    assert failed_ids(result) == [rule_id]
    assert result.failed_checks[0].params == params


@pytest.mark.parametrize(
    ("horizon", "product_years", "fits"),
    [
        ("over_10", 10, True),  # exactly at the limit
        ("over_10", 11, False),
        ("from_5_to_10", 5, True),  # exactly at the limit
        ("from_5_to_10", 6, False),
        ("under_1", 0, True),
        ("under_1", 1, False),
    ],
)
def test_tm_hor_at_the_limit(horizon: str, product_years: int, fits: bool) -> None:
    result = assess_fit(
        assessment(h_horizon=horizon), product(recommended_holding_years=product_years), RULES
    )

    horizon_check = next(c for c in result.checks if c.rule_id == "TM-HOR")
    assert horizon_check.passed is fits
    assert horizon_check.params["product_years"] == product_years


def test_tm_hor_message_writes_years_in_words() -> None:
    result = assess_fit(
        assessment(h_horizon="under_1"), product(recommended_holding_years=1), RULES
    )
    check = next(c for c in result.failed_checks if c.rule_id == "TM-HOR")

    assert fit_message(check, RULES, Language.ES) == (
        "El producto recomienda mantenerlo 1 año y el horizonte del cliente solo garantiza "
        "menos de 1 año."
    )
    assert "1 year and" in fit_message(check, RULES, Language.EN)
    assert "less than 1 year." in fit_message(check, RULES, Language.EN)


# --- Firm policy -----------------------------------------------------------------------------


@pytest.mark.parametrize(("sri", "fits"), [(4, True), (5, False)])
def test_pol_sri_at_the_limit(sri: int, fits: bool) -> None:
    result = assess_fit(assessment(), product(sri=sri), RULES)

    assert (result.outcome is FitOutcome.SUITABLE) is fits
    if not fits:
        assert failed_ids(result) == ["POL-SRI"]
        assert result.failed_checks[0].params == {"sri": 5, "max_sri": 4}


def test_pol_cpx_blocks_complex_products_without_knw01() -> None:
    result = assess_fit(assessment(), product(complex=True), RULES)

    assert failed_ids(result) == ["POL-CPX"]


def test_pol_cpx_allows_complex_products_with_knw01() -> None:
    expert = assessment(
        k_education="finance_profession", k_quiz_leverage="lose_500", k_derivatives="often"
    )
    assert expert.profile.complex_products_allowed

    result = assess_fit(expert, product(complex=True), RULES)

    assert result.outcome is FitOutcome.SUITABLE


# --- Sustainability (second step) ------------------------------------------------------------


@pytest.mark.parametrize(
    ("answers", "changes", "rule_id"),
    [
        ({}, {"sustainable_pct": 9}, "SUS-SFDR"),
        ({}, {"pai_environment": False}, "SUS-PAI-ENV"),
        ({"s_pai_social": "yes"}, {}, "SUS-PAI-SOC"),
        ({"s_min_taxonomy": "pct_5"}, {"taxonomy_pct": 4}, "SUS-TAX"),
    ],
)
def test_unmet_preferences_need_the_client_to_adapt_them(
    answers: dict[str, str], changes: dict[str, Any], rule_id: str
) -> None:
    result = assess_fit(assessment(**answers), product(**changes), RULES)

    assert result.outcome is FitOutcome.SUITABLE_IF_PREFERENCES_ADAPTED
    assert failed_ids(result) == [rule_id]


def test_every_preference_set_is_required() -> None:
    result = assess_fit(
        assessment(s_min_taxonomy="pct_5"), product(taxonomy_pct=5, pai_environment=False), RULES
    )

    assert result.outcome is FitOutcome.SUITABLE_IF_PREFERENCES_ADAPTED
    assert failed_ids(result) == ["SUS-PAI-ENV"]


def test_sustainability_neutral_client_has_no_sustainability_checks() -> None:
    neutral = assessment(s_has_preferences="no")
    plain = product(sustainable_pct=0, pai_environment=False, sfdr_article=6)

    result = assess_fit(neutral, plain, RULES)

    assert result.outcome is FitOutcome.SUITABLE
    assert all(check.stage is not FitStage.SUSTAINABILITY for check in result.checks)


def test_target_market_failure_prevails_over_sustainability() -> None:
    result = assess_fit(assessment(), product(sri=5, pai_environment=False), RULES)

    assert result.outcome is FitOutcome.NOT_SUITABLE
    assert failed_ids(result) == ["POL-SRI", "SUS-PAI-ENV"]


# --- Pending clarification -------------------------------------------------------------------


def test_pending_assessment_blocks_every_product() -> None:
    pending = assess_suitability(
        Answers(questionnaire_version="1", choices=CLIENT_ANSWERS[2]), QUESTIONNAIRE
    )

    result = assess_fit(pending, BASE_PRODUCT, RULES)

    assert result.outcome is FitOutcome.PENDING_CLARIFICATION
    assert result.failed_checks[0].rule_id == "FIT-PEND"
    assert result.failed_checks[0].params == {"rules": "INC-01, INC-02"}


# --- Messages --------------------------------------------------------------------------------


def test_fit_messages_in_both_languages() -> None:
    result = assess_fit(
        assessment(h_horizon="from_1_to_3", s_pai_social="yes", s_min_taxonomy="pct_5"),
        product(
            sri=6,
            complex=True,
            target_market={
                "min_knowledge_level": 3,
                "min_capacity_level": 5,
                "min_risk_tolerance_level": 5,
                "return_profiles": ("speculation",),
                "client_types": ("professional",),
            },
        ),
        RULES,
    )
    failed = {check.rule_id: check for check in result.failed_checks}

    assert set(failed) == set(RuleId) - {RuleId.PENDING, RuleId.SFDR, RuleId.PAI_ENVIRONMENT}
    for check in result.failed_checks:
        for lang in Language:
            assert "{" not in fit_message(check, RULES, lang)
    assert fit_message(failed[RuleId.MAX_SRI], RULES, Language.ES) == (
        "El SRI del producto (6) supera el máximo de la entidad para este perfil (3)."
    )
    assert "10 years" in fit_message(failed[RuleId.HORIZON], RULES, Language.EN)
    assert fit_message(failed[RuleId.OBJECTIVE], RULES, Language.ES) == (
        "Con su objetivo, el cliente busca: conservar el capital, obtener rentas, hacer crecer "
        "el capital. El producto está pensado para: especular o apalancarse."
    )


# --- Objectives and return profiles ----------------------------------------------------------


def test_every_objective_option_has_return_profiles() -> None:
    options = {option.id for option in QUESTIONNAIRE.objective_question.options}

    assert set(RULES.objective_return_profiles) == options


@pytest.mark.parametrize(
    ("objective", "profiles", "fits"),
    [
        ("preserve_capital", ("preservation", "income"), True),
        ("preserve_capital", ("growth",), False),
        ("wealth_growth", ("preservation",), False),
        ("retirement", ("preservation",), True),
        ("home_purchase", ("growth",), False),
        ("short_term_speculation", ("growth",), False),
    ],
)
def test_tm_obj_uses_the_mapping_table(
    objective: str, profiles: tuple[str, ...], fits: bool
) -> None:
    result = assess_fit(
        assessment(o_purpose=objective),
        product(target_market={"return_profiles": profiles}),
        RULES,
    )
    objective_check = next(c for c in result.checks if c.rule_id == "TM-OBJ")

    assert objective_check.passed is fits


def test_rules_reject_an_objective_without_profiles() -> None:
    raw = RULES.model_dump()
    raw["objective_return_profiles"]["retirement"] = ()

    with pytest.raises(ValueError, match="objective_return_profiles"):
        type(RULES).model_validate(raw)


def test_unknown_objective_is_an_error() -> None:
    rules = RULES.model_copy(update={"objective_return_profiles": {"retirement": ("growth",)}})

    with pytest.raises(ValueError, match="No return profiles"):
        assess_fit(assessment(o_purpose="wealth_growth"), BASE_PRODUCT, rules)


# --- Example clients and products ------------------------------------------------------------


def _outcomes(answers: dict[str, str]) -> dict[str, FitOutcome]:
    client = assess_suitability(Answers(questionnaire_version="1", choices=answers), QUESTIONNAIRE)
    return {isin: assess_fit(client, p, RULES).outcome for isin, p in PRODUCTS.items()}


def test_client_1_conservative_fits_only_the_safest_products() -> None:
    outcomes = _outcomes(CLIENT_ANSWERS[0])

    suitable = {isin for isin, outcome in outcomes.items() if outcome is FitOutcome.SUITABLE}
    assert suitable == {"ZZPRD0000013", "ZZPRD0000021"}


def test_client_2_balanced_shows_every_kind_of_outcome() -> None:
    outcomes = _outcomes(CLIENT_ANSWERS[1])

    assert outcomes["ZZPRD0000054"] is FitOutcome.SUITABLE  # balanced ESG fund
    assert outcomes["ZZPRD0000070"] is FitOutcome.SUITABLE  # ESG ETF
    assert outcomes["ZZPRD0000062"] is FitOutcome.SUITABLE_IF_PREFERENCES_ADAPTED  # Art. 6
    assert outcomes["ZZPRD0000088"] is FitOutcome.NOT_SUITABLE  # SRI 5 > 4
    # Retirement admits preservation, so the money market fund now only fails the
    # sustainability preferences.
    assert outcomes["ZZPRD0000013"] is FitOutcome.SUITABLE_IF_PREFERENCES_ADAPTED
    assert outcomes["ZZPRD0000021"] is FitOutcome.SUITABLE  # short-term bond, Art. 8


def test_client_1_preserve_capital_fails_objective_only_for_growth_products() -> None:
    client = assess_suitability(
        Answers(questionnaire_version="1", choices=CLIENT_ANSWERS[0]), QUESTIONNAIRE
    )
    failing_objective = {
        isin
        for isin, item in PRODUCTS.items()
        if not next(
            c for c in assess_fit(client, item, RULES).checks if c.rule_id == "TM-OBJ"
        ).passed
    }

    assert "ZZPRD0000039" not in failing_objective  # global bond fund
    assert "ZZPRD0000047" not in failing_objective  # conservative multi-asset fund
    assert "ZZPRD0000062" in failing_objective  # equity index fund


def test_client_3_is_pending_for_every_product() -> None:
    assert set(_outcomes(CLIENT_ANSWERS[2]).values()) == {FitOutcome.PENDING_CLARIFICATION}


# --- Properties ------------------------------------------------------------------------------

ANY_ANSWERS = st.fixed_dictionaries(
    {
        question.id: st.sampled_from([option.id for option in question.options])
        for question in QUESTIONNAIRE.questions
    }
)


@settings(max_examples=200)
@given(ANY_ANSWERS, st.sampled_from(list(PRODUCTS.values())))
def test_property_outcome_matches_the_failed_stages(choices: dict[str, str], item: Product) -> None:
    client = assess_suitability(Answers(questionnaire_version="1", choices=choices), QUESTIONNAIRE)

    result = assess_fit(client, item, RULES)
    stages = {check.stage for check in result.failed_checks}

    if result.outcome is FitOutcome.SUITABLE:
        assert not stages
        assert item.sri <= RULES.max_sri_by_profile[client.profile.level]
        assert not item.complex or client.profile.complex_products_allowed
    elif result.outcome is FitOutcome.SUITABLE_IF_PREFERENCES_ADAPTED:
        assert stages == {FitStage.SUSTAINABILITY}
    elif result.outcome is FitOutcome.NOT_SUITABLE:
        assert stages & {FitStage.TARGET_MARKET, FitStage.FIRM_POLICY}
        assert FitStage.CLARIFICATION not in stages
    else:
        assert FitStage.CLARIFICATION in stages
