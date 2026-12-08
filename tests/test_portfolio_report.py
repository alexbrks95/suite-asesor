"""Tests for the whole portfolio analysis, its presentation and the PDF report."""

from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO

import pytest
from pypdf import PdfReader

from asesor_core.common.clients import ExampleClient, load_clients
from asesor_core.common.i18n import (
    Language,
    format_amount,
    format_number,
    format_percent,
    format_years,
    translate,
)
from asesor_core.portfolio.analysis import PortfolioAnalysis, analyse_portfolio
from asesor_core.portfolio.data import LocalFundDataProvider
from asesor_core.portfolio.fees import CostVerdict
from asesor_core.portfolio.fit import (
    PortfolioFit,
    PortfolioFitOutcome,
    RiskBasis,
    assess_portfolio_fit,
    risk_check,
)
from asesor_core.portfolio.metrics import portfolio_weights
from asesor_core.portfolio.model import Lot, Portfolio, Position
from asesor_core.portfolio.performance import RISK_MONTHS, Period
from asesor_core.portfolio.presentation import (
    RETURN_PERIODS,
    RISK_COLUMNS,
    correlation_rows,
    cost_rows,
    cost_summary,
    diversification_text,
    fee_rows,
    fraction_text,
    fund_fit_rows,
    fund_name,
    indicative_risk_text,
    lot_rows,
    performance_help,
    portfolio_outcome_text,
    position_rows,
    ratio_text,
    region_rows,
    repeated_holding_rows,
    return_rows,
    risk_basis_text,
    risk_rows,
    rule_items,
    sector_rows,
)
from asesor_core.portfolio.report import portfolio_report
from asesor_core.portfolio.rules import PortfolioRuleId, load_portfolio_rules
from asesor_core.suitability.fit import load_fit_rules
from asesor_core.suitability.presentation import profile_label, profile_level_label
from asesor_core.suitability.profile import Answers, assess_suitability
from asesor_core.suitability.questionnaire import load_questionnaire

PROVIDER = LocalFundDataProvider()
RULES = load_portfolio_rules()
FIT_RULES = load_fit_rules()
QUESTIONNAIRE = load_questionnaire()
CLIENTS = [client for client in load_clients() if client.portfolio is not None]
MOMENT = datetime(2026, 12, 7, 15, 30, tzinfo=UTC)


def portfolio_of(client: ExampleClient) -> Portfolio:
    assert client.portfolio is not None
    return client.portfolio


def analysis_of(client: ExampleClient) -> PortfolioAnalysis:
    return analyse_portfolio(portfolio_of(client), PROVIDER, RULES)


def fit_of(client: ExampleClient) -> PortfolioFit:
    answers = Answers(
        questionnaire_version=QUESTIONNAIRE.version, choices=client.suitability_answers or {}
    )
    assessment = assess_suitability(answers, QUESTIONNAIRE)
    return assess_portfolio_fit(assessment, analysis_of(client).weights, PROVIDER, FIT_RULES, RULES)


def text_of(data: bytes) -> str:
    """The text of every page, with whitespace collapsed so wrapped lines compare."""
    raw = " ".join(page.extract_text() for page in PdfReader(BytesIO(data)).pages)
    return " ".join(raw.split())


def report(client: ExampleClient, lang: Language, **overrides) -> bytes:
    params = {
        "portfolio": portfolio_of(client),
        "analysis": analysis_of(client),
        "provider": PROVIDER,
        "rules": RULES,
        "fit_rules": FIT_RULES,
        "client_id": client.id,
        "lang": lang,
        "client_label": client.label.get(lang),
        "generated_at": MOMENT,
    }
    params.update(overrides)
    return portfolio_report(**params)


def single_fund_portfolio() -> Portfolio:
    lot = Lot(purchase_date=datetime(2020, 1, 1).date(), units=Decimal(10), unit_price=Decimal(1))
    return Portfolio(positions=(Position(isin=PROVIDER.list_funds()[0].isin, lots=(lot,)),))


# --- Analysis -------------------------------------------------------------------------------


def test_example_clients_have_portfolios() -> None:
    assert len(CLIENTS) == 3


@pytest.mark.parametrize("client", CLIENTS, ids=lambda c: c.label.en)
def test_analysis_is_consistent(client: ExampleClient) -> None:
    analysis = analysis_of(client)

    assert analysis.total_value == sum(analysis.values.values(), Decimal(0))
    assert analysis.weights == portfolio_weights(portfolio_of(client), PROVIDER)
    assert sum(analysis.weights.values()) == pytest.approx(Decimal(100))
    assert sum(analysis.regions.values()) == pytest.approx(Decimal(100))
    assert sum(analysis.sectors.values()) == pytest.approx(Decimal(100))
    assert analysis.fees.initial_value == analysis.total_value
    assert analysis.rules_version == RULES.version
    assert {cost.isin for cost in analysis.costs} == set(analysis.weights)


def test_single_fund_has_no_pairs() -> None:
    analysis = analyse_portfolio(single_fund_portfolio(), PROVIDER, RULES)
    assert analysis.performance.correlations.pairs() == ()
    assert analysis.repeated_holdings == ()
    assert analysis.total_value == Decimal(10) * PROVIDER.list_funds()[0].nav


# --- Presentation ---------------------------------------------------------------------------


def test_position_rows_are_largest_first_and_formatted() -> None:
    client = CLIENTS[0]
    analysis = analysis_of(client)
    rows = position_rows(analysis, PROVIDER, Language.ES)

    assert [row[1] for row in rows] == sorted(
        analysis.weights, key=lambda isin: analysis.weights[isin], reverse=True
    )
    fund, isin, value, weight, ter, sri = rows[0]
    assert fund == PROVIDER.get_fund(isin).name.es
    assert value == format_amount(analysis.values[isin], Language.ES)
    assert weight.endswith(" %") and ter.count(",") == 1 and len(ter.split(",")[1]) == 4
    assert sri == str(PROVIDER.get_fund(isin).sri)


def test_lot_rows_drop_trailing_zeros_and_format_dates() -> None:
    lot = Lot(
        purchase_date=datetime(2015, 6, 10).date(),
        units=Decimal("2500"),
        unit_price=Decimal("11.8"),
    )
    portfolio = Portfolio(positions=(Position(isin="ZZFND0000013", lots=(lot,)),))

    [(_, day_es, units_es, price_es)] = lot_rows(portfolio, PROVIDER, Language.ES)
    [(_, day_en, units_en, price_en)] = lot_rows(portfolio, PROVIDER, Language.EN)

    assert (day_es, units_es, price_es) == ("10/06/2015", "2.500", "11,80 €")
    assert (day_en, units_en, price_en) == ("2015-06-10", "2,500", "€11.80")


@pytest.mark.parametrize("lang", list(Language))
def test_exposure_and_fee_rows(lang: Language) -> None:
    analysis = analysis_of(CLIENTS[0])

    assert [label for label, _ in region_rows(analysis, lang)] == [
        translate(f"portfolio.region.{region.value}", lang) for region in analysis.regions
    ]
    assert len(sector_rows(analysis, lang)) == len(analysis.sectors)
    fees = fee_rows(analysis, lang)
    assert len(fees) == len(analysis.fees.horizons)
    last = analysis.fees.horizons[-1]
    assert fees[-1][1:] == (
        format_amount(last.value_with_costs, lang),
        format_amount(last.value_reference, lang),
        format_amount(last.cost_vs_reference, lang),
        format_amount(last.fee_cost, lang),
    )


def test_fraction_and_ratio_texts() -> None:
    assert fraction_text(0.0512, Language.ES) == "5,1 %"
    assert fraction_text(0.0512, Language.EN) == "5.1%"
    assert fraction_text(0.0123, Language.ES, decimals=2, signed=True) == "+1,23 %"
    assert fraction_text(-0.0123, Language.ES, decimals=2, signed=True) == "-1,23 %"
    assert fraction_text(-0.0001, Language.ES, signed=True) == "0,0 %"
    assert fraction_text(None, Language.ES) == "N/D"
    assert fraction_text(None, Language.EN) == "n/a"
    assert ratio_text(1.234, Language.ES) == "1,23"
    assert ratio_text(None, Language.EN) == "n/a"


@pytest.mark.parametrize("lang", list(Language))
@pytest.mark.parametrize("client", CLIENTS, ids=lambda c: c.label.en)
def test_return_rows(client: ExampleClient, lang: Language) -> None:
    analysis = analysis_of(client)
    rows = return_rows(analysis, PROVIDER, lang)

    # Funds largest first, then the portfolio and the composite benchmark.
    by_weight = sorted(analysis.weights, key=lambda isin: analysis.weights[isin], reverse=True)
    assert [row[0] for row in rows] == [
        *(fund_name(isin, PROVIDER, lang) for isin in by_weight),
        translate("portfolio.page.portfolio_row", lang),
        translate("portfolio.page.composite_row", lang),
    ]
    assert all(len(row) == 1 + len(RETURN_PERIODS) for row in rows)
    portfolio = analysis.performance.portfolio
    assert rows[-2][1] == fraction_text(portfolio.period(Period.YTD).cumulative, lang)
    assert rows[-2][2] == fraction_text(portfolio.period(Period.Y1).annualised, lang)


def test_return_rows_show_missing_history_as_not_available() -> None:
    analysis = analysis_of(CLIENTS[1])
    isin = next(iter(analysis.weights))
    series = analysis.performance.funds[isin]
    returns = tuple(
        item.model_copy(update={"cumulative": None, "annualised": None})
        if item.period is Period.Y10
        else item
        for item in series.returns
    )
    funds = {**analysis.performance.funds, isin: series.model_copy(update={"returns": returns})}
    young = analysis.model_copy(
        update={"performance": analysis.performance.model_copy(update={"funds": funds})}
    )
    rows = {row[0]: row for row in return_rows(young, PROVIDER, Language.ES)}
    assert rows[fund_name(isin, PROVIDER, Language.ES)][-1] == "N/D"


@pytest.mark.parametrize("months", RISK_MONTHS)
def test_risk_rows(months: int) -> None:
    analysis = analysis_of(CLIENTS[1])
    rows = risk_rows(analysis, PROVIDER, Language.EN, months)

    assert len(rows) == len(analysis.weights) + 2
    assert all(len(row) == 1 + len(RISK_COLUMNS) for row in rows)
    stats = analysis.performance.portfolio.risk[months]
    expected = dict(zip(RISK_COLUMNS, rows[-2][1:], strict=True))
    assert expected["volatility"] == fraction_text(stats.volatility, Language.EN)
    assert expected["beta"] == ratio_text(stats.beta, Language.EN)
    # The composite benchmark has no figures against an index.
    composite = dict(zip(RISK_COLUMNS, rows[-1][1:], strict=True))
    assert composite["beta"] == composite["tracking_error"] == "n/a"


def test_correlation_rows_most_correlated_first() -> None:
    # Case 2 holds an MSCI World index fund and an MSCI World ETF: the top pair.
    analysis = analysis_of(CLIENTS[1])
    rows = correlation_rows(analysis, PROVIDER, Language.EN)
    n = len(analysis.weights)

    assert len(rows) == n * (n - 1) // 2
    values = [float(row[2]) for row in rows if row[2] != "n/a"]
    assert values == sorted(values, reverse=True)
    assert values[0] > 0.95


def test_diversification_text_shows_both_volatilities_and_the_reduction() -> None:
    analysis = analysis_of(CLIENTS[1])
    result = analysis.performance.diversification
    assert result is not None
    text = diversification_text(analysis, Language.ES)

    assert fraction_text(result.weighted_volatility, Language.ES) in text
    assert fraction_text(result.portfolio_volatility, Language.ES) in text
    assert f"un {fraction_text(result.risk_reduction, Language.ES, decimals=0)}" in text
    assert 0 < result.risk_reduction < 1


def test_diversification_text_without_history() -> None:
    analysis = analysis_of(CLIENTS[0])
    missing = analysis.model_copy(
        update={"performance": analysis.performance.model_copy(update={"diversification": None})}
    )
    assert diversification_text(missing, Language.ES) == translate(
        "portfolio.page.diversification_none", Language.ES
    )


def test_performance_help_cites_the_end_date() -> None:
    analysis = analysis_of(CLIENTS[0])
    end = analysis.performance.portfolio.end
    assert end.strftime("%d/%m/%Y") in performance_help(analysis, Language.ES)


def test_repeated_holding_rows() -> None:
    analysis = analysis_of(CLIENTS[0])
    rows = repeated_holding_rows(analysis, PROVIDER, Language.ES)

    assert len(rows) == len(analysis.repeated_holdings) > 0
    for row, holding in zip(rows, analysis.repeated_holdings, strict=True):
        assert row[0] == holding.name
        assert row[1].count(", ") == len(holding.isins) - 1
        assert row[2] == format_percent(holding.portfolio_pct, Language.ES)


@pytest.mark.parametrize("lang", list(Language))
@pytest.mark.parametrize("client", CLIENTS, ids=lambda c: c.label.en)
def test_cost_rows_and_summary(client: ExampleClient, lang: Language) -> None:
    analysis = analysis_of(client)
    rows = cost_rows(analysis, PROVIDER, lang)

    assert len(rows) == len(analysis.costs) == len(analysis.weights)
    for row, cost in zip(rows, analysis.costs, strict=True):
        assert row[0] == fund_name(cost.isin, PROVIDER, lang)
        assert row[1] == translate(f"portfolio.category.{cost.category.value}", lang)
        assert row[-1] == translate(f"portfolio.cost_verdict.{cost.verdict.value}", lang)
    covered = sum(cost.verdict is CostVerdict.COVERED for cost in analysis.costs)
    unjustified = sum(cost.unjustified for cost in analysis.costs)
    assert cost_summary(analysis, lang) == translate(
        "portfolio.page.costs_summary",
        lang,
        covered=covered,
        funds=len(analysis.costs),
        unjustified=unjustified,
    )


def test_cost_rows_of_a_young_fund_say_no_data() -> None:
    analysis = analysis_of(CLIENTS[0])
    cost = analysis.costs[0].model_copy(
        update={
            "months": None,
            "net_alpha": None,
            "information_ratio": None,
            "excess_return": dict.fromkeys(analysis.costs[0].excess_return),
            "verdict": CostVerdict.NO_DATA,
        }
    )
    young = analysis.model_copy(update={"costs": (cost,)})
    [row] = cost_rows(young, PROVIDER, Language.ES)
    assert row[4:9] == ("N/D",) * 5
    assert row[9] == "Sin datos (menos de 3 años)"


def test_indicative_risk_text() -> None:
    analysis = analysis_of(CLIENTS[0])
    risk_class = analysis.risk.risk_class
    assert indicative_risk_text(analysis, Language.ES) == f"Clase {risk_class}"
    assert indicative_risk_text(analysis, Language.EN) == f"Class {risk_class}"


def test_risk_basis_text() -> None:
    analysis = analysis_of(CLIENTS[0])
    risk = analysis.risk
    assert risk.vev_pct is not None and risk.holding_years is not None
    vev = format_percent(risk.vev_pct, Language.ES)
    years = format_number(risk.holding_years, Language.ES, decimals=1)

    assert risk_basis_text(analysis, Language.ES) == (
        f"Clase de riesgo orientativa {risk.risk_class}: según la volatilidad equivalente al"
        f" VaR de la cartera, del {vev} con 60 meses de precios y un periodo de mantenimiento"
        f" de {years} años."
    )
    fallback = analysis.model_copy(
        update={
            "risk": risk.model_copy(
                update={
                    "basis": RiskBasis.MAX_FUND_SRI,
                    "vev_pct": None,
                    "months": None,
                    "holding_years": None,
                }
            )
        }
    )
    assert "does not have 60 months of history" in risk_basis_text(fallback, Language.EN)


@pytest.mark.parametrize("lang", list(Language))
def test_every_outcome_has_a_text(lang: Language) -> None:
    texts = {portfolio_outcome_text(outcome, lang) for outcome in PortfolioFitOutcome}
    assert len(texts) == len(PortfolioFitOutcome)


def test_fund_fit_rows_mark_justifiable_funds() -> None:
    fit = fit_of(CLIENTS[0])
    rows = fund_fit_rows(fit, PROVIDER, Language.ES)

    assert len(rows) == len(fit.funds)
    for row, fund in zip(rows, fit.funds, strict=True):
        assert (row[4] == "Sí") is fund.justifiable
        assert (row[3] == "—") is (not fund.fit.failed_checks)


def test_rule_items_cite_the_rule_id() -> None:
    analysis = analysis_of(CLIENTS[0])
    items = rule_items(analysis.alerts, RULES, PROVIDER, Language.EN)
    assert [rule_id for rule_id, _ in items] == [a.rule_id.value for a in analysis.alerts]


def test_ter_alert_shows_two_decimals_like_the_summary() -> None:
    analysis = analysis_of(CLIENTS[0])
    ter = next(a for a in analysis.alerts if a.rule_id is PortfolioRuleId.TER)
    [(_, message)] = rule_items([ter], RULES, PROVIDER, Language.ES)
    assert "1,65 %" in message and "1,52 %" in message


def test_profile_level_label_matches_profile_label() -> None:
    answers = Answers(
        questionnaire_version=QUESTIONNAIRE.version,
        choices=CLIENTS[0].suitability_answers or {},
    )
    profile = assess_suitability(answers, QUESTIONNAIRE).profile
    for lang in Language:
        assert profile_level_label(profile.level, lang) == profile_label(profile, lang)


# --- Manual risk check ----------------------------------------------------------------------


def test_risk_check_on_its_own_matches_the_full_fit() -> None:
    client = CLIENTS[0]
    fit = fit_of(client)
    answers = Answers(
        questionnaire_version=QUESTIONNAIRE.version, choices=client.suitability_answers or {}
    )
    level = assess_suitability(answers, QUESTIONNAIRE).profile.level

    check = risk_check(analysis_of(client).weights, PROVIDER, FIT_RULES, RULES, level)

    [full] = [c for c in fit.checks if c.rule_id is PortfolioRuleId.RISK]
    assert check == full


@pytest.mark.parametrize("level", [1, 5])
def test_risk_check_uses_the_limit_of_the_profile(level: int) -> None:
    weights = analysis_of(CLIENTS[0]).weights
    check = risk_check(weights, PROVIDER, FIT_RULES, RULES, level)
    assert check.params["max_sri"] == FIT_RULES.max_sri_by_profile[level]
    risk, limit = int(check.params["risk_class"]), int(check.params["max_sri"])
    assert check.passed is (risk <= limit)


# --- Report ---------------------------------------------------------------------------------


@pytest.mark.parametrize("lang", list(Language))
@pytest.mark.parametrize("client", CLIENTS, ids=lambda c: c.label.en)
def test_report_with_fit(client: ExampleClient, lang: Language) -> None:
    fit = fit_of(client)
    analysis = analysis_of(client)
    text = text_of(report(client, lang, fit=fit, profile_text="PERFIL-X"))

    assert text.startswith(translate("portfolio.report.title", lang).upper())
    assert client.label.get(lang) in text
    assert str(client.id) in text
    assert format_amount(analysis.total_value, lang) in text
    assert risk_basis_text(analysis, lang) in text
    assert translate("portfolio.page.fit_from_suitability", lang, profile="PERFIL-X") in text
    assert portfolio_outcome_text(fit.outcome, lang) in text
    for check in fit.failed_checks:
        assert check.rule_id.value in text
    for alert in analysis.alerts:
        assert alert.rule_id.value in text
    for isin in analysis.weights:
        assert isin in text
    assert translate("disclaimer", lang) in text
    assert (
        translate("portfolio.report.footer", lang, rules=RULES.version, fit_rules=FIT_RULES.version)
        in text
    )


@pytest.mark.parametrize("lang", list(Language))
def test_report_with_a_manual_profile(lang: Language) -> None:
    client = CLIENTS[0]
    check = risk_check(analysis_of(client).weights, PROVIDER, FIT_RULES, RULES, 3)
    profile = profile_level_label(3, lang)

    text = text_of(report(client, lang, manual_risk_check=check, profile_text=profile))

    assert translate("portfolio.report.profile_manual", lang, profile=profile) in text
    assert PortfolioRuleId.RISK.value in text
    assert translate("portfolio.report.no_fit", lang) not in text


def test_report_of_a_portfolio_without_alerts() -> None:
    # World index fund, short-term bonds and global bonds, worth 4,000, 3,500 and 2,500 euros.
    lots = []
    for isin, value in (("ZZFND0000047", 4000), ("ZZFND0000088", 3500), ("ZZFND0000104", 2500)):
        units = Decimal(value) / PROVIDER.get_fund(isin).nav
        lot = Lot(purchase_date=datetime(2023, 1, 2).date(), units=units, unit_price=Decimal(1))
        lots.append(Position(isin=isin, lots=(lot,)))
    portfolio = Portfolio(positions=tuple(lots))
    analysis = analyse_portfolio(portfolio, PROVIDER, RULES)
    assert analysis.alerts == ()

    text = text_of(report(CLIENTS[0], Language.EN, portfolio=portfolio, analysis=analysis))
    assert translate("portfolio.page.alerts_none", Language.EN) in text


@pytest.mark.parametrize("lang", list(Language))
def test_report_without_fit(lang: Language) -> None:
    text = text_of(report(CLIENTS[0], lang, client_label=None))
    assert translate("portfolio.report.no_fit", lang) in text
    assert translate("report.unnamed_client", lang) in text


@pytest.mark.parametrize("lang", list(Language))
def test_report_has_performance_risk_correlation_and_costs(lang: Language) -> None:
    client = CLIENTS[1]
    analysis = analysis_of(client)
    text = text_of(report(client, lang))

    for key in (
        "performance_title",
        "simulation_note",
        "correlation_title",
        "repeated_title",
        "costs_title",
    ):
        assert translate(f"portfolio.page.{key}", lang) in text
    months = analysis.performance.default_months
    assert (
        translate("portfolio.page.risk_period_title", lang, period=format_years(months // 12, lang))
        in text
    )
    assert diversification_text(analysis, lang) in text
    assert cost_summary(analysis, lang) in text


def test_report_of_a_single_fund_says_there_is_nothing_to_correlate() -> None:
    portfolio = single_fund_portfolio()
    analysis = analyse_portfolio(portfolio, PROVIDER, RULES)
    text = text_of(report(CLIENTS[0], Language.ES, portfolio=portfolio, analysis=analysis))
    assert translate("portfolio.page.correlation_single", Language.ES) in text
    assert translate("portfolio.page.repeated_none", Language.ES) in text


def test_report_metadata() -> None:
    reader = PdfReader(BytesIO(report(CLIENTS[0], Language.EN)))
    assert reader.metadata is not None
    assert reader.metadata.title == translate("portfolio.report.title", Language.EN)
