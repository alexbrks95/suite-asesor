"""Transfer simulator page: switching funds (traspaso) against redeeming and reinvesting."""

from decimal import Decimal

import streamlit as st

import charts
import loaders
import state
from asesor_core.common.i18n import Language, format_amount, format_percent
from asesor_core.tax.presentation import (
    SIMULATION_FINAL_COLUMNS,
    SIMULATION_YEAR_COLUMNS,
    TRANSFERABILITY_COLUMNS,
    scenario_name,
    simulation_conclusion,
    simulation_final_rows,
    simulation_year_rows,
    transfer_requirement_items,
    transferability_rows,
)
from asesor_core.tax.report import transfer_simulation_report
from asesor_core.tax.simulator import SimulationInput, simulate_transfer_vs_redemption
from state import t

TABLE_ROW_PX = 35  # row height of st.dataframe

lang = state.get_language()
rules = loaders.tax_rules()
SEPARATORS = ",." if lang is Language.ES else ".,"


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


def decimal(value: float | int) -> Decimal:
    return Decimal(str(value))


def read_parameters() -> SimulationInput:
    sidebar = st.sidebar
    sidebar.subheader(t("tax.simulator.parameters"))
    capital = sidebar.number_input(
        t("tax.simulator.initial_capital"), min_value=1000, max_value=10_000_000, value=10_000,
        step=1000, key="sim_capital",
    )  # fmt: skip
    contribution = sidebar.number_input(
        t("tax.simulator.yearly_contribution"), min_value=0, max_value=1_000_000, value=0,
        step=500, key="sim_contribution",
    )  # fmt: skip
    gross_return = sidebar.slider(
        t("tax.simulator.gross_return"), min_value=-10.0, max_value=15.0, value=7.0, step=0.5,
        key="sim_return",
    )  # fmt: skip
    ter = sidebar.slider(
        t("tax.simulator.ter"), min_value=0.0, max_value=3.0, value=0.5, step=0.05,
        help=t("tax.simulator.ter_help"), key="sim_ter",
    )  # fmt: skip
    years = sidebar.slider(
        t("tax.simulator.years"), min_value=2, max_value=40, value=15, key="sim_years"
    )
    switches = sidebar.slider(
        t("tax.simulator.switches"), min_value=0, max_value=min(10, years - 1), value=2,
        help=t("tax.simulator.switches_help"), key="sim_switches",
    )  # fmt: skip
    tax_year = sidebar.selectbox(
        t("tax.simulator.tax_year"), options=sorted(rules.tax_years, reverse=True),
        help=t("tax.simulator.tax_year_help"), key="sim_tax_year",
    )  # fmt: skip
    other_income = sidebar.number_input(
        t("tax.simulator.other_income"), min_value=0, max_value=10_000_000, value=0, step=1000,
        help=t("tax.simulator.other_income_help"), key="sim_other_income",
    )  # fmt: skip
    return SimulationInput(
        initial_capital=decimal(capital),
        yearly_contribution=decimal(contribution),
        gross_return_pct=decimal(gross_return),
        ter_pcts=(decimal(ter),) * (switches + 1),
        years=years,
        switches=switches,
        tax_year=tax_year,
        other_savings_income=decimal(other_income),
    )


# --- Page -----------------------------------------------------------------------------------

st.title(t("nav.transfer_simulator"))
st.caption(t("tax.simulator.intro"))

params = read_parameters()
result = simulate_transfer_vs_redemption(params, rules)

saving, deferred, final = st.columns(3)
pct = result.difference_pct
saving.metric(
    t("tax.simulator.card_saving"),
    format_amount(result.difference, lang),
    delta=format_percent(pct, lang) if pct is not None else None,
    help=t("tax.simulator.card_saving_help"),
)
deferred.metric(
    t("tax.simulator.card_deferred"),
    format_amount(result.deferred_tax, lang),
    help=t("tax.simulator.card_deferred_help"),
)
final.metric(
    t("tax.simulator.card_final"),
    format_amount(result.transfer.final_value_after_redemption, lang),
    help=t(
        "tax.simulator.card_final_help",
        redemption=format_amount(result.redemption.final_value_after_redemption, lang),
    ),
)
st.info(simulation_conclusion(result, lang), icon="ℹ️")

st.plotly_chart(
    charts.scenario_lines(
        [row.year for row in result.transfer.rows],
        [
            (
                scenario_name(scenario.scenario, lang),
                [float(row.value) for row in scenario.rows],
                float(scenario.final_value_after_redemption),
            )
            for scenario in (result.transfer, result.redemption)
        ],
        t("tax.simulator.chart_year"),
        t("tax.simulator.chart_value"),
        t("tax.simulator.after_redemption"),
        SEPARATORS,
    ),
    width="stretch",
    config={"displayModeBar": False},
)
st.caption(t("tax.simulator.chart_help"))

st.subheader(t("tax.simulator.result_title"))
table(SIMULATION_FINAL_COLUMNS, simulation_final_rows(result, lang))
with st.expander(t("tax.simulator.yearly_title"), icon="📅"):
    st.caption(t("tax.simulator.yearly_help"))
    table(SIMULATION_YEAR_COLUMNS, simulation_year_rows(result, lang))
with st.expander(t("tax.report.method_title"), icon="🧮"):
    st.markdown("\n".join(f"- {t(f'tax.simulator.method_{n}')}" for n in range(1, 5)))

st.divider()
st.subheader(t("tax.simulator.when_title"))
st.write(t("tax.simulator.when_intro"))
st.markdown(
    "\n".join(
        f"- **{rule_id}** · {text}" for rule_id, text in transfer_requirement_items(rules, lang)
    )
)
with st.expander(t("tax.simulator.funds_title"), icon="🔎"):
    st.caption(t("tax.simulator.funds_help"))
    table(
        TRANSFERABILITY_COLUMNS,
        transferability_rows(loaders.fund_provider(), params.tax_year, lang, rules),
    )

st.divider()
st.download_button(
    t("tax.report.download"),
    data=transfer_simulation_report(result, lang, rules),
    file_name=f"transfer-simulation-{lang.value}.pdf",
    mime="application/pdf",
    on_click="ignore",
    icon="📄",
    type="primary",
)
