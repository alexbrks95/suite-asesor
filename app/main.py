"""Entry point of Suite del Asesor (multipage Streamlit app).

UI only: the business logic lives in `asesor_core`, and every visible text comes from the
locale catalogues through `state.t`.
Run with: uv run streamlit run app/main.py
"""

from functools import partial
from typing import Literal
from uuid import uuid4

import streamlit as st
from dotenv import load_dotenv

import loaders
import state
from asesor_core import __version__
from asesor_core.case import CaseError, CaseFile, export_case, import_case
from asesor_core.common.i18n import Language, translate
from asesor_core.common.paths import PROJECT_ROOT
from asesor_core.portfolio.report import portfolio_report
from asesor_core.suitability.presentation import profile_label
from asesor_core.suitability.profile import Answers
from asesor_core.suitability.report import suitability_report
from asesor_core.tax.report import migration_report
from asesor_core.walkthrough import (
    CaseOverview,
    StepId,
    StepState,
    case_overview,
    walkthrough_steps,
)
from state import t

# Secrets such as AUDIT_HMAC_KEY come from .env locally; real environment variables
# (deployment secrets) take precedence.
load_dotenv(PROJECT_ROOT / ".env")

st.set_page_config(page_title=t("app.page_title"), page_icon="📊", layout="wide")

NEW_CLIENT = "new"


def _select_client() -> None:
    value = state.get_selector_value()
    client = loaders.example_client(value)
    if client is None:
        state.set_client(uuid4(), {}, NEW_CLIENT)
    else:
        state.set_client(
            client.id, client.suitability_answers or {}, str(client.id), client.portfolio
        )


def _import_case() -> None:
    upload = state.get_upload()
    if upload is None:
        return
    try:
        case = import_case(upload.getvalue(), loaders.questionnaire(), loaders.fund_provider())
    except CaseError:
        state.flash("error", t("case.import_error"))
        return
    client = loaders.example_client(case.client_id)
    selector_value = str(case.client_id) if client else NEW_CLIENT
    state.set_client(case.client_id, case.choices, selector_value, case.portfolio)
    state.flash("success", t("case.imported", answers=len(case.choices)))


def _client_label(value: str) -> str:
    client = loaders.example_client(value)
    return client.label.get(state.get_language()) if client else t("client.new")


if state.get_client_id() is None:
    first = loaders.clients()[0]
    state.set_client(first.id, first.suitability_answers or {}, str(first.id), first.portfolio)

# The language selector goes first so that page titles are already translated.
st.sidebar.radio(
    label=t("language.label"),
    options=list(Language),
    format_func=lambda lang: translate(f"language.{lang.value}", state.get_language()),
    key=state.language_selector_key(),
    on_change=state.store_language,
    horizontal=True,
)
st.sidebar.selectbox(
    label=t("client.selector"),
    options=[str(client.id) for client in loaders.clients()] + [NEW_CLIENT],
    format_func=_client_label,
    key=state.client_selector_key(),
    on_change=_select_client,
)
client_id = state.get_client_id()
st.sidebar.caption(t("client.pseudonym", id=client_id))

with st.sidebar.expander(t("case.title")):
    st.caption(t("case.help"))
    questionnaire = loaders.questionnaire()
    if client_id is not None:
        st.download_button(
            label=t("case.export"),
            data=export_case(
                CaseFile(
                    client_id=client_id,
                    questionnaire_version=questionnaire.version,
                    choices=state.get_choices(),
                    portfolio=state.get_portfolio(),
                )
            ),
            file_name=f"case-{client_id}.json",
            mime="application/json",
            on_click="ignore",
        )
    st.file_uploader(
        label=t("case.import"),
        type=["json"],
        key=state.CASE_UPLOAD_KEY,
        on_change=_import_case,
    )


STATE_COLORS: dict[StepState, Literal["green", "orange", "gray"]] = {
    StepState.DONE: "green",
    StepState.ATTENTION: "orange",
    StepState.TO_DO: "gray",
}


def home() -> None:
    st.title(t("app.title"))
    st.write(t("app.intro"))
    show_walkthrough()
    with st.expander(t("app.start_title"), icon="🧭"):
        steps = (
            "step_client",
            "step_suitability",
            "step_record",
            "step_portfolio",
            "step_tax",
            "step_case",
        )
        st.markdown("\n".join(f"{n}. {t(f'app.{step}')}" for n, step in enumerate(steps, start=1)))
    st.caption(t("app.version", version=__version__))


def show_walkthrough() -> None:
    """The active client's case, step by step, with links to each page and the reports."""
    lang = state.get_language()
    provider = loaders.fund_provider()
    overview = case_overview(
        choices=state.get_choices(),
        portfolio=state.get_portfolio(),
        target=state.get_target(),
        recorded=state.get_audit_entry() is not None,
        questionnaire=loaders.questionnaire(),
        provider=provider,
        portfolio_rules=loaders.portfolio_rules(),
        fit_rules=loaders.fit_rules(),
        tax_rules=loaders.tax_rules(),
    )
    st.subheader(t("app.walkthrough.title"))
    st.caption(t("app.walkthrough.intro"))
    for number, step in enumerate(walkthrough_steps(overview, lang), start=1):
        with st.container(border=True):
            title = t(f"app.walkthrough.{step.id.value}_title")
            with st.container(horizontal=True, vertical_alignment="center"):
                st.markdown(f"**{number} · {title}**", width="content")
                st.badge(
                    t(f"app.walkthrough.state.{step.state.value}"), color=STATE_COLORS[step.state]
                )
            st.markdown("\n".join(f"- {line}" for line in step.lines))
            show_step_actions(step.id, overview)


def show_step_actions(step: StepId, overview: CaseOverview) -> None:
    links = {
        StepId.SUITABILITY: (SUITABILITY_PAGE, "suitability_link"),
        StepId.PORTFOLIO: (PORTFOLIO_PAGE, "portfolio_link"),
        StepId.MIGRATION: (MIGRATION_PAGE, "migration_link"),
    }
    if step in links:
        page, label = links[step]
        with st.container(horizontal=True):
            st.page_link(page, label=t(f"app.walkthrough.{label}"), icon=":material/arrow_forward:")
            example = overview.target if overview.target_is_example else None
            if (
                step is StepId.MIGRATION
                and example
                and st.button(t("app.walkthrough.migration_apply"), icon=":material/input:")
            ):
                state.set_target(example)
                st.switch_page(MIGRATION_PAGE)
        if step is StepId.MIGRATION and overview.plan is not None:
            st.caption(t("tax.migration.illustrative"))
    elif step is StepId.REPORTS:
        show_reports(overview)


def show_reports(overview: CaseOverview) -> None:
    """Download buttons for the reports that have a result; each PDF is built on click."""
    client_id = state.get_client_id()
    if client_id is None:
        return
    lang = state.get_language()
    client = loaders.example_client(client_id)
    label = client.label.get(lang) if client else None
    provider = loaders.fund_provider()
    short_id = str(client_id)[:8]
    with st.container(horizontal=True):
        assessment = overview.assessment
        if assessment is not None:
            questionnaire = loaders.questionnaire()
            entry = state.get_audit_entry()
            answers = Answers(
                questionnaire_version=questionnaire.version, choices=state.get_choices()
            )
            st.download_button(
                t("app.walkthrough.report_suitability"),
                data=partial(
                    suitability_report,
                    answers=answers,
                    assessment=assessment,
                    questionnaire=questionnaire,
                    products=loaders.products(),
                    fit_rules=loaders.fit_rules(),
                    client_id=client_id,
                    lang=lang,
                    client_label=label,
                    audit_entry=entry,
                ),
                file_name=f"suitability-report-{short_id}-{lang.value}.pdf",
                mime="application/pdf",
                on_click="ignore",
                icon=":material/download:",
            )
        portfolio = state.get_portfolio()
        if overview.analysis is not None and portfolio is not None:
            st.download_button(
                t("app.walkthrough.report_portfolio"),
                data=partial(
                    portfolio_report,
                    portfolio=portfolio,
                    analysis=overview.analysis,
                    provider=provider,
                    rules=loaders.portfolio_rules(),
                    fit_rules=loaders.fit_rules(),
                    client_id=client_id,
                    lang=lang,
                    client_label=label,
                    fit=overview.portfolio_fit,
                    profile_text=profile_label(assessment.profile, lang) if assessment else None,
                ),
                file_name=f"portfolio-report-{short_id}-{lang.value}.pdf",
                mime="application/pdf",
                on_click="ignore",
                icon=":material/download:",
            )
        if overview.plan is not None and portfolio is not None:
            st.download_button(
                t("app.walkthrough.report_migration"),
                data=partial(
                    migration_report,
                    plan=overview.plan,
                    current=portfolio,
                    provider=provider,
                    client_id=client_id,
                    lang=lang,
                    client_label=label,
                    rules=loaders.tax_rules(),
                ),
                file_name=f"migration-plan-{short_id}-{lang.value}.pdf",
                mime="application/pdf",
                on_click="ignore",
                icon=":material/download:",
            )


SUITABILITY_PAGE = st.Page("views/suitability.py", title=t("nav.suitability"), icon="🧭")
PORTFOLIO_PAGE = st.Page("views/portfolio.py", title=t("nav.portfolio"), icon="📈")
MIGRATION_PAGE = st.Page("views/migration_plan.py", title=t("nav.migration_plan"), icon="🧾")

pages = {
    t("nav.home_section"): [st.Page(home, title=t("nav.home"), icon="🏠", default=True)],
    t("nav.suitability_section"): [
        SUITABILITY_PAGE,
        st.Page("views/audit.py", title=t("nav.audit"), icon="🔒"),
    ],
    t("nav.portfolio_section"): [PORTFOLIO_PAGE],
    t("nav.tax_section"): [
        st.Page("views/transfer_simulator.py", title=t("nav.transfer_simulator"), icon="🔁"),
        MIGRATION_PAGE,
    ],
}

navigation = st.navigation(pages)

# Drawn here so that the disclaimer appears on every page.
st.warning(t("disclaimer"), icon="⚠️")

message = state.pop_flash()
if message is not None:
    level, text = message
    (st.success if level == "success" else st.error)(text)

navigation.run()
