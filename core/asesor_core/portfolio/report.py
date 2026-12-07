"""Portfolio analysis report in PDF.

The same results the app shows, in the chosen language: summary, positions and lots,
performance and risk, exposure, correlation and repeated holdings, costs and whether each fund
earns them, the fit with the client and the alerts. Charts become tables and bars (no images).
It adds no logic of its own.
"""

from datetime import UTC, datetime
from uuid import UUID

from asesor_core.common.i18n import (
    Language,
    format_amount,
    format_date,
    format_percent,
    format_years,
    translate,
)
from asesor_core.common.pdf import ReportPDF, format_datetime
from asesor_core.portfolio.analysis import PortfolioAnalysis
from asesor_core.portfolio.data import FundDataProvider
from asesor_core.portfolio.fit import PortfolioCheck, PortfolioFit
from asesor_core.portfolio.model import Portfolio
from asesor_core.portfolio.presentation import (
    RISK_COLUMNS,
    correlation_help,
    correlation_rows,
    cost_rows,
    cost_summary,
    diversification_text,
    fee_rows,
    fees_help,
    fit_shares_text,
    fund_fit_rows,
    indicative_risk_text,
    lot_rows,
    performance_help,
    portfolio_outcome_text,
    position_rows,
    repeated_holding_rows,
    return_rows,
    risk_basis_text,
    risk_rows,
    rule_items,
)
from asesor_core.portfolio.rules import PortfolioRules
from asesor_core.suitability.fit import FitRules


def portfolio_report(
    *,
    portfolio: Portfolio,
    analysis: PortfolioAnalysis,
    provider: FundDataProvider,
    rules: PortfolioRules,
    fit_rules: FitRules,
    client_id: UUID,
    lang: Language,
    client_label: str | None = None,
    fit: PortfolioFit | None = None,
    profile_text: str | None = None,
    manual_risk_check: PortfolioCheck | None = None,
    generated_at: datetime | None = None,
) -> bytes:
    """The portfolio analysis report as PDF bytes.

    Pass `fit` when the client has a complete suitability assessment; otherwise, optionally,
    `manual_risk_check` for a profile chosen by hand. `profile_text` names the profile.
    """

    def tr(key: str, **params: object) -> str:
        return translate(key, lang, **params)

    generated_at = generated_at or datetime.now(UTC)
    note = tr("portfolio.report.footer", rules=rules.version, fit_rules=fit_rules.version)
    title = tr("portfolio.report.title")
    pdf = ReportPDF(title, lang, footer_note=note, generated_at=generated_at)

    # --- Identification and summary ---------------------------------------------------------
    pdf.title_block(title, client_label or tr("report.unnamed_client"))
    nav_dates = {provider.get_fund(isin).nav_date for isin in analysis.weights}
    pdf.key_values(
        [
            (tr("report.pseudonym"), str(client_id)),
            (tr("report.generated"), format_datetime(generated_at, lang)),
            (tr("portfolio.page.value"), format_amount(analysis.total_value, lang)),
            (tr("portfolio.page.ter"), format_percent(analysis.ter_pct, lang, decimals=2)),
            (tr("portfolio.page.risk"), indicative_risk_text(analysis, lang)),
            (tr("portfolio.page.funds"), str(len(analysis.weights))),
        ]
    )
    pdf.paragraph(tr("portfolio.page.nav_date", date=format_date(max(nav_dates), lang)), muted=True)
    pdf.paragraph(risk_basis_text(analysis, lang), muted=True)
    pdf.paragraph(tr("portfolio.report.illustrative"), muted=True)

    def column(name: str) -> str:
        return tr(f"portfolio.page.column.{name}")

    # --- Positions --------------------------------------------------------------------------
    pdf.heading(tr("portfolio.page.positions_title"))
    pdf.data_table(
        [column(c) for c in ("fund", "isin", "value", "weight", "ter", "sri")],
        position_rows(analysis, provider, lang),
        col_widths=(62, 28, 28, 20, 18, 18),
    )
    pdf.subheading(tr("portfolio.report.lots_title"))
    pdf.data_table(
        [column(c) for c in ("fund", "purchase_date", "units", "unit_price")],
        lot_rows(portfolio, provider, lang),
        col_widths=(74, 32, 32, 36),
    )

    # --- Performance and risk ---------------------------------------------------------------
    pdf.heading(tr("portfolio.page.performance_title"), keep=70)
    pdf.paragraph(performance_help(analysis, lang), muted=True)
    pdf.data_table(
        [column(c) for c in ("series", "ytd", "y1", "y3", "y5", "y10")],
        return_rows(analysis, provider, lang),
        col_widths=(54, 24, 24, 24, 24, 24),
    )
    pdf.paragraph(tr("portfolio.page.simulation_note"), muted=True)
    months = analysis.performance.default_months
    pdf.heading(
        tr("portfolio.page.risk_period_title", period=format_years(months // 12, lang)), keep=70
    )
    pdf.paragraph(tr("portfolio.page.risk_help"), muted=True)
    pdf.data_table(
        [column("series"), *(column(c) for c in RISK_COLUMNS)],
        risk_rows(analysis, provider, lang, months),
        col_widths=(41, 19, 19, 19, 19, 19, 19, 19),
    )

    # --- Exposure ---------------------------------------------------------------------------
    pdf.heading(tr("portfolio.page.exposure_title"))
    pdf.paragraph(tr("portfolio.page.exposure_help"), muted=True)
    for chart, exposure, prefix in (
        ("region_chart", analysis.regions, "region"),
        ("sector_chart", analysis.sectors, "sector"),
    ):
        # Keep the label with all its bars: one bar is about 6 mm high.
        pdf.subheading(tr(f"portfolio.page.{chart}"), keep=8 + 6 * len(exposure))
        largest = float(max(exposure.values()))
        pdf.bar_rows(
            [
                (
                    tr(f"portfolio.{prefix}.{key.value}"),
                    float(share) / largest,
                    format_percent(share, lang),
                )
                for key, share in exposure.items()
            ]
        )

    # --- Correlation and repeated holdings --------------------------------------------------
    pdf.heading(tr("portfolio.page.correlation_title"), keep=70)
    if len(analysis.performance.correlations.isins) < 2:
        pdf.paragraph(tr("portfolio.page.correlation_single"))
    else:
        pdf.paragraph(correlation_help(analysis, lang), muted=True)
        pdf.data_table(
            [column(c) for c in ("fund_a", "fund_b", "correlation")],
            correlation_rows(analysis, provider, lang),
            col_widths=(70, 70, 34),
        )
        pdf.paragraph(diversification_text(analysis, lang))
    pdf.subheading(tr("portfolio.page.repeated_title"), keep=50)
    pdf.paragraph(tr("portfolio.page.repeated_help"), muted=True)
    repeated = repeated_holding_rows(analysis, provider, lang)
    if repeated:
        pdf.data_table(
            [column(c) for c in ("holding", "holding_funds", "portfolio_share")],
            repeated,
            col_widths=(44, 100, 30),
        )
    else:
        pdf.paragraph(tr("portfolio.page.repeated_none"))

    # --- Fees -------------------------------------------------------------------------------
    pdf.heading(tr("portfolio.page.fees_title"))
    pdf.paragraph(fees_help(analysis, lang), muted=True)
    pdf.data_table(
        [
            column(c)
            for c in ("horizon", "with_costs", "reference_costs", "cost_vs_reference", "cost")
        ],
        fee_rows(analysis, lang),
        col_widths=(22, 38, 38, 38, 38),
    )
    if analysis.fees.cheaper_than_reference:
        pdf.paragraph(tr("portfolio.page.fees_cheaper"), muted=True)
    pdf.subheading(tr("portfolio.page.costs_title"), keep=80)
    pdf.paragraph(tr("portfolio.page.costs_help"), muted=True)
    pdf.data_table(
        [
            column(c)
            for c in (
                "fund",
                "category",
                "ter",
                "typical_ter",
                "net_alpha",
                "window",
                "vs_index_3y",
                "vs_index_5y",
                "information_ratio",
                "covers_cost",
            )
        ],
        cost_rows(analysis, provider, lang),
        col_widths=(34, 18, 14, 14, 16, 14, 17, 17, 14, 16),
    )
    pdf.paragraph(cost_summary(analysis, lang))

    # --- Fit --------------------------------------------------------------------------------
    pdf.heading(tr("portfolio.page.fit_title"))
    pdf.paragraph(tr("portfolio.page.fit_intro"), muted=True)
    if fit is not None:
        if profile_text:
            pdf.paragraph(tr("portfolio.page.fit_from_suitability", profile=profile_text))
        pdf.notice(portfolio_outcome_text(fit.outcome, lang))
        pdf.paragraph(fit_shares_text(fit, lang))
        if fit.failed_checks:
            pdf.bullets(rule_items(fit.failed_checks, rules, provider, lang))
        pdf.subheading(tr("portfolio.page.fit_funds_title"))
        pdf.data_table(
            [column(c) for c in ("fund", "weight", "outcome", "failed_rules", "justifiable")],
            fund_fit_rows(fit, provider, lang),
            col_widths=(52, 18, 36, 40, 28),
        )
    elif manual_risk_check is not None:
        pdf.paragraph(tr("portfolio.report.profile_manual", profile=profile_text or "—"))
        pdf.bullets(rule_items([manual_risk_check], rules, provider, lang))
    else:
        pdf.paragraph(tr("portfolio.report.no_fit"))

    # --- Alerts -----------------------------------------------------------------------------
    pdf.heading(tr("portfolio.page.alerts_title"))
    if analysis.alerts:
        pdf.bullets(rule_items(analysis.alerts, rules, provider, lang))
    else:
        pdf.paragraph(tr("portfolio.page.alerts_none"))

    # --- Method -----------------------------------------------------------------------------
    pdf.heading(tr("portfolio.report.method_title"))
    pdf.bullets(
        [
            ("", tr("portfolio.report.method_values")),
            ("", tr("portfolio.report.method_repeated")),
            ("", tr("portfolio.report.method_statistics")),
            ("", tr("portfolio.page.risk_note")),
        ]
    )

    return pdf.render()
