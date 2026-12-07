"""Entry point of Suite del Asesor (multipage Streamlit app).

UI only: the business logic lives in `asesor_core`, and every visible text comes from the
locale catalogues through `state.t`.
Run with: uv run streamlit run app/main.py
"""

import streamlit as st

from asesor_core import __version__
from asesor_core.common.i18n import Language, translate
from state import LANGUAGE_KEY, get_language, t

st.set_page_config(page_title="Suite del Asesor", page_icon="📊", layout="wide")

# The language selector goes first so that page titles are already translated.
st.sidebar.radio(
    label=t("language.label"),
    options=list(Language),
    format_func=lambda lang: translate(f"language.{lang.value}", get_language()),
    key=LANGUAGE_KEY,
    horizontal=True,
)


def home() -> None:
    st.title(t("app.title"))
    st.write(t("app.intro"))
    st.info(t("app.skeleton_notice"))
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

navigation.run()
