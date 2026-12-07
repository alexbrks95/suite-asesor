"""Typed access to the Streamlit session state shared by every page.

Pages must not read or write `st.session_state` directly: they go through this module.
"""

import streamlit as st

from asesor_core.common.i18n import DEFAULT_LANGUAGE, Language, translate

LANGUAGE_KEY = "language"


def get_language() -> Language:
    return Language(st.session_state.get(LANGUAGE_KEY, DEFAULT_LANGUAGE))


def t(key: str, **params: object) -> str:
    """User-facing text for `key` in the language currently selected in the app."""
    return translate(key, get_language(), **params)
