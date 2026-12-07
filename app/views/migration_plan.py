import streamlit as st

from state import t

st.title(t("nav.migration_plan"))
st.info(t("common.under_construction", sessions="3.3–3.4"))
