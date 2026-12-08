"""PDF reports of the tax module: the transfer simulation and the migration plan.

The same results the app shows, in the chosen language. Charts become tables and bars (no
images). They add no logic of their own.
"""

import re
from datetime import UTC, datetime
from uuid import UUID

from asesor_core.common.i18n import (
    Language,
    format_amount,
    format_date,
    format_percent,
    translate,
)
from asesor_core.common.pdf import ReportPDF, format_datetime
from asesor_core.portfolio.data import FundDataProvider
from asesor_core.portfolio.model import Portfolio
from asesor_core.portfolio.presentation import lot_rows
from asesor_core.tax.migration import MigrationPlan
from asesor_core.tax.presentation import (
    MOVE_COLUMNS,
    SIMULATION_FINAL_COLUMNS,
    SIMULATION_YEAR_COLUMNS,
    TARGET_COLUMNS,
    migration_alert_items,
    migration_summary_items,
    move_rows,
    scenario_name,
    simulation_conclusion,
    simulation_final_rows,
    simulation_year_rows,
    target_rows,
    transfer_requirement_items,
)
from asesor_core.tax.savings_tax import TaxRules, default_tax_rules
from asesor_core.tax.simulator import SimulationResult


def _column(key: str, lang: Language) -> str:
    return translate(f"tax.column.{key}", lang)


_UNIT_SUFFIX = re.compile(r"\s*\((?:€|%)\)$")


def _label(key: str, lang: Language) -> str:
    """A form label without its unit: in the report the value already shows it."""
    return _UNIT_SUFFIX.sub("", translate(key, lang))


def transfer_simulation_report(
    result: SimulationResult,
    lang: Language,
    rules: TaxRules | None = None,
    generated_at: datetime | None = None,
) -> bytes:
    """The transfer-versus-redemption simulation as PDF bytes."""
    rules = rules or default_tax_rules()

    def tr(key: str, **params: object) -> str:
        return translate(key, lang, **params)

    generated_at = generated_at or datetime.now(UTC)
    title = tr("tax.simulator.report_title")
    pdf = ReportPDF(
        title,
        lang,
        footer_note=tr("tax.report.footer", rules=rules.version),
        generated_at=generated_at,
    )
    params = result.input
    pdf.title_block(title, tr("tax.simulator.report_subtitle"))
    pdf.key_values(
        [
            (tr("report.generated"), format_datetime(generated_at, lang)),
            (
                _label("tax.simulator.initial_capital", lang),
                format_amount(params.initial_capital, lang),
            ),
            (
                _label("tax.simulator.yearly_contribution", lang),
                format_amount(params.yearly_contribution, lang),
            ),
            (
                _label("tax.simulator.gross_return", lang),
                format_percent(params.gross_return_pct, lang),
            ),
            (
                _label("tax.simulator.ter", lang),
                format_percent(params.ter_pcts[0], lang, decimals=2),
            ),
            (tr("tax.simulator.years"), str(params.years)),
            (tr("tax.simulator.switches"), str(params.switches)),
            (tr("tax.simulator.tax_year"), str(params.tax_year)),
            (
                _label("tax.simulator.other_income", lang),
                format_amount(params.other_savings_income, lang),
            ),
        ],
        key_width=70,
    )

    pdf.heading(tr("tax.simulator.result_title"))
    pdf.notice(simulation_conclusion(result, lang))
    pdf.key_values(
        [
            (tr("tax.simulator.card_saving"), format_amount(result.difference, lang)),
            (tr("tax.simulator.card_deferred"), format_amount(result.deferred_tax, lang)),
            (
                tr("tax.simulator.card_final"),
                format_amount(result.transfer.final_value_after_redemption, lang),
            ),
        ],
        key_width=70,
    )
    pdf.data_table(
        [_column(c, lang) for c in SIMULATION_FINAL_COLUMNS],
        simulation_final_rows(result, lang),
        col_widths=(42, 33, 33, 33, 33),
    )
    largest = max(
        result.transfer.final_value_after_redemption,
        result.redemption.final_value_after_redemption,
    )
    if largest > 0:
        pdf.subheading(tr("tax.simulator.after_redemption_title"), keep=25)
        pdf.bar_rows(
            [
                (
                    scenario_name(scenario.scenario, lang),
                    float(scenario.final_value_after_redemption / largest),
                    format_amount(scenario.final_value_after_redemption, lang),
                )
                for scenario in (result.transfer, result.redemption)
            ],
            label_width=50,
        )

    pdf.heading(tr("tax.simulator.yearly_title"), keep=60)
    pdf.paragraph(tr("tax.simulator.yearly_help"), muted=True)
    pdf.data_table(
        [_column(c, lang) for c in SIMULATION_YEAR_COLUMNS],
        simulation_year_rows(result, lang),
        col_widths=(22, 22, 34, 34, 31, 31),
    )

    pdf.heading(tr("tax.simulator.when_title"))
    pdf.paragraph(tr("tax.simulator.when_intro"))
    pdf.bullets(transfer_requirement_items(rules, lang))

    pdf.heading(tr("tax.report.method_title"))
    pdf.bullets([("", tr(f"tax.simulator.method_{n}")) for n in range(1, 5)])
    return pdf.render()


def migration_report(
    *,
    plan: MigrationPlan,
    current: Portfolio,
    provider: FundDataProvider,
    client_id: UUID,
    lang: Language,
    client_label: str | None = None,
    other_savings_income_text: str | None = None,
    rules: TaxRules | None = None,
    generated_at: datetime | None = None,
) -> bytes:
    """The migration plan of a client's portfolio as PDF bytes."""
    rules = rules or default_tax_rules()

    def tr(key: str, **params: object) -> str:
        return translate(key, lang, **params)

    generated_at = generated_at or datetime.now(UTC)
    title = tr("tax.migration.report_title")
    pdf = ReportPDF(
        title,
        lang,
        footer_note=tr("tax.report.footer", rules=rules.version),
        generated_at=generated_at,
    )
    pdf.title_block(title, client_label or tr("report.unnamed_client"))
    details = [
        (tr("report.pseudonym"), str(client_id)),
        (tr("report.generated"), format_datetime(generated_at, lang)),
        (tr("tax.migration.tax_year"), str(plan.tax_year)),
        (tr("tax.migration.values_date"), format_date(plan.on, lang)),
    ]
    if other_savings_income_text:
        details.append((_label("tax.migration.other_income", lang), other_savings_income_text))
    pdf.key_values(details, key_width=70)
    pdf.notice(tr("tax.migration.illustrative"))

    pdf.heading(tr("tax.migration.current_title"))
    pdf.data_table(
        [
            _label(f"portfolio.page.column.{c}", lang)
            for c in ("fund", "purchase_date", "units", "unit_price")
        ],
        lot_rows(current, provider, lang),
        col_widths=(74, 32, 32, 36),
    )

    pdf.heading(tr("tax.migration.target_title"))
    pdf.data_table(
        [_column(c, lang) for c in TARGET_COLUMNS],
        target_rows(plan.target_weights, plan.total_value, provider, plan.tax_year, lang, rules),
        col_widths=(62, 30, 22, 34, 26),
    )

    pdf.heading(tr("tax.migration.moves_title"), keep=60)
    pdf.paragraph(tr("tax.migration.moves_help"), muted=True)
    pdf.data_table(
        [_column(c, lang) for c in MOVE_COLUMNS],
        move_rows(plan, provider, lang),
        col_widths=(20, 38, 38, 26, 24, 28),
    )

    pdf.heading(tr("tax.migration.cost_title"))
    pdf.key_values(migration_summary_items(plan, lang), key_width=80)
    pdf.paragraph(tr("tax.migration.cost_help"), muted=True)

    pdf.heading(tr("tax.migration.alerts_title"))
    alerts = migration_alert_items(plan, provider, lang)
    if alerts:
        pdf.bullets(alerts)
    else:
        pdf.paragraph(tr("tax.migration.alerts_none"))

    pdf.heading(tr("tax.report.method_title"))
    pdf.bullets([("", tr(f"tax.migration.method_{n}")) for n in range(1, 5)])
    return pdf.render()
