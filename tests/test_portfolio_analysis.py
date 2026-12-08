"""Tests for the portfolio rules, the portfolio fit, the alerts and their messages."""

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml

from asesor_core.common.clients import load_clients
from asesor_core.common.config import ConfigError, load_versioned_yaml
from asesor_core.common.i18n import Language, format_percent
from asesor_core.common.paths import PROJECT_ROOT
from asesor_core.portfolio.alerts import Alert, portfolio_alerts
from asesor_core.portfolio.data import Fund, LocalFundDataProvider
from asesor_core.portfolio.fit import (
    PortfolioFitOutcome,
    RiskBasis,
    assess_portfolio_fit,
    holding_years,
    indicative_risk,
    market_risk_class,
    risk_check,
    volatility_risk_class,
)
from asesor_core.portfolio.metrics import portfolio_weights
from asesor_core.portfolio.rules import (
    PORTFOLIO_RULES_PATH,
    PortfolioRuleId,
    load_portfolio_rules,
    portfolio_message,
)
from asesor_core.suitability.fit import FitOutcome, load_fit_rules
from asesor_core.suitability.profile import Answers, SuitabilityAssessment, assess_suitability
from asesor_core.suitability.questionnaire import load_questionnaire

RULES = load_portfolio_rules()
FIT_RULES = load_fit_rules()
QUESTIONNAIRE = load_questionnaire()
REAL = LocalFundDataProvider()
CLIENTS = load_clients()

MONEY_MARKET = "AAFND0000092"  # SRI 1, fits everyone
SHORT_BOND = "AAFND0000084"  # SRI 2, fits everyone
WORLD_INDEX = "AAFND0000043"  # SRI 4, tolerance 3
WORLD_ETF = "AAFND0000068"
EMERGING = "AAFND0000050"  # SRI 4, tolerance 4
TECH = "AAFND0000126"  # knowledge 2
GLOBAL_BONDS = "AAFND0000100"  # launched in January 2022: 58 months of history


def client(index: int, **changes: str) -> SuitabilityAssessment:
    choices = dict(CLIENTS[index].suitability_answers or {}) | changes
    return assess_suitability(Answers(questionnaire_version="1", choices=choices), QUESTIONNAIRE)


def weights(**by_isin: int) -> dict[str, Decimal]:
    return {isin: Decimal(weight) for isin, weight in by_isin.items()}


def fit(assessment: SuitabilityAssessment, w: dict[str, Decimal], **diversification: Any):
    rules = RULES
    if diversification:
        rules = RULES.model_copy(
            update={"diversification": RULES.diversification.model_copy(update=diversification)}
        )
    return assess_portfolio_fit(assessment, w, REAL, FIT_RULES, rules)


# --- Rules file -------------------------------------------------------------------------


def test_rules_load() -> None:
    assert set(RULES.rule_ids()) == set(PortfolioRuleId)
    assert RULES.fee_projection.horizons_years == (10, 20, 30)


def test_every_rule_has_a_source_bilingual_texts_and_is_in_the_matrix() -> None:
    matrix = (PROJECT_ROOT / "docs" / "regulatory_matrix.md").read_text(encoding="utf-8")
    for rule in RULES.rules:
        assert rule.source.strip()
        assert rule.message.es and rule.message.en
        assert f"| {rule.id} |" in matrix, f"add {rule.id} to docs/regulatory_matrix.md"


@pytest.fixture
def raw() -> dict[str, Any]:
    return yaml.safe_load(PORTFOLIO_RULES_PATH.read_text(encoding="utf-8"))


def _load(tmp_path: Path, raw: dict[str, Any]) -> None:
    path = tmp_path / "portfolio.yaml"
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    load_portfolio_rules(path)


@pytest.mark.parametrize("rule", ["TM-KNW", "TM-TYPE", "POL-CPX", "SUS-SFDR"])
def test_diversification_cannot_justify_client_type_or_knowledge(
    tmp_path: Path, raw: dict[str, Any], rule: str
) -> None:
    raw["diversification"]["justifiable_rules"].append(rule)

    with pytest.raises(ConfigError, match="cannot justify"):
        _load(tmp_path, raw)


def test_missing_rule(tmp_path: Path, raw: dict[str, Any]) -> None:
    raw["rules"] = raw["rules"][1:]

    with pytest.raises(ConfigError, match="every PortfolioRuleId"):
        _load(tmp_path, raw)


def test_stage_must_match_prefix(tmp_path: Path, raw: dict[str, Any]) -> None:
    raw["rules"][0]["stage"] = "alert"

    with pytest.raises(ConfigError, match="does not match"):
        _load(tmp_path, raw)


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"min_months": 72}, "cannot exceed"),
        ({"volatility_bands_pct": ["0.5", "12", "5", "20", "30", "80"]}, "increasing"),
        ({"volatility_bands_pct": ["0", "5", "12", "20", "30", "80"]}, "positive"),
        ({"monthly_data_class_increase": 3}, "less than or equal to 2"),
        ({"min_holding_years": "0"}, "greater than 0"),
    ],
)
def test_risk_class_settings_are_checked(
    tmp_path: Path, raw: dict[str, Any], changes: dict[str, Any], message: str
) -> None:
    raw["risk_class"] |= changes

    with pytest.raises(ConfigError, match=message):
        _load(tmp_path, raw)


def test_every_category_needs_a_reference_ter(tmp_path: Path, raw: dict[str, Any]) -> None:
    del raw["cost_reference"]["ter_by_category_pct"]["alternatives"]

    with pytest.raises(ConfigError, match="no reference"):
        _load(tmp_path, raw)


def test_reference_ters_must_be_plausible(tmp_path: Path, raw: dict[str, Any]) -> None:
    raw["cost_reference"]["ter_by_category_pct"]["bonds"] = "12"

    with pytest.raises(ConfigError, match=r"within 0\.\.10"):
        _load(tmp_path, raw)


def test_horizons_must_increase(tmp_path: Path, raw: dict[str, Any]) -> None:
    raw["fee_projection"]["horizons_years"] = [20, 10]

    with pytest.raises(ConfigError, match="increasing"):
        _load(tmp_path, raw)


def test_unknown_rule_lookup() -> None:
    with pytest.raises(KeyError):
        RULES.rule("ALR-NOPE")


def test_rules_file_metadata() -> None:
    assert load_versioned_yaml(PORTFOLIO_RULES_PATH).version == RULES.version


# --- Indicative risk and portfolio fit ----------------------------------------------------


@pytest.mark.parametrize(
    ("volatility_pct", "risk_class"),
    [
        ("0", 1),
        ("0.49", 1),
        ("0.5", 2),  # a band limit opens the next class
        ("4.99", 2),
        ("5", 3),
        ("11.99", 3),
        ("12", 4),
        ("20", 5),
        ("30", 6),
        ("80", 7),
        ("150", 7),
    ],
)
def test_volatility_risk_class_bands(volatility_pct: str, risk_class: int) -> None:
    bands = RULES.risk_class.volatility_bands_pct
    assert volatility_risk_class(Decimal(volatility_pct), bands) == risk_class


def test_indicative_risk_is_the_class_of_the_portfolio_vev() -> None:
    money = indicative_risk(weights(**{MONEY_MARKET: 100}), REAL, RULES.risk_class)
    world = indicative_risk(weights(**{WORLD_INDEX: 100}), REAL, RULES.risk_class)

    assert (money.risk_class, world.risk_class) == (1, 4)
    assert world.basis is RiskBasis.VEV
    assert world.months == 60 and not world.short_history
    assert world.vev_pct is not None and 12 <= world.vev_pct < 20
    # It is the VEV of the portfolio, not an average of the funds' VEVs: the two are loosely
    # correlated, so a 50/50 mix is less risky than the average.
    bonds = indicative_risk(weights(**{SHORT_BOND: 100}), REAL, RULES.risk_class)
    mixed = indicative_risk(weights(**{WORLD_INDEX: 50, SHORT_BOND: 50}), REAL, RULES.risk_class)
    assert bonds.vev_pct is not None and mixed.vev_pct is not None
    assert mixed.vev_pct < (world.vev_pct + bonds.vev_pct) / 2


def test_single_fund_portfolios_get_their_fund_sri() -> None:
    # The synthetic funds' SRIs are the bands of their own VEV, with their own holding period.
    for fund in REAL.list_funds():
        risk = indicative_risk({fund.isin: Decimal(100)}, REAL, RULES.risk_class)
        assert risk.risk_class == fund.sri, fund.isin


def test_holding_period_is_the_weighted_average_with_a_floor() -> None:
    w = weights(**{WORLD_INDEX: 50, SHORT_BOND: 50})  # 5 and 1 years
    assert holding_years(w, REAL, RULES.risk_class) == 3
    assert holding_years(weights(**{MONEY_MARKET: 100}), REAL, RULES.risk_class) == 1
    risk = indicative_risk(w, REAL, RULES.risk_class)
    assert risk.holding_years == 3
    assert risk.params()["holding_years"] == 3


def test_monthly_data_raises_the_class_when_configured() -> None:
    w = weights(**{WORLD_INDEX: 100})
    config = RULES.risk_class.model_copy(update={"monthly_data_class_increase": 1})

    assert indicative_risk(w, REAL, config).risk_class == 5
    assert market_risk_class(Decimal(90), config) == 7  # never above class 7


def test_a_young_fund_needs_five_years() -> None:
    # The global bond fund has 58 months: a PRIIPs VEV with monthly prices needs 60.
    risk = indicative_risk(weights(**{GLOBAL_BONDS: 100}), REAL, RULES.risk_class)

    assert risk.basis is RiskBasis.MAX_FUND_SRI and risk.short_history
    assert risk.risk_class == REAL.get_fund(GLOBAL_BONDS).sri


def test_without_enough_history_the_class_is_the_highest_fund_sri() -> None:
    risk = indicative_risk(weights(**{MONEY_MARKET: 90, GLOBAL_BONDS: 10}), REAL, RULES.risk_class)

    assert risk.basis is RiskBasis.MAX_FUND_SRI
    assert risk.risk_class == REAL.get_fund(GLOBAL_BONDS).sri
    assert risk.vev_pct is None and risk.holding_years is None and risk.short_history
    assert risk.params() == {"risk_class": 3, "basis": "max_fund_sri", "min_months": 60}


def test_portfolio_of_suitable_funds_is_suitable() -> None:
    result = fit(client(0), weights(**{MONEY_MARKET: 60, SHORT_BOND: 40}))

    assert result.outcome is PortfolioFitOutcome.SUITABLE
    assert result.failed_checks == ()
    assert result.outside_target_market_pct == 0


def test_small_justifiable_deviation_is_suitable_with_diversification() -> None:
    # Case 2 (profile 3, max SRI 4) without sustainability preferences: the emerging
    # markets fund fails only TM-TOL, which diversification can justify.
    assessment = client(1, s_has_preferences="no")
    result = fit(assessment, weights(**{WORLD_INDEX: 85, EMERGING: 15}))

    emerging = next(f for f in result.funds if f.isin == EMERGING)
    assert emerging.fit.outcome is FitOutcome.NOT_SUITABLE and emerging.justifiable
    assert result.outside_target_market_pct == 15
    assert result.outcome is PortfolioFitOutcome.SUITABLE_WITH_DIVERSIFICATION


def test_deviation_above_the_cap_is_not_suitable() -> None:
    assessment = client(1, s_has_preferences="no")
    result = fit(assessment, weights(**{WORLD_INDEX: 75, EMERGING: 25}))

    assert result.outcome is PortfolioFitOutcome.NOT_SUITABLE
    assert [c.rule_id for c in result.failed_checks] == [PortfolioRuleId.DIVERSIFICATION_MAX]


def test_the_cap_comes_from_the_rules() -> None:
    assessment = client(1, s_has_preferences="no")
    result = fit(
        assessment,
        weights(**{WORLD_INDEX: 75, EMERGING: 25}),
        max_outside_target_market_pct=Decimal(30),
    )

    assert result.outcome is PortfolioFitOutcome.SUITABLE_WITH_DIVERSIFICATION


def test_knowledge_failure_is_never_justified() -> None:
    # Case 1 has basic knowledge (level 1) and the technology fund requires level 2: even at
    # 5% of the portfolio, diversification cannot justify it (ESMA35-43-3448, para. 64).
    result = fit(client(0), weights(**{MONEY_MARKET: 95, TECH: 5}))

    tech = next(f for f in result.funds if f.isin == TECH)
    assert "TM-KNW" in {c.rule_id for c in tech.fit.failed_checks}
    assert not tech.justifiable
    assert result.outcome is PortfolioFitOutcome.NOT_SUITABLE
    assert result.checks[0].params == {"funds_isins": TECH}


def test_indicative_risk_above_the_profile_limit_is_not_suitable() -> None:
    # Case 1: profile 1, max SRI 2. 85% money market + 15% global equity has a VEV below 5%
    # (class 2); 50/50 is above it (class 3).
    within = fit(client(0), weights(**{MONEY_MARKET: 85, WORLD_INDEX: 15}))
    above = fit(client(0), weights(**{MONEY_MARKET: 50, WORLD_INDEX: 50}))

    assert (within.risk.risk_class, above.risk.risk_class) == (2, 3)
    assert within.max_sri == 2
    assert PortfolioRuleId.RISK not in {c.rule_id for c in within.failed_checks}
    assert PortfolioRuleId.RISK in {c.rule_id for c in above.failed_checks}


def test_risk_check_on_its_own_uses_the_same_class() -> None:
    w = weights(**{MONEY_MARKET: 50, WORLD_INDEX: 50})
    check = risk_check(w, REAL, FIT_RULES, RULES, 1)

    assert not check.passed
    assert check.params["risk_class"] == fit(client(0), w).risk.risk_class
    assert check.params["basis"] == "vev" and check.params["months"] == 60


def test_unmet_sustainability_preferences_only() -> None:
    result = fit(client(1), weights(**{WORLD_INDEX: 100}))

    assert result.outcome is PortfolioFitOutcome.SUITABLE_IF_PREFERENCES_ADAPTED
    assert result.preferences_unmet_pct == 100


def test_pending_assessment_makes_the_portfolio_pending() -> None:
    result = fit(client(2), weights(**{MONEY_MARKET: 100}))

    assert result.outcome is PortfolioFitOutcome.PENDING_CLARIFICATION


def test_example_cases() -> None:
    outcomes = []
    for index, example in enumerate(CLIENTS):
        assert example.portfolio is not None
        w = portfolio_weights(example.portfolio, REAL)
        outcomes.append(fit(client(index), w).outcome)

    assert outcomes == [
        PortfolioFitOutcome.NOT_SUITABLE,
        PortfolioFitOutcome.NOT_SUITABLE,
        PortfolioFitOutcome.PENDING_CLARIFICATION,
    ]


# --- Alerts ---------------------------------------------------------------------------------


def _alerts(index: int) -> tuple[Alert, ...]:
    portfolio = CLIENTS[index].portfolio
    assert portfolio is not None
    return portfolio_alerts(portfolio_weights(portfolio, REAL), REAL, RULES)


def test_case_1_alerts_on_costs_and_correlation() -> None:
    alerts = _alerts(0)

    # Each of the three funds charges more than its category and has not made up for it.
    assert [a.rule_id for a in alerts] == [PortfolioRuleId.TER] * 3 + [PortfolioRuleId.CORRELATION]
    # The flexible multi-asset fund (80% equities) moves with the global equity fund.
    correlation = alerts[3].params
    assert (correlation["fund_a_isin"], correlation["fund_b_isin"]) == (
        "AAFND0000019",
        "AAFND0000035",
    )
    assert Decimal("0.90") <= Decimal(correlation["correlation"]) < 1
    assert correlation["months"] == 36


def test_case_2_same_index_replaces_the_correlation_alert() -> None:
    alerts = _alerts(1)

    assert [a.rule_id for a in alerts] == [
        PortfolioRuleId.CONCENTRATION,
        PortfolioRuleId.SAME_INDEX,
    ]
    assert alerts[1].params["index"] == "MSCI World"
    # Their correlation is about 1, but only ALR-IDX is raised for the pair.
    assert PortfolioRuleId.CORRELATION not in {a.rule_id for a in alerts}


def test_case_3_alerts_on_concentration_and_repeated_holdings() -> None:
    alerts = _alerts(2)
    assert {a.rule_id for a in alerts} == {
        PortfolioRuleId.TER,  # the technology fund
        PortfolioRuleId.CONCENTRATION,
        PortfolioRuleId.REGION,
        PortfolioRuleId.SECTOR,
        PortfolioRuleId.HOLDING,
    }
    holdings = [a.params for a in alerts if a.rule_id is PortfolioRuleId.HOLDING]
    assert [h["holding"] for h in holdings] == ["NVIDIA", "Microsoft", "Apple"]
    assert holdings[0]["funds_isins"] == f"{TECH},AAFND0000076"
    # 60.9% x 10.2% (technology fund) + 39.1% x 6.7% (S&P 500 fund), from the top 10.
    assert round(Decimal(holdings[0]["weight_pct"]), 2) == Decimal("8.82")


def test_government_debt_is_not_sector_concentration() -> None:
    alerts = portfolio_alerts(weights(**{MONEY_MARKET: 50, SHORT_BOND: 50}), REAL, RULES)

    assert PortfolioRuleId.SECTOR not in {a.rule_id for a in alerts}


def test_a_diversified_portfolio_raises_no_alerts() -> None:
    w = weights(**{WORLD_INDEX: 40, SHORT_BOND: 35, GLOBAL_BONDS: 25})

    assert portfolio_alerts(w, REAL, RULES) == ()


# --- Messages -------------------------------------------------------------------------------


def test_messages_in_both_languages() -> None:
    alerts = {a.rule_id: a for a in _alerts(2)}
    region = alerts[PortfolioRuleId.REGION]

    assert portfolio_message(region, RULES, REAL, Language.ES) == (
        "El 89,0 % de la cartera está invertido en Norteamérica."
    )
    assert portfolio_message(region, RULES, REAL, Language.EN) == (
        "89.0% of the portfolio is invested in North America."
    )
    concentration = portfolio_message(
        alerts[PortfolioRuleId.CONCENTRATION], RULES, REAL, Language.EN
    )
    assert concentration == "Global Technology Fund (demo) makes up 60.9% of the portfolio."


def test_every_rule_message_formats_in_both_languages() -> None:
    sample = Alert(
        rule_id=PortfolioRuleId.TER,
        params={
            "fund_isin": WORLD_INDEX,
            "ter_pct": Decimal("1.234"),
            "reference_pct": Decimal(1),
            "alpha_pct": Decimal("-0.5"),
            "months": 60,
        },
    )
    # Ongoing charges are shown with two decimal places, as in the summary.
    assert "1,23 %" in portfolio_message(sample, RULES, REAL, Language.ES)
    assert "1,00 %" in portfolio_message(sample, RULES, REAL, Language.ES)

    result = fit(client(0), weights(**{MONEY_MARKET: 50, WORLD_INDEX: 50}))
    for check in result.checks:
        for lang in Language:
            assert portfolio_message(check, RULES, REAL, lang)
    risk = next(c for c in result.checks if c.rule_id is PortfolioRuleId.RISK)
    vev = Decimal(risk.params["vev_pct"])
    text = portfolio_message(risk, RULES, REAL, Language.ES)
    # Holding period: 50% x 0 years (money market) + 50% x 5 years (global equity).
    assert text == (
        "La clase de riesgo orientativa de la cartera es 3 (según la volatilidad equivalente"
        f" al VaR de la cartera, del {format_percent(vev, Language.ES)} con 60 meses de"
        " precios y un periodo de mantenimiento de 2,5 años), por encima del máximo de la"
        " entidad para este perfil (2)."
    )


def test_risk_message_without_enough_history() -> None:
    check = risk_check(weights(**{GLOBAL_BONDS: 100}), REAL, FIT_RULES, RULES, 1)

    assert portfolio_message(check, RULES, REAL, Language.EN).endswith(
        "class is 3 (the highest SRI among its funds, as the portfolio does not have 60"
        " months of history), above the firm's maximum for this profile (2)."
    )


def test_correlation_and_holding_messages() -> None:
    correlation = Alert(
        rule_id=PortfolioRuleId.CORRELATION,
        params={
            "fund_a_isin": WORLD_INDEX,
            "fund_b_isin": EMERGING,
            "correlation": Decimal("0.9449"),
            "months": 36,
        },
    )
    holding = Alert(
        rule_id=PortfolioRuleId.HOLDING,
        params={
            "holding": "Apple",
            "funds_isins": f"{WORLD_INDEX},{TECH}",
            "weight_pct": Decimal(6),
        },
    )

    assert "correlación de 0,94 en los últimos 36 meses" in portfolio_message(
        correlation, RULES, REAL, Language.ES
    )
    assert portfolio_message(holding, RULES, REAL, Language.EN) == (
        "Apple is among the top 10 holdings of several funds (MSCI World Index Fund (demo), Global"
        " Technology Fund (demo)) and makes up at least 6.0% of the portfolio."
    )


def test_a_fund_is_named_in_the_chosen_language() -> None:
    fund: Fund = REAL.get_fund(TECH)
    alert = Alert(
        rule_id=PortfolioRuleId.CONCENTRATION,
        params={"fund_isin": TECH, "weight_pct": Decimal(55)},
    )

    assert portfolio_message(alert, RULES, REAL, Language.ES).startswith(fund.name.es)
