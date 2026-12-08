"""Entry point of Suite del Asesor (multipage Streamlit app).

UI only: the business logic lives in `asesor_core`, and every visible text comes from the
locale catalogues through `state.t`.
Run with: uv run streamlit run app/main.py
"""

from uuid import uuid4

import streamlit as st
from dotenv import load_dotenv

import loaders
import state
from asesor_core import __version__
from asesor_core.case import CaseError, CaseFile, export_case, import_case
from asesor_core.common.i18n import Language, translate
from asesor_core.common.paths import PROJECT_ROOT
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
    key=state.LANGUAGE_KEY,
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


def home() -> None:
    st.title(t("app.title"))
    st.write(t("app.intro"))
    st.subheader(t("app.start_title"))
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


pages = {
    t("nav.home_section"): [st.Page(home, title=t("nav.home"), icon="🏠", default=True)],
    t("nav.suitability_section"): [
        st.Page("views/suitability.py", title=t("nav.suitability"), icon="🧭"),
        st.Page("views/audit.py", title=t("nav.audit"), icon="🔒"),
    ],
    t("nav.portfolio_section"): [
        st.Page("views/portfolio.py", title=t("nav.portfolio"), icon="📈"),
    ],
    t("nav.tax_section"): [
        st.Page("views/transfer_simulator.py", title=t("nav.transfer_simulator"), icon="🔁"),
        st.Page("views/migration_plan.py", title=t("nav.migration_plan"), icon="🧾"),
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
