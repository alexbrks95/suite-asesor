"""Tests for the whole portfolio analysis, its presentation and the PDF report."""

from datetime import UTC, datetime
from decimal import Decimal
from io import BytesIO

import pytest
from pypdf import PdfReader

from asesor_core.common.clients import ExampleClient, load_clients
from asesor_core.common.i18n import Language, format_amount, format_percent, translate
from asesor_core.portfolio.analysis import PortfolioAnalysis, analyse_portfolio
from asesor_core.portfolio.data import LocalFundDataProvider
from asesor_core.portfolio.fit import (
    PortfolioFit,
    PortfolioFitOutcome,
    RiskBasis,
    assess_portfolio_fit,
    risk_check,
)
from asesor_core.portfolio.metrics import portfolio_weights
from asesor_core.portfolio.model import Lot, Portfolio, Position
from asesor_core.portfolio.presentation import (
    fee_rows,
    fund_fit_rows,
    indicative_risk_text,
    lot_rows,
    overlap_rows,
    portfolio_outcome_text,
    position_rows,
    region_rows,
    risk_basis_text,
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
    n = len(analysis.weights)
    assert len(analysis.overlaps) == n * (n - 1) // 2


def test_single_fund_has_no_overlap() -> None:
    analysis = analyse_portfolio(single_fund_portfolio(), PROVIDER, RULES)
    assert analysis.overlaps == ()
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
def test_exposure_overlap_and_fee_rows(lang: Language) -> None:
    analysis = analysis_of(CLIENTS[0])

    assert [label for label, _ in region_rows(analysis, lang)] == [
        translate(f"portfolio.region.{region.value}", lang) for region in analysis.regions
    ]
    assert len(sector_rows(analysis, lang)) == len(analysis.sectors)
    assert len(overlap_rows(analysis, PROVIDER, lang)) == len(analysis.overlaps)
    fees = fee_rows(analysis, lang)
    assert len(fees) == len(analysis.fees.horizons)
    last = analysis.fees.horizons[-1]
    assert fees[-1][1:] == (
        format_amount(last.value_with_costs, lang),
        format_amount(last.value_reference, lang),
        format_amount(last.cost_vs_reference, lang),
        format_amount(last.fee_cost, lang),
    )


def test_indicative_risk_text() -> None:
    analysis = analysis_of(CLIENTS[0])
    risk_class = analysis.risk.risk_class
    assert indicative_risk_text(analysis, Language.ES) == f"Clase {risk_class}"
    assert indicative_risk_text(analysis, Language.EN) == f"Class {risk_class}"


def test_risk_basis_text() -> None:
    analysis = analysis_of(CLIENTS[0])
    assert analysis.risk.volatility_pct is not None
    volatility = format_percent(analysis.risk.volatility_pct, Language.ES)

    assert risk_basis_text(analysis, Language.ES) == (
        f"Clase de riesgo orientativa {analysis.risk.risk_class}: según la volatilidad"
        f" anualizada de la cartera, del {volatility} en 60 meses."
    )
    fallback = analysis.model_copy(
        update={
            "risk": analysis.risk.model_copy(
                update={"basis": RiskBasis.MAX_FUND_SRI, "volatility_pct": None, "months": None}
            )
        }
    )
    assert "does not have 36 months of history" in risk_basis_text(fallback, Language.EN)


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
    assert "1,65 %" in message and "1,40 %" in message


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


def test_report_of_a_single_fund_says_there_is_no_overlap() -> None:
    portfolio = single_fund_portfolio()
    analysis = analyse_portfolio(portfolio, PROVIDER, RULES)
    text = text_of(report(CLIENTS[0], Language.ES, portfolio=portfolio, analysis=analysis))
    assert translate("portfolio.page.overlap_single", Language.ES) in text


def test_report_metadata() -> None:
    reader = PdfReader(BytesIO(report(CLIENTS[0], Language.EN)))
    assert reader.metadata is not None
    assert reader.metadata.title == translate("portfolio.report.title", Language.EN)
