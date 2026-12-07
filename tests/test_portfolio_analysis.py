"""Tests for the fee projection, the portfolio fit, the alerts and their messages."""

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
from asesor_core.portfolio.fees import project_fee_cost
from asesor_core.portfolio.fit import (
    PortfolioFitOutcome,
    RiskBasis,
    assess_portfolio_fit,
    indicative_risk,
    risk_check,
    volatility_risk_class,
)
from asesor_core.portfolio.history import PriceHistory
from asesor_core.portfolio.metrics import portfolio_weights
from asesor_core.portfolio.rules import (
    PORTFOLIO_RULES_PATH,
    FeeAssumptions,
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

MONEY_MARKET = "ZZFND0000096"  # SRI 1, fits everyone
SHORT_BOND = "ZZFND0000088"  # SRI 2, fits everyone
WORLD_INDEX = "ZZFND0000047"  # SRI 4, tolerance 3
WORLD_ETF = "ZZFND0000062"
EMERGING = "ZZFND0000054"  # SRI 4, tolerance 4
TECH = "ZZFND0000120"  # knowledge 2
GLOBAL_BONDS = "ZZFND0000104"  # launched in January 2022: 58 months of history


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
    ],
)
def test_risk_class_settings_are_checked(
    tmp_path: Path, raw: dict[str, Any], changes: dict[str, Any], message: str
) -> None:
    raw["risk_class"] |= changes

    with pytest.raises(ConfigError, match=message):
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


# --- Fee projection -----------------------------------------------------------------------


ASSUMPTIONS = FeeAssumptions(
    reference_ter_pct=Decimal("0.20"), gross_return_pct=Decimal("4"), horizons_years=(1, 2)
)


def test_fee_projection_by_hand() -> None:
    projection = project_fee_cost(Decimal(10_000), Decimal("1.20"), ASSUMPTIONS)

    # Year 1: 10,000 x 1.04 x 0.988 = 10,275.20; reference 10,000 x 1.04 x 0.998 = 10,379.20
    assert projection.at(1).value_current == Decimal("10275.2")
    assert projection.at(1).value_reference == Decimal("10379.2")
    assert projection.at(1).fee_cost == Decimal("104.0")
    # Year 2: 10,275.20 x 1.02752 = 10,557.97...; 10,379.20 x 1.03792 = 10,772.79...
    assert projection.at(2).fee_cost == Decimal("10379.2") * Decimal("1.03792") - Decimal(
        "10275.2"
    ) * Decimal("1.02752")
    assert [h.year for h in projection.horizons] == [1, 2]
    assert projection.at(0).fee_cost == 0


def test_same_charges_cost_nothing_and_cheaper_charges_are_negative() -> None:
    same = project_fee_cost(Decimal(5000), Decimal("0.20"), ASSUMPTIONS)
    cheaper = project_fee_cost(Decimal(5000), Decimal("0.10"), ASSUMPTIONS)

    assert all(year.fee_cost == 0 for year in same.years)
    assert cheaper.at(2).fee_cost < 0


def test_fee_cost_grows_with_time_for_an_expensive_portfolio() -> None:
    projection = project_fee_cost(Decimal(100_000), Decimal("1.7"), RULES.fee_projection)
    costs = [year.fee_cost for year in projection.horizons]

    assert len(projection.years) == 31
    assert costs == sorted(costs) and costs[0] > 0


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


def test_indicative_risk_is_the_class_of_the_portfolio_volatility() -> None:
    money = indicative_risk(weights(**{MONEY_MARKET: 100}), REAL, RULES.risk_class)
    world = indicative_risk(weights(**{WORLD_INDEX: 100}), REAL, RULES.risk_class)

    assert (money.risk_class, world.risk_class) == (1, 4)
    assert world.basis is RiskBasis.VOLATILITY
    assert world.months == 60 and not world.short_history
    assert world.volatility_pct is not None and 12 <= world.volatility_pct < 20
    # It is the volatility of the portfolio, not an average of the funds' volatilities: the
    # two are loosely correlated, so a 50/50 mix is less volatile than the average.
    bonds = indicative_risk(weights(**{SHORT_BOND: 100}), REAL, RULES.risk_class)
    mixed = indicative_risk(weights(**{WORLD_INDEX: 50, SHORT_BOND: 50}), REAL, RULES.risk_class)
    assert bonds.volatility_pct is not None and mixed.volatility_pct is not None
    assert mixed.volatility_pct < (world.volatility_pct + bonds.volatility_pct) / 2


def test_a_young_fund_shortens_the_window() -> None:
    risk = indicative_risk(weights(**{GLOBAL_BONDS: 100}), REAL, RULES.risk_class)

    assert risk.basis is RiskBasis.VOLATILITY
    assert risk.months == 58 and risk.short_history
    assert risk.risk_class == 3


def test_without_enough_history_the_class_is_the_highest_fund_sri() -> None:
    config = RULES.risk_class.model_copy(update={"months": 120, "min_months": 100})
    risk = indicative_risk(weights(**{MONEY_MARKET: 90, GLOBAL_BONDS: 10}), REAL, config)

    assert risk.basis is RiskBasis.MAX_FUND_SRI
    assert risk.risk_class == REAL.get_fund(GLOBAL_BONDS).sri
    assert risk.volatility_pct is None and risk.short_history
    assert risk.params() == {"risk_class": 3, "basis": "max_fund_sri", "min_months": 100}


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
    # Case 1: profile 1, max SRI 2. 85% money market + 15% global equity has a volatility
    # below 5% (class 2); 50/50 is above it (class 3).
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
    assert check.params["basis"] == "volatility" and check.params["months"] == 60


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

    assert [a.rule_id for a in alerts] == [PortfolioRuleId.TER, PortfolioRuleId.CORRELATION]
    # The flexible multi-asset fund (80% equities) moves with the global equity fund.
    correlation = alerts[1].params
    assert (correlation["fund_a_isin"], correlation["fund_b_isin"]) == (
        "ZZFND0000013",
        "ZZFND0000039",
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
    # Its ongoing charges (1.29%) are below the 1.50% threshold.
    alerts = _alerts(2)
    assert {a.rule_id for a in alerts} == {
        PortfolioRuleId.CONCENTRATION,
        PortfolioRuleId.REGION,
        PortfolioRuleId.SECTOR,
        PortfolioRuleId.HOLDING,
    }
    holdings = [a.params for a in alerts if a.rule_id is PortfolioRuleId.HOLDING]
    assert [h["holding"] for h in holdings] == ["NVIDIA", "Microsoft", "Apple"]
    assert holdings[0]["funds_isins"] == f"{TECH},ZZFND0000070"
    # 60.9% x 10.2% (technology fund) + 39.1% x 6.7% (S&P 500 fund), from the top 10.
    assert round(Decimal(holdings[0]["weight_pct"]), 2) == Decimal("8.82")


def test_ter_alert_only_above_the_threshold() -> None:
    limit = RULES.alert_thresholds.ter_pct
    at_limit = Fund.model_validate(REAL.get_fund(WORLD_INDEX).model_dump() | {"ter_pct": limit})
    above = at_limit.model_copy(update={"ter_pct": limit + Decimal("0.01")})

    class OneFund:
        def __init__(self, fund: Fund) -> None:
            self.fund = fund

        def get_fund(self, isin: str) -> Fund:
            return self.fund

        def list_funds(self) -> tuple[Fund, ...]:
            return (self.fund,)

        def get_nav_history(self, isin: str) -> PriceHistory:
            return REAL.get_nav_history(isin)

        def get_benchmark_history(self, benchmark: str) -> PriceHistory:
            return REAL.get_benchmark_history(benchmark)

        def get_risk_free_history(self) -> PriceHistory:
            return REAL.get_risk_free_history()

    w = weights(**{WORLD_INDEX: 100})
    assert PortfolioRuleId.TER not in {
        a.rule_id for a in portfolio_alerts(w, OneFund(at_limit), RULES)
    }
    assert PortfolioRuleId.TER in {a.rule_id for a in portfolio_alerts(w, OneFund(above), RULES)}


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
        params={"ter_pct": Decimal("1.234"), "threshold_pct": Decimal(1)},
    )
    # Ongoing charges are shown with two decimal places, as in the summary.
    assert "1,23 %" in portfolio_message(sample, RULES, REAL, Language.ES)
    assert "1,00 %" in portfolio_message(sample, RULES, REAL, Language.ES)

    result = fit(client(0), weights(**{MONEY_MARKET: 50, WORLD_INDEX: 50}))
    for check in result.checks:
        for lang in Language:
            assert portfolio_message(check, RULES, REAL, lang)
    risk = next(c for c in result.checks if c.rule_id is PortfolioRuleId.RISK)
    volatility = Decimal(risk.params["volatility_pct"])
    text = portfolio_message(risk, RULES, REAL, Language.ES)
    assert text == (
        "La clase de riesgo orientativa de la cartera es 3 (según la volatilidad anualizada"
        f" de la cartera, del {format_percent(volatility, Language.ES)} en 60 meses), por"
        " encima del máximo de la entidad para este perfil (2)."
    )


def test_risk_message_without_enough_history() -> None:
    check = risk_check(
        weights(**{GLOBAL_BONDS: 100}),
        REAL,
        FIT_RULES,
        RULES.model_copy(
            update={"risk_class": RULES.risk_class.model_copy(update={"min_months": 60})}
        ),
        1,
    )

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
