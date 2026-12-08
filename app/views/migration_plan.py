"""Migration plan page: from the client's current portfolio to a target portfolio, with the
moves (switch or sale), their tax cost and the alerts. The target is an illustrative example,
never a recommendation."""

import math
from decimal import Decimal

import pandas as pd
import streamlit as st

import loaders
import state
from asesor_core.common.i18n import format_amount, format_date
from asesor_core.portfolio.metrics import WeightsError, portfolio_weights, position_values
from asesor_core.suitability.profile import (
    Answers,
    AnswersError,
    SuitabilityAssessment,
    assess_suitability,
)
from asesor_core.tax.migration import (
    MoveDateError,
    TargetRowError,
    check_moves_date,
    illustrative_target,
    moves_date,
    plan_migration,
    target_from_rows,
)
from asesor_core.tax.presentation import (
    MOVE_COLUMNS,
    TARGET_COLUMNS,
    migration_alert_items,
    migration_summary_items,
    move_rows,
    target_rows,
)
from asesor_core.tax.report import migration_report
from state import t

TABLE_ROW_PX = 35  # row height of st.dataframe
FUND_SEPARATOR = " · "
INCLUDE_ADAPTED_KEY = "migration_include_adapted"

lang = state.get_language()
provider = loaders.fund_provider()
rules = loaders.tax_rules()


def column(name: str) -> str:
    return t(f"tax.column.{name}")


def table(columns: tuple[str, ...], rows: list[tuple[str, ...]]) -> None:
    headings = [column(c) for c in columns]
    st.dataframe(
        [dict(zip(headings, row, strict=True)) for row in rows],
        hide_index=True,
        width="stretch",
        height=TABLE_ROW_PX * (len(rows) + 1) + 3,
    )


def fund_option(isin: str) -> str:
    return f"{isin}{FUND_SEPARATOR}{provider.get_fund(isin).name.get(lang)}"


def current_assessment() -> SuitabilityAssessment | None:
    """The suitability assessment of the current answers, if the questionnaire is complete."""
    questionnaire = loaders.questionnaire()
    answers = Answers(questionnaire_version=questionnaire.version, choices=state.get_choices())
    try:
        return assess_suitability(answers, questionnaire)
    except AnswersError:
        return None


# --- Target editor --------------------------------------------------------------------------


def use_example(assessment: SuitabilityAssessment, tax_year: int) -> None:
    include = bool(st.session_state.get(INCLUDE_ADAPTED_KEY, False))
    weights = illustrative_target(
        assessment, provider, loaders.fit_rules(), tax_year, include, rules
    )
    if not weights:
        state.flash("error", t("tax.migration.page.example_none"))
        return
    state.set_target(weights)
    state.flash("success", t("tax.migration.page.example_applied", funds=len(weights)))


def use_current() -> None:
    state.set_target(None)


def editor_rows(edited: pd.DataFrame) -> list[tuple[str | None, float | None]]:
    rows: list[tuple[str | None, float | None]] = []
    for record in edited.to_dict("records"):
        fund, weight = record.get("fund"), record.get("weight")
        isin = str(fund).split(FUND_SEPARATOR)[0] if isinstance(fund, str) and fund else None
        if weight is None or (isinstance(weight, float) and math.isnan(weight)):
            weight = None
        rows.append((isin, weight))
    return rows


def show_target_editor(
    target: dict[str, Decimal], assessment: SuitabilityAssessment | None, tax_year: int
) -> None:
    st.subheader(t("tax.migration.target_title"))
    st.caption(t("tax.migration.page.target_help"))
    frame = pd.DataFrame(
        [(fund_option(isin), float(weight)) for isin, weight in target.items()],
        columns=["fund", "weight"],
    ).astype({"fund": "object", "weight": "float64"})
    edited = st.data_editor(
        frame,
        key=state.target_editor_key(),
        num_rows="dynamic",
        hide_index=True,
        width="stretch",
        column_config={
            "fund": st.column_config.SelectboxColumn(
                column("fund"),
                options=[fund_option(fund.isin) for fund in provider.list_funds()],
                required=True,
                width="large",
            ),
            "weight": st.column_config.NumberColumn(
                column("weight"), required=True, min_value=0, max_value=100, format="%.2f %%"
            ),
        },
    )
    apply, current, example = st.columns([1, 1, 2])
    if apply.button(t("tax.migration.page.apply"), type="primary", width="stretch"):
        try:
            weights = target_from_rows(editor_rows(edited))
        except TargetRowError as error:
            st.error(t(f"tax.migration.page.invalid_{error.code}"))
        except WeightsError:
            st.error(t("tax.migration.page.invalid_weights"))
        else:
            state.set_target(weights)
            state.flash("success", t("tax.migration.page.applied"))
            st.rerun()
    current.button(t("tax.migration.page.use_current"), on_click=use_current, width="stretch")
    with example:
        example.button(
            t("tax.migration.page.use_example"),
            on_click=use_example,
            args=(assessment, tax_year),
            disabled=assessment is None,
            help=t("tax.migration.page.example_help")
            if assessment
            else t("tax.migration.page.example_needs_test"),
            width="stretch",
        )
        st.checkbox(
            t("tax.migration.page.include_adapted"),
            key=INCLUDE_ADAPTED_KEY,
            disabled=assessment is None,
            help=t("tax.migration.page.include_adapted_help"),
        )


# --- Page -----------------------------------------------------------------------------------

st.title(t("nav.migration_plan"))
st.caption(t("tax.migration.page.intro"))
client = loaders.example_client(state.get_client_id())
if client is not None:
    with st.expander(client.label.get(lang)):
        st.write(client.story.get(lang))

portfolio = state.get_portfolio()
if portfolio is None:
    st.info(t("tax.migration.page.no_portfolio"))
    st.stop()

# The moves are dated at the latest net asset value: the tax year is that date's year.
on = moves_date(portfolio, provider)
tax_year = on.year
if tax_year not in rules.tax_years:
    st.error(t("tax.migration.page.date_tax_year", year=tax_year, date=format_date(on, lang)))
    st.stop()
try:
    check_moves_date(portfolio, on, tax_year)
except MoveDateError:
    st.error(t("tax.migration.page.date_before_purchase", date=format_date(on, lang)))
    st.stop()

year_column, income_column = st.columns(2)
year_column.metric(
    t("tax.migration.tax_year"),
    str(tax_year),
    help=t("tax.migration.page.tax_year_help", date=format_date(on, lang)),
)
other_income = income_column.number_input(
    t("tax.migration.other_income"),
    min_value=0,
    max_value=10_000_000,
    value=0,
    step=1000,
    help=t("tax.simulator.other_income_help"),
    key="migration_other_income",
)

current_weights = portfolio_weights(portfolio, provider)
values_total = sum(position_values(portfolio, provider).values(), Decimal(0))
st.subheader(t("tax.migration.current_title"))
table(TARGET_COLUMNS, target_rows(current_weights, values_total, provider, tax_year, lang, rules))

target = state.get_target() or current_weights
show_target_editor(target, current_assessment(), tax_year)

plan = plan_migration(
    portfolio,
    target,
    provider,
    tax_year,
    other_savings_income=Decimal(other_income),
    on=on,
    rules=rules,
)
st.warning(t("tax.migration.illustrative"), icon="ℹ️")

st.divider()
st.subheader(t("tax.migration.cost_title"))
tax, if_sold, avoided, gain = st.columns(4)
tax.metric(t("tax.migration.tax"), format_amount(plan.tax, lang))
if_sold.metric(t("tax.migration.tax_if_all_sold"), format_amount(plan.tax_if_all_sold, lang))
avoided.metric(t("tax.migration.tax_avoided"), format_amount(plan.tax_avoided, lang))
gain.metric(t("tax.migration.realised_gain"), format_amount(plan.realised_gain, lang))
st.caption(t("tax.migration.cost_help"))

st.subheader(t("tax.migration.moves_title"))
st.caption(t("tax.migration.moves_help"))
table(MOVE_COLUMNS, move_rows(plan, provider, lang))
with st.expander(t("tax.migration.page.summary_title"), icon="🧾"):
    st.markdown(
        "\n".join(
            f"- **{label}** · {value}" for label, value in migration_summary_items(plan, lang)
        )
    )

st.subheader(t("tax.migration.alerts_title"))
alerts = migration_alert_items(plan, provider, lang)
if alerts:
    st.warning("\n".join(f"- {text}" for _, text in alerts), icon="⚠️")
else:
    st.success(t("tax.migration.alerts_none"))
with st.expander(t("tax.report.method_title"), icon="🧮"):
    st.markdown("\n".join(f"- {t(f'tax.migration.method_{n}')}" for n in range(1, 5)))

st.divider()
client_id = state.get_client_id()
if client_id is not None:
    st.download_button(
        t("tax.report.download"),
        data=migration_report(
            plan=plan,
            current=portfolio,
            provider=provider,
            client_id=client_id,
            lang=lang,
            client_label=client.label.get(lang) if client else None,
            other_savings_income_text=format_amount(Decimal(other_income), lang),
            rules=rules,
        ),
        file_name=f"migration-plan-{str(client_id)[:8]}-{lang.value}.pdf",
        mime="application/pdf",
        on_click="ignore",
        icon="📄",
        type="primary",
    )
