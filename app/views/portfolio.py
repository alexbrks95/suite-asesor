"""Portfolio page: the client's current portfolio, its analysis, its fit and the PDF report."""

import math
from datetime import date, datetime

import pandas as pd
import streamlit as st

import charts
import loaders
import state
from asesor_core.common.i18n import (
    Language,
    format_amount,
    format_date,
    format_percent,
    format_years,
)
from asesor_core.portfolio.analysis import PortfolioAnalysis, analyse_portfolio
from asesor_core.portfolio.fit import (
    PortfolioCheck,
    PortfolioFit,
    PortfolioFitOutcome,
    assess_portfolio_fit,
    risk_check,
)
from asesor_core.portfolio.model import LotRow, LotRowError, Portfolio, portfolio_from_rows
from asesor_core.portfolio.performance import RISK_MONTHS
from asesor_core.portfolio.presentation import (
    RISK_COLUMNS,
    correlation_help,
    cost_rows,
    cost_summary,
    diversification_text,
    fee_rows,
    fees_help,
    fit_shares_text,
    fund_fit_rows,
    fund_name,
    indicative_risk_text,
    performance_help,
    portfolio_outcome_text,
    position_rows,
    repeated_holding_rows,
    return_rows,
    risk_basis_text,
    risk_rows,
    rule_items,
)
from asesor_core.portfolio.report import portfolio_report
from asesor_core.suitability.presentation import profile_label, profile_level_label
from asesor_core.suitability.profile import (
    Answers,
    AnswersError,
    SuitabilityAssessment,
    assess_suitability,
)
from state import t

OUTCOME_ICONS = {
    PortfolioFitOutcome.SUITABLE: "✅",
    PortfolioFitOutcome.SUITABLE_WITH_DIVERSIFICATION: "🟢",
    PortfolioFitOutcome.SUITABLE_IF_PREFERENCES_ADAPTED: "🟡",
    PortfolioFitOutcome.NOT_SUITABLE: "❌",
    PortfolioFitOutcome.PENDING_CLARIFICATION: "⏸️",
}
TABLE_ROW_PX = 35  # row height of st.dataframe
FUND_SEPARATOR = " · "
EDITOR_COLUMNS = ("fund", "date", "units", "price")
RETURN_COLUMNS = ("series", "ytd", "y1", "y3", "y5", "y10")
COST_COLUMNS = (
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

lang = state.get_language()
provider = loaders.fund_provider()
rules = loaders.portfolio_rules()
fit_rules = loaders.fit_rules()
# Plotly number format for the language: decimal and thousands separators, percent sign.
SEPARATORS = ",." if lang is Language.ES else ".,"
PERCENT = " %" if lang is Language.ES else "%"


def column(name: str) -> str:
    return t(f"portfolio.page.column.{name}")


def table(headings: list[str], rows: list[tuple[str, ...]]) -> None:
    st.dataframe(
        [dict(zip(headings, row, strict=True)) for row in rows],
        hide_index=True,
        width="stretch",
        height=TABLE_ROW_PX * (len(rows) + 1) + 3,  # every row, no scrolling
    )


def bullet_list(items: list[tuple[str, str]]) -> str:
    return "\n".join(f"- **{label}** · {text}" if label else f"- {text}" for label, text in items)


# --- Lots editor ----------------------------------------------------------------------------


def fund_option(isin: str) -> str:
    return f"{isin}{FUND_SEPARATOR}{provider.get_fund(isin).name.get(lang)}"


def cell(value: object) -> object:
    """A table cell with pandas' blanks (NaN, NaT) as None and timestamps as dates."""
    if value is None or value is pd.NaT or (isinstance(value, float) and math.isnan(value)):
        return None
    return value.date() if isinstance(value, datetime) else value


def table_rows(table: pd.DataFrame) -> list[LotRow]:
    """The edited table as plain rows: ISIN (from the "ISIN · name" option), date, amounts."""
    rows: list[LotRow] = []
    for record in table.to_dict("records"):
        fund, purchase_date, units, price = (cell(record.get(name)) for name in EDITOR_COLUMNS)
        isin = str(fund).split(FUND_SEPARATOR)[0] if fund else None
        rows.append(
            (isin, purchase_date if isinstance(purchase_date, date) else None, units, price)
        )
    return rows


def restore_example() -> None:
    client = loaders.example_client(state.get_client_id())
    state.set_portfolio(client.portfolio if client else None)


def show_editor(portfolio: Portfolio | None) -> None:
    rows = [
        (fund_option(isin), lot.purchase_date, float(lot.units), float(lot.unit_price))
        for isin, lot in (portfolio.lot_rows() if portfolio else [])
    ]
    # Typed columns, so that an empty table still shows them and the date picker works.
    table = pd.DataFrame(rows, columns=list(EDITOR_COLUMNS)).astype(
        {"fund": "object", "units": "float64", "price": "float64"}
    )
    table["date"] = pd.to_datetime(table["date"])
    expanded = portfolio is None
    with st.expander(t("portfolio.page.editor_title"), expanded=expanded, icon="✏️"):
        st.caption(t("portfolio.page.editor_help"))
        edited = st.data_editor(
            table,
            key=state.portfolio_editor_key(),
            num_rows="dynamic",
            hide_index=True,
            width="stretch",
            column_order=EDITOR_COLUMNS,
            column_config={
                "fund": st.column_config.SelectboxColumn(
                    column("fund"),
                    options=[fund_option(fund.isin) for fund in provider.list_funds()],
                    required=True,
                    width="large",
                ),
                "date": st.column_config.DateColumn(
                    column("purchase_date"),
                    required=True,
                    max_value=date.today(),
                    format="DD/MM/YYYY" if lang is Language.ES else "YYYY-MM-DD",
                ),
                "units": st.column_config.NumberColumn(
                    column("units"), required=True, min_value=0, format="%.4f"
                ),
                "price": st.column_config.NumberColumn(
                    column("unit_price"), required=True, min_value=0, format="%.4f"
                ),
            },
        )
        apply, reset, _ = st.columns([1, 1, 2])
        if apply.button(t("portfolio.page.apply"), type="primary", width="stretch"):
            try:
                new_portfolio = portfolio_from_rows(table_rows(edited))
            except LotRowError:
                st.error(t("portfolio.page.invalid"))
                return
            if new_portfolio is None:
                st.error(t("portfolio.page.empty"))
                return
            state.set_portfolio(new_portfolio)
            state.flash("success", t("portfolio.page.applied"))
            st.rerun()
        if loaders.example_client(state.get_client_id()) is not None:
            reset.button(t("portfolio.page.reset"), on_click=restore_example, width="stretch")


# --- Analysis -------------------------------------------------------------------------------


def show_summary(analysis: PortfolioAnalysis) -> None:
    st.subheader(t("portfolio.page.summary_title"))
    value, ter, risk, funds = st.columns(4)
    value.metric(t("portfolio.page.value"), format_amount(analysis.total_value, lang))
    ter.metric(t("portfolio.page.ter"), format_percent(analysis.ter_pct, lang, decimals=2))
    risk.metric(t("portfolio.page.risk"), indicative_risk_text(analysis, lang))
    funds.metric(t("portfolio.page.funds"), len(analysis.weights))
    nav_date = max(provider.get_fund(isin).nav_date for isin in analysis.weights)
    st.caption(
        f"{t('portfolio.page.nav_date', date=format_date(nav_date, lang))} "
        f"{risk_basis_text(analysis, lang)} {t('portfolio.page.risk_note')}"
    )
    st.markdown(f"**{t('portfolio.page.positions_title')}**")
    table(
        [column(c) for c in ("fund", "isin", "value", "weight", "ter", "sri")],
        position_rows(analysis, provider, lang),
    )


def show_exposure(analysis: PortfolioAnalysis) -> None:
    st.subheader(t("portfolio.page.exposure_title"))
    st.caption(t("portfolio.page.exposure_help"))
    left, right = st.columns(2)
    for container, chart, exposure, prefix in (
        (left, "region_chart", analysis.regions, "region"),
        (right, "sector_chart", analysis.sectors, "sector"),
    ):
        container.plotly_chart(
            charts.donut(
                [t(f"portfolio.{prefix}.{key.value}") for key in exposure],
                [float(share) for share in exposure.values()],
                t(f"portfolio.page.{chart}"),
                SEPARATORS,
                PERCENT,
            ),
            width="stretch",
            config={"displayModeBar": False},
        )


def show_performance(analysis: PortfolioAnalysis) -> None:
    st.subheader(t("portfolio.page.performance_title"))
    st.caption(performance_help(analysis, lang))
    table([column(c) for c in RETURN_COLUMNS], return_rows(analysis, provider, lang))
    st.info(t("portfolio.page.simulation_note"), icon="ℹ️")
    performance = analysis.performance
    series = [
        (fund_name(isin, provider, lang), provider.get_nav_history(isin), False)
        for isin in analysis.weights
    ]
    series += [
        (t("portfolio.page.portfolio_row"), performance.portfolio_history, True),
        (t("portfolio.page.composite_row"), performance.benchmark_history, True),
    ]
    st.markdown(f"**{t('portfolio.page.evolution_chart')}**")
    st.plotly_chart(
        charts.evolution_lines(series, t("portfolio.page.evolution_value"), SEPARATORS),
        width="stretch",
        config={"displayModeBar": False},
    )


def show_risk(analysis: PortfolioAnalysis) -> None:
    st.subheader(t("portfolio.page.risk_title"))
    st.caption(t("portfolio.page.risk_help"))
    months = st.segmented_control(
        t("portfolio.page.risk_period"),
        options=list(RISK_MONTHS),
        default=analysis.performance.default_months,
        format_func=lambda months: format_years(months // 12, lang),
        key=f"risk_period::{lang.value}",  # translated labels: one widget per language
    )
    months = months or analysis.performance.default_months
    table(
        [column("series"), *(column(c) for c in RISK_COLUMNS)],
        risk_rows(analysis, provider, lang, months),
    )


def show_diversification(analysis: PortfolioAnalysis) -> None:
    st.subheader(t("portfolio.page.correlation_title"))
    correlations = analysis.performance.correlations
    if len(correlations.isins) < 2:
        st.info(t("portfolio.page.correlation_single"))
    else:
        st.caption(correlation_help(analysis, lang))
        labels = [fund_name(isin, provider, lang) for isin in correlations.isins]
        st.plotly_chart(
            charts.correlation_heatmap(labels, correlations.values, SEPARATORS),
            width="stretch",
            config={"displayModeBar": False},
        )
        st.markdown(diversification_text(analysis, lang))
    st.markdown(f"**{t('portfolio.page.repeated_title')}**")
    st.caption(t("portfolio.page.repeated_help"))
    rows = repeated_holding_rows(analysis, provider, lang)
    if rows:
        table([column(c) for c in ("holding", "holding_funds", "portfolio_share")], rows)
    else:
        st.info(t("portfolio.page.repeated_none"))


def show_fees(analysis: PortfolioAnalysis) -> None:
    st.subheader(t("portfolio.page.fees_title"))
    st.caption(fees_help(analysis, lang))
    st.plotly_chart(
        charts.fee_lines(
            analysis.fees,
            t("portfolio.page.fees_with", ter=format_percent(analysis.ter_pct, lang, 2)),
            t(
                "portfolio.page.fees_reference",
                reference=format_percent(analysis.fees.reference_ter_pct, lang, 2),
            ),
            t("portfolio.page.fees_year"),
            t("portfolio.page.fees_value"),
            separators=SEPARATORS,
        ),
        width="stretch",
        config={"displayModeBar": False},
    )
    table(
        [
            column(c)
            for c in ("horizon", "with_costs", "reference_costs", "cost_vs_reference", "cost")
        ],
        fee_rows(analysis, lang),
    )
    if analysis.fees.cheaper_than_reference:
        st.caption(t("portfolio.page.fees_cheaper"))
    st.markdown(f"**{t('portfolio.page.costs_title')}**")
    st.caption(t("portfolio.page.costs_help"))
    table([column(c) for c in COST_COLUMNS], cost_rows(analysis, provider, lang))
    st.markdown(cost_summary(analysis, lang))


# --- Fit ------------------------------------------------------------------------------------


def current_assessment() -> SuitabilityAssessment | None:
    """The suitability assessment of the current answers, if the questionnaire is complete."""
    questionnaire = loaders.questionnaire()
    answers = Answers(questionnaire_version=questionnaire.version, choices=state.get_choices())
    try:
        return assess_suitability(answers, questionnaire)
    except AnswersError:
        return None


def show_check(check: PortfolioCheck) -> None:
    icon = "✅" if check.passed else "❌"
    [(rule_id, message)] = rule_items([check], rules, provider, lang)
    if check.passed:
        message = rules.rule(check.rule_id).description.get(lang)
    st.markdown(f"{icon} **{rule_id}** · {message}")


def show_fit(analysis: PortfolioAnalysis, assessment: SuitabilityAssessment | None):
    """Draw the fit section and return what the report needs: (fit, profile, manual check)."""
    st.subheader(t("portfolio.page.fit_title"))
    st.caption(t("portfolio.page.fit_intro"))
    if assessment is None:
        st.info(t("portfolio.page.fit_manual"))
        level = st.selectbox(
            t("portfolio.page.fit_manual_profile"),
            options=sorted(fit_rules.max_sri_by_profile),
            index=None,
            format_func=lambda level: profile_level_label(level, lang),
            key=state.manual_profile_key(),
        )
        if level is None:
            return None, None, None
        check = risk_check(analysis.weights, provider, fit_rules, rules, level)
        show_check(check)
        return None, profile_level_label(level, lang), check

    profile = profile_label(assessment.profile, lang)
    fit: PortfolioFit = assess_portfolio_fit(
        assessment, analysis.weights, provider, fit_rules, rules
    )
    st.markdown(t("portfolio.page.fit_from_suitability", profile=f"**{profile}**"))
    outcome = f"{OUTCOME_ICONS[fit.outcome]} {portfolio_outcome_text(fit.outcome, lang)}"
    if fit.outcome is PortfolioFitOutcome.NOT_SUITABLE:
        st.error(outcome)
    elif fit.outcome in (
        PortfolioFitOutcome.SUITABLE,
        PortfolioFitOutcome.SUITABLE_WITH_DIVERSIFICATION,
    ):
        st.success(outcome)
    else:
        st.warning(outcome)
    st.markdown(fit_shares_text(fit, lang))
    st.markdown(f"**{t('portfolio.page.fit_checks_title')}**")
    for check in fit.checks:
        show_check(check)
    st.markdown(f"**{t('portfolio.page.fit_funds_title')}**")
    table(
        [column(c) for c in ("fund", "weight", "outcome", "failed_rules", "justifiable")],
        fund_fit_rows(fit, provider, lang),
    )
    return fit, profile, None


def show_alerts(analysis: PortfolioAnalysis) -> None:
    st.subheader(t("portfolio.page.alerts_title"))
    if analysis.alerts:
        st.warning(bullet_list(rule_items(analysis.alerts, rules, provider, lang)), icon="⚠️")
    else:
        st.success(t("portfolio.page.alerts_none"))


def show_report(
    portfolio: Portfolio,
    analysis: PortfolioAnalysis,
    fit: PortfolioFit | None,
    profile_text: str | None,
    manual_check: PortfolioCheck | None,
) -> None:
    client_id = state.get_client_id()
    if client_id is None:
        return
    client = loaders.example_client(client_id)
    data = portfolio_report(
        portfolio=portfolio,
        analysis=analysis,
        provider=provider,
        rules=rules,
        fit_rules=fit_rules,
        client_id=client_id,
        lang=lang,
        client_label=client.label.get(lang) if client else None,
        fit=fit,
        profile_text=profile_text,
        manual_risk_check=manual_check,
    )
    st.download_button(
        t("portfolio.report.download"),
        data=data,
        file_name=f"portfolio-report-{str(client_id)[:8]}-{lang.value}.pdf",
        mime="application/pdf",
        on_click="ignore",
        icon="📄",
        type="primary",
    )


# --- Page -----------------------------------------------------------------------------------

st.title(t("nav.portfolio"))
st.caption(t("portfolio.page.intro"))
client = loaders.example_client(state.get_client_id())
if client is not None:
    with st.expander(client.label.get(lang)):
        st.write(client.story.get(lang))

portfolio = state.get_portfolio()
show_editor(portfolio)
if portfolio is None:
    st.info(t("portfolio.page.no_portfolio"))
    st.stop()

analysis = analyse_portfolio(portfolio, provider, rules)
show_summary(analysis)
st.divider()
show_performance(analysis)
show_risk(analysis)
st.divider()
show_exposure(analysis)
show_diversification(analysis)
st.divider()
show_fees(analysis)
st.divider()
fit, profile_text, manual_check = show_fit(analysis, current_assessment())
st.divider()
show_alerts(analysis)
st.divider()
show_report(portfolio, analysis, fit, profile_text, manual_check)
