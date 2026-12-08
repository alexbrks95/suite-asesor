"""Tests for the tax presentation, the illustrative target and the tax PDF reports."""

from datetime import UTC, date, datetime
from decimal import Decimal
from io import BytesIO
from uuid import UUID

import pytest
from pypdf import PdfReader

from asesor_core.common.clients import load_clients
from asesor_core.common.i18n import Language, format_amount, translate
from asesor_core.portfolio.data import LocalFundDataProvider
from asesor_core.portfolio.metrics import WeightsError
from asesor_core.portfolio.model import Lot, Portfolio, Position
from asesor_core.suitability.fit import FitOutcome, assess_fit, load_fit_rules
from asesor_core.suitability.profile import Answers, SuitabilityAssessment, assess_suitability
from asesor_core.suitability.questionnaire import load_questionnaire
from asesor_core.tax.migration import (
    MoveKind,
    TargetRowError,
    illustrative_target,
    plan_migration,
    target_from_rows,
)
from asesor_core.tax.presentation import (
    DASH,
    MOVE_COLUMNS,
    SIMULATION_FINAL_COLUMNS,
    SIMULATION_YEAR_COLUMNS,
    TARGET_COLUMNS,
    TRANSFER_REQUIREMENT_RULES,
    TRANSFERABILITY_COLUMNS,
    migration_alert_items,
    migration_summary_items,
    move_rows,
    simulation_conclusion,
    simulation_final_rows,
    simulation_year_rows,
    target_rows,
    transfer_requirement_items,
    transferability_rows,
)
from asesor_core.tax.report import migration_report, transfer_simulation_report
from asesor_core.tax.savings_tax import default_tax_rules
from asesor_core.tax.simulator import SimulationInput, simulate_transfer_vs_redemption
from asesor_core.tax.transfers import is_transferable

D = Decimal
PROVIDER = LocalFundDataProvider()
RULES = default_tax_rules()
FIT_RULES = load_fit_rules()
QUESTIONNAIRE = load_questionnaire()
CLIENTS = load_clients()
MODERATE = CLIENTS[1]
MODERATE_TARGET = {"AAFND0000043": D(50), "AAFND0000100": D(30), "AAFND0000134": D(20)}
GENERATED = datetime(2026, 12, 8, 10, 30, tzinfo=UTC)
CLIENT_ID = UUID("00000000-0000-4000-8000-000000000001")


def assessment(index: int) -> SuitabilityAssessment:
    choices = CLIENTS[index].suitability_answers
    assert choices is not None
    answers = Answers(questionnaire_version=QUESTIONNAIRE.version, choices=choices)
    return assess_suitability(answers, QUESTIONNAIRE)


def moderate_portfolio() -> Portfolio:
    assert MODERATE.portfolio is not None
    return MODERATE.portfolio


def simulation(**changes: object) -> SimulationInput:
    values: dict[str, object] = {
        "initial_capital": D(10_000),
        "gross_return_pct": D(7),
        "ter_pcts": (D(0),) * 3,
        "years": 15,
        "switches": 2,
        "tax_year": 2026,
    }
    values |= changes
    return SimulationInput.model_validate(values)


def pdf_text(data: bytes) -> str:
    reader = PdfReader(BytesIO(data))
    return "\n".join(page.extract_text() for page in reader.pages)


# --- Small core additions -------------------------------------------------------------------


def test_tax_rules_lookup() -> None:
    assert RULES.rule("TAX-TRF").source.startswith("Ley 35/2006")
    with pytest.raises(KeyError):
        RULES.rule("TAX-NOPE")


def test_deferred_tax_is_what_redemption_pays_before_the_last_year() -> None:
    result = simulate_transfer_vs_redemption(simulation())
    paid = [row.tax for row in result.redemption.rows if row.switch]
    assert len(paid) == 2
    assert result.deferred_tax == sum(paid, D(0))
    assert result.deferred_tax > 0
    no_switch = simulate_transfer_vs_redemption(simulation(switches=0, ter_pcts=(D(0),)))
    assert no_switch.deferred_tax == 0


# --- Illustrative target --------------------------------------------------------------------


def test_illustrative_target_uses_suitable_switchable_funds() -> None:
    conservative = illustrative_target(assessment(0), PROVIDER, FIT_RULES, 2026)
    assert conservative == {"AAFND0000084": D(50), "AAFND0000092": D(50)}


def test_illustrative_target_can_include_funds_if_preferences_adapted() -> None:
    strict = illustrative_target(assessment(1), PROVIDER, FIT_RULES, 2026)
    assert strict == {"AAFND0000134": D(100)}
    wide = illustrative_target(assessment(1), PROVIDER, FIT_RULES, 2026, True)
    assert "AAFND0000134" in wide and len(wide) > 1
    assert sum(wide.values(), D(0)) == 100
    assert all(weight == weight.quantize(D("0.01")) for weight in wide.values())
    for isin in wide:
        fund = PROVIDER.get_fund(isin)
        assert is_transferable(fund, 2026).transferable
        assert assess_fit(assessment(1), fund, FIT_RULES).outcome in (
            FitOutcome.SUITABLE,
            FitOutcome.SUITABLE_IF_PREFERENCES_ADAPTED,
        )
    # The ETF is suitable if the client adapts their preferences, but cannot be switched to.
    assert "AAFND0000068" not in wide


def test_illustrative_target_is_empty_while_contradictions_are_pending() -> None:
    assert illustrative_target(assessment(2), PROVIDER, FIT_RULES, 2026, True) == {}


def test_illustrative_target_with_uneven_split() -> None:
    weights = illustrative_target(assessment(1), PROVIDER, FIT_RULES, 2026, True)
    shares = sorted(set(weights.values()))
    assert sum(weights.values(), D(0)) == 100
    assert len(shares) <= 2  # the first fund may take the remainder


# --- Target rows ----------------------------------------------------------------------------


def test_target_from_rows() -> None:
    rows = [("AAFND0000043", 60.0), (None, None), ("AAFND0000100", D(40))]
    assert target_from_rows(rows) == {"AAFND0000043": D(60), "AAFND0000100": D(40)}


@pytest.mark.parametrize(
    ("rows", "code"),
    [
        ([("AAFND0000043", None)], "incomplete"),
        ([(None, 100)], "incomplete"),
        ([("AAFND0000043", 50), ("AAFND0000043", 50)], "duplicate"),
    ],
)
def test_target_rows_with_errors(rows: list, code: str) -> None:
    with pytest.raises(TargetRowError) as error:
        target_from_rows(rows)
    assert error.value.code == code


@pytest.mark.parametrize("rows", [[("AAFND0000043", 90)], [], [("AAFND0000043", 0)]])
def test_target_rows_with_wrong_weights(rows: list) -> None:
    with pytest.raises(WeightsError):
        target_from_rows(rows)


# --- Simulator presentation -----------------------------------------------------------------


@pytest.mark.parametrize("lang", list(Language))
def test_simulation_rows(lang: Language) -> None:
    result = simulate_transfer_vs_redemption(simulation())
    years = simulation_year_rows(result, lang)
    assert len(years) == 15
    assert all(len(row) == len(SIMULATION_YEAR_COLUMNS) for row in years)
    assert years[0][0] == "1 (2026)"
    switches = [row for row in years if row[1] == translate("common.yes", lang)]
    assert len(switches) == 2
    assert years[-1][1] == translate("tax.simulator.final", lang)
    assert years[-1][4] == DASH and years[0][4] == DASH
    finals = simulation_final_rows(result, lang)
    assert [len(row) for row in finals] == [len(SIMULATION_FINAL_COLUMNS)] * 2
    assert finals[0][4] == format_amount(result.transfer.final_value_after_redemption, lang)


def test_simulation_conclusion_follows_the_sign() -> None:
    transfer_wins = simulate_transfer_vs_redemption(simulation())
    assert transfer_wins.difference > 0
    text = simulation_conclusion(transfer_wins, Language.ES)
    assert format_amount(transfer_wins.difference, Language.ES) in text
    assert "traspasar deja" in text

    flat = simulate_transfer_vs_redemption(simulation(gross_return_pct=D(0)))
    assert flat.difference == 0
    assert simulation_conclusion(flat, Language.EN) == translate(
        "tax.simulator.conclusion_equal", Language.EN
    )


def test_simulation_conclusion_when_redemption_wins() -> None:
    # Small gains at each change can cost less than one large gain at the end (brackets).
    params = simulation(
        initial_capital=D(150_000), years=5, switches=4, ter_pcts=(D(0),) * 5,
        gross_return_pct=D(3),
    )  # fmt: skip
    result = simulate_transfer_vs_redemption(params)
    assert result.difference < 0
    text = simulation_conclusion(result, Language.EN)
    assert "redeeming and reinvesting leaves" in text
    assert format_amount(-result.difference, Language.EN) in text


@pytest.mark.parametrize("lang", list(Language))
def test_transfer_requirements_and_funds(lang: Language) -> None:
    items = transfer_requirement_items(RULES, lang)
    assert [rule_id for rule_id, _ in items] == list(TRANSFER_REQUIREMENT_RULES)
    assert all(text for _, text in items)
    rows = transferability_rows(PROVIDER, 2026, lang)
    assert len(rows) == len(PROVIDER.list_funds())
    assert all(len(row) == len(TRANSFERABILITY_COLUMNS) for row in rows)
    by_isin = {row[1]: row for row in rows}
    assert by_isin["AAFND0000043"][2:] == (translate("common.yes", lang), DASH)
    assert "TAX-TRF-ETF" in by_isin["AAFND0000068"][3]


# --- Migration presentation -----------------------------------------------------------------


@pytest.mark.parametrize("lang", list(Language))
def test_migration_rows(lang: Language) -> None:
    plan = plan_migration(moderate_portfolio(), MODERATE_TARGET, PROVIDER, 2026)
    targets = target_rows(plan.target_weights, plan.total_value, PROVIDER, 2026, lang)
    assert len(targets) == 3 and all(len(row) == len(TARGET_COLUMNS) for row in targets)
    assert targets[0][3] == format_amount(plan.total_value / 2, lang)

    moves = move_rows(plan, PROVIDER, lang)
    assert len(moves) == len(plan.moves)
    assert all(len(row) == len(MOVE_COLUMNS) for row in moves)
    kinds = [translate(f"tax.move.{m.kind.value}", lang) for m in plan.moves]
    assert [row[0] for row in moves] == kinds
    sale = moves[[m.kind for m in plan.moves].index(MoveKind.SALE)]
    assert sale[2] == DASH and sale[5] == translate("tax.treatment.sale", lang)

    summary = dict(migration_summary_items(plan, lang))
    assert summary[translate("tax.migration.tax", lang)] == format_amount(plan.tax, lang)
    assert translate("tax.migration.pending_losses", lang) not in summary
    alerts = migration_alert_items(plan, PROVIDER, lang)
    assert len(alerts) == len(plan.alerts) == 1
    assert "TAX-TRF-ETF" in alerts[0][1]


def test_migration_rows_with_deferred_loss_and_pending_losses() -> None:
    current = Portfolio(
        positions=(
            Position(
                isin="AAFND0000118",
                lots=(
                    Lot(purchase_date=date(2020, 1, 10), units=D(6), unit_price=D(250)),
                    Lot(purchase_date=date(2026, 10, 15), units=D(4), unit_price=D(190)),
                ),
            ),
        )
    )
    plan = plan_migration(current, {"AAFND0000118": D(40), "AAFND0000076": D(60)}, PROVIDER, 2026)
    sale = next(m for m in plan.moves if m.kind is MoveKind.SALE)
    assert sale.deferred_loss < 0
    rows = move_rows(plan, PROVIDER, Language.ES)
    assert format_amount(-sale.deferred_loss, Language.ES) in rows[plan.moves.index(sale)][5]
    summary = dict(migration_summary_items(plan, Language.ES))
    assert translate("tax.migration.pending_losses", Language.ES) in summary


# --- PDF reports ----------------------------------------------------------------------------


@pytest.mark.parametrize("lang", list(Language))
def test_transfer_simulation_report(lang: Language) -> None:
    result = simulate_transfer_vs_redemption(simulation(other_savings_income=D(3000)))
    data = transfer_simulation_report(result, lang, generated_at=GENERATED)
    assert data.startswith(b"%PDF")
    text = pdf_text(data)
    assert translate("tax.simulator.report_title", lang) in text
    assert translate("disclaimer", lang) in text
    for rule_id in TRANSFER_REQUIREMENT_RULES:
        assert rule_id in text
    assert format_amount(result.difference, lang).replace(" ", " ") in text.replace(" ", " ")
    assert "(€)" not in text  # the values already carry the unit
    assert "(%)" not in text


@pytest.mark.parametrize("lang", list(Language))
def test_migration_report(lang: Language) -> None:
    plan = plan_migration(moderate_portfolio(), MODERATE_TARGET, PROVIDER, 2026)
    data = migration_report(
        plan=plan,
        current=moderate_portfolio(),
        provider=PROVIDER,
        client_id=CLIENT_ID,
        lang=lang,
        client_label=MODERATE.label.get(lang),
        other_savings_income_text=format_amount(D(0), lang),
        generated_at=GENERATED,
    )
    text = pdf_text(data).replace(" ", " ")
    assert translate("tax.migration.report_title", lang) in text
    assert translate("tax.migration.illustrative", lang) in text
    assert str(CLIENT_ID) in text
    assert format_amount(plan.tax, lang).replace(" ", " ") in text
    assert "TAX-TRF-ETF" in text
    assert "(€)" not in text


def test_migration_report_without_alerts_or_client_label() -> None:
    plan = plan_migration(moderate_portfolio(), {"AAFND0000043": D(100)}, PROVIDER, 2026)
    plan = plan.model_copy(update={"alerts": ()})
    text = pdf_text(
        migration_report(
            plan=plan,
            current=moderate_portfolio(),
            provider=PROVIDER,
            client_id=CLIENT_ID,
            lang=Language.EN,
        )
    )
    assert translate("tax.migration.alerts_none", Language.EN) in text
    assert translate("report.unnamed_client", Language.EN) in text
