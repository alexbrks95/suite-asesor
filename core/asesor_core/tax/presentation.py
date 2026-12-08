"""User-facing explanation of the tax results, shared by the app and the PDF reports.

These functions only turn results into translated text: labels from the catalogues, amounts
and percentages formatted for the language, and rule texts. They take no decisions; the logic
stays in `simulator.py`, `transfers.py` and `migration.py`.
"""

from collections.abc import Mapping
from decimal import Decimal

from asesor_core.common.i18n import Language, format_amount, format_percent, translate
from asesor_core.portfolio.data import FundDataProvider
from asesor_core.tax.migration import (
    MigrationPlan,
    MoveKind,
    migration_alert_text,
)
from asesor_core.tax.savings_tax import (
    FIFO_RULE,
    TRANSFER_ETF_RULE,
    TRANSFER_ETF_TRANSITIONAL_RULE,
    TRANSFER_RULE,
    TaxRules,
)
from asesor_core.tax.simulator import Scenario, ScenarioResult, SimulationResult
from asesor_core.tax.transfers import is_transferable, transfer_reason_text

Row = tuple[str, ...]

DASH = "—"
TRANSFER_REQUIREMENT_RULES = (
    TRANSFER_RULE,
    TRANSFER_ETF_RULE,
    TRANSFER_ETF_TRANSITIONAL_RULE,
    FIFO_RULE,
)
SIMULATION_YEAR_COLUMNS = ("year", "switch", "value_transfer", "value_redemption", "gain", "tax")
SIMULATION_FINAL_COLUMNS = ("scenario", "contributed", "before", "tax_paid", "after")
TRANSFERABILITY_COLUMNS = ("fund", "isin", "transferable", "reasons")
TARGET_COLUMNS = ("fund", "isin", "weight", "amount", "transferable")
MOVE_COLUMNS = ("move", "origin", "destination", "amount", "gain", "treatment")


def _tr(key: str, lang: Language, **params: object) -> str:
    return translate(key, lang, **params)


def _yes_no(value: bool, lang: Language) -> str:
    return _tr("common.yes" if value else "common.no", lang)


def _fund(isin: str | None, provider: FundDataProvider, lang: Language) -> str:
    return provider.get_fund(isin).name.get(lang) if isin else DASH


# --- Transfer simulator ---------------------------------------------------------------------


def scenario_name(scenario: Scenario, lang: Language) -> str:
    return _tr(f"tax.scenario.{scenario.value}", lang)


def simulation_year_rows(result: SimulationResult, lang: Language) -> list[Row]:
    """Per year: year (tax year), switch, value of A and of B, gain realised and tax in B.

    Values are at the end of the year, before any redemption; the final redemption of both
    scenarios is in `simulation_final_rows`.
    """
    rows = []
    for a, b in zip(result.transfer.rows, result.redemption.rows, strict=True):
        last = a.year == result.input.years
        rows.append(
            (
                f"{a.year} ({a.tax_year})",
                _yes_no(a.switch, lang) if not last else _tr("tax.simulator.final", lang),
                format_amount(a.value, lang),
                format_amount(b.value, lang),
                DASH if last or not b.switch else format_amount(b.gain, lang),
                DASH if last or not b.switch else format_amount(b.tax, lang),
            )
        )
    return rows


def simulation_final_rows(result: SimulationResult, lang: Language) -> list[Row]:
    """Per scenario: contributed, value before the final redemption, every tax paid, after."""

    def row(scenario: ScenarioResult) -> Row:
        return (
            scenario_name(scenario.scenario, lang),
            format_amount(scenario.contributed, lang),
            format_amount(scenario.final_value_before_redemption, lang),
            format_amount(scenario.total_tax, lang),
            format_amount(scenario.final_value_after_redemption, lang),
        )

    return [row(result.transfer), row(result.redemption)]


def simulation_conclusion(result: SimulationResult, lang: Language) -> str:
    """Which scenario leaves more after the final redemption, and by how much."""
    difference = result.difference
    if difference == 0:
        return _tr("tax.simulator.conclusion_equal", lang)
    key = "conclusion_transfer" if difference > 0 else "conclusion_redemption"
    pct = result.difference_pct
    return _tr(
        f"tax.simulator.{key}",
        lang,
        amount=format_amount(abs(difference), lang),
        pct=format_percent(abs(pct), lang) if pct is not None else DASH,
    )


def transfer_requirement_items(rules: TaxRules, lang: Language) -> list[tuple[str, str]]:
    """(rule id, description) of the rules that decide whether a fund can be switched."""
    return [
        (rule_id, rules.rule(rule_id).description.get(lang))
        for rule_id in TRANSFER_REQUIREMENT_RULES
    ]


def transferability_rows(
    provider: FundDataProvider, tax_year: int, lang: Language, rules: TaxRules | None = None
) -> list[Row]:
    """(fund, ISIN, can be switched, reasons) for every fund of the provider."""
    rows = []
    for fund in provider.list_funds():
        result = is_transferable(fund, tax_year, rules)
        reasons = " ".join(transfer_reason_text(reason, lang) for reason in result.reasons)
        rows.append(
            (
                fund.name.get(lang),
                fund.isin,
                _yes_no(result.transferable, lang),
                reasons or DASH,
            )
        )
    return rows


# --- Migration plan -------------------------------------------------------------------------


def target_rows(
    weights: Mapping[str, Decimal],
    total_value: Decimal,
    provider: FundDataProvider,
    tax_year: int,
    lang: Language,
    rules: TaxRules | None = None,
) -> list[Row]:
    """(fund, ISIN, weight, amount, can be switched to) for each fund of the target."""
    total_weight = sum(weights.values(), Decimal(0))
    return [
        (
            _fund(isin, provider, lang),
            isin,
            format_percent(weight, lang, decimals=2),
            format_amount(total_value * weight / total_weight, lang),
            _yes_no(is_transferable(provider.get_fund(isin), tax_year, rules).transferable, lang),
        )
        for isin, weight in weights.items()
    ]


def move_kind_text(kind: MoveKind, lang: Language) -> str:
    return _tr(f"tax.move.{kind.value}", lang)


def move_rows(plan: MigrationPlan, provider: FundDataProvider, lang: Language) -> list[Row]:
    """(move, origin, destination, amount, gain or loss, tax treatment) for each move."""
    rows = []
    for move in plan.moves:
        gain = move.gain
        if move.kind is MoveKind.TRANSFER:
            treatment = _tr("tax.treatment.transfer", lang)
        elif move.kind is MoveKind.SALE and move.deferred_loss < 0:
            treatment = _tr(
                "tax.treatment.sale_deferred", lang, loss=format_amount(-move.deferred_loss, lang)
            )
        elif move.kind is MoveKind.SALE:
            treatment = _tr("tax.treatment.sale", lang)
        else:
            treatment = DASH
        rows.append(
            (
                move_kind_text(move.kind, lang),
                _fund(move.origin_isin, provider, lang),
                _fund(move.destination_isin, provider, lang),
                format_amount(move.amount, lang),
                DASH if gain is None else format_amount(gain, lang),
                treatment,
            )
        )
    return rows


def migration_summary_items(plan: MigrationPlan, lang: Language) -> list[tuple[str, str]]:
    """(label, value) of the plan's totals: value moved, gains, tax and tax avoided."""

    def moved(kind: MoveKind) -> Decimal:
        return sum((move.amount for move in plan.moves_of(kind)), Decimal(0))

    pending = sum((loss.amount for loss in plan.pending_losses), Decimal(0))
    items = [
        ("total_value", plan.total_value),
        ("kept", moved(MoveKind.KEEP)),
        ("transferred", moved(MoveKind.TRANSFER)),
        ("sold", moved(MoveKind.SALE)),
        ("realised_gain", plan.realised_gain),
        ("tax", plan.tax),
        ("tax_if_all_sold", plan.tax_if_all_sold),
        ("tax_avoided", plan.tax_avoided),
    ]
    if pending:
        items.append(("pending_losses", pending))
    return [(_tr(f"tax.migration.{key}", lang), format_amount(value, lang)) for key, value in items]


def migration_alert_items(
    plan: MigrationPlan, provider: FundDataProvider, lang: Language
) -> list[tuple[str, str]]:
    """The plan's alerts as bullet items: the text already cites the rule."""
    return [("", migration_alert_text(alert, provider, lang)) for alert in plan.alerts]
