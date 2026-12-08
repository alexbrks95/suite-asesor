"""Typed access to the Streamlit session state shared by every page.

Pages must not read or write `st.session_state` directly: they go through this module.
The shared state is the language, the active client (pseudonym), their questionnaire
answers, the current step of the questionnaire, the assessment, the last audit entry, the
client's current portfolio (tax lots) and the target weights of the migration plan.

Answers are kept in a plain dict, not only in the widgets: Streamlit drops the state of a
widget that is not drawn in a run (another page, another step), so each radio button
copies its value here when it changes (`store_answer`).
"""

from decimal import Decimal
from typing import Any
from uuid import UUID

import streamlit as st

from asesor_core.common.i18n import DEFAULT_LANGUAGE, Language, translate
from asesor_core.portfolio.model import Portfolio
from asesor_core.suitability.audit import AuditEntry
from asesor_core.suitability.profile import SuitabilityAssessment

CASE_UPLOAD_KEY = "case_upload"
_LANGUAGE = "language"
_LANGUAGE_WIDGET = "language_selector"
_MANUAL_PROFILE_PREFIX = "portfolio_manual_profile::"

_CLIENT_ID = "client_id"
_CHOICES = "choices"
_STEP = "suitability_step"
_ASSESSMENT = "assessment"
_AUDIT_ENTRY = "audit_entry"
_FLASH = "flash"
_GENERATION = "answers_generation"
_SELECTOR_VALUE = "client_selector_value"
_SELECTOR_WIDGET_PREFIX = "client_selector::"
_ANSWER_WIDGET_PREFIX = "answer::"
_PORTFOLIO = "portfolio"
_PORTFOLIO_EDITOR_PREFIX = "portfolio_editor::"
_TARGET = "target_weights"
_TARGET_EDITOR_PREFIX = "target_editor::"


# --- Language -------------------------------------------------------------------------------


def get_language() -> Language:
    return Language(st.session_state.get(_LANGUAGE, DEFAULT_LANGUAGE))


def language_selector_key() -> str:
    """Widget key of the language selector, seeded with the language in use.

    The language is kept apart from the widget, like the answers: `st.switch_page` reruns
    without the widgets' state, so a language read from the widget would fall back to the
    default on the new page while the selector still showed the previous choice.
    """
    if _LANGUAGE_WIDGET not in st.session_state:
        st.session_state[_LANGUAGE_WIDGET] = get_language()
    return _LANGUAGE_WIDGET


def store_language() -> None:
    """Callback of the language selector: keep the chosen language."""
    st.session_state[_LANGUAGE] = Language(st.session_state[_LANGUAGE_WIDGET])


def t(key: str, **params: object) -> str:
    """User-facing text for `key` in the language currently selected in the app."""
    return translate(key, get_language(), **params)


# --- Client and answers ---------------------------------------------------------------------


def get_client_id() -> UUID | None:
    return st.session_state.get(_CLIENT_ID)


def set_client(
    client_id: UUID,
    choices: dict[str, str],
    selector_value: str,
    portfolio: Portfolio | None = None,
) -> None:
    """Make `client_id` the active client, with their answers and their portfolio.

    Call it from a widget callback (before the selector is drawn), never mid-script.
    """
    st.session_state[_CLIENT_ID] = client_id
    st.session_state[_CHOICES] = dict(choices)
    st.session_state[_PORTFOLIO] = portfolio
    st.session_state.pop(_TARGET, None)
    st.session_state[_STEP] = 0
    st.session_state[_SELECTOR_VALUE] = selector_value
    _clear_results()
    # New widget keys for the new answers. Deleting the old keys is not enough: the
    # browser still holds the old radios' values and sends them back with the next
    # click, which would overwrite the new client's answers.
    widget_prefixes = (
        _ANSWER_WIDGET_PREFIX,
        _SELECTOR_WIDGET_PREFIX,
        _PORTFOLIO_EDITOR_PREFIX,
        _TARGET_EDITOR_PREFIX,
        _MANUAL_PROFILE_PREFIX,
    )
    for key in [k for k in st.session_state if str(k).startswith(widget_prefixes)]:
        del st.session_state[key]
    st.session_state[_GENERATION] = st.session_state.get(_GENERATION, 0) + 1


def client_selector_key() -> str:
    """Widget key of the client selector, seeded with the active client.

    The key changes with the language: Streamlit keeps the label of the selected option
    while a widget lives, so a new widget is needed to show it in the new language.
    """
    key = f"{_SELECTOR_WIDGET_PREFIX}{get_language().value}"
    if key not in st.session_state and _SELECTOR_VALUE in st.session_state:
        st.session_state[key] = st.session_state[_SELECTOR_VALUE]
    return key


def get_selector_value() -> str | None:
    """The option chosen in the client selector (call it from its callback)."""
    return st.session_state.get(f"{_SELECTOR_WIDGET_PREFIX}{get_language().value}")


def manual_profile_key() -> str:
    """Widget key of the profile chosen by hand on the portfolio page (one per language,
    for the reason given in `answer_widget_key`)."""
    return f"{_MANUAL_PROFILE_PREFIX}{get_language().value}"


def get_choices() -> dict[str, str]:
    return dict(st.session_state.get(_CHOICES, {}))


def answer_widget_key(question_id: str) -> str:
    """Widget key of an answer, seeded from the stored answers when it is created.

    The key changes with the language, like every widget whose options are shown through a
    translated `format_func`: Streamlit sends the option back as its label, so a widget
    that outlived a change of language would return the label in the old language instead
    of the option id.
    """
    generation = st.session_state.get(_GENERATION, 0)
    return f"{_ANSWER_WIDGET_PREFIX}{generation}::{get_language().value}::{question_id}"


def store_answer(question_id: str) -> None:
    """Callback of an answer widget: copy its value to the answers and drop old results."""
    value = st.session_state.get(answer_widget_key(question_id))
    choices = get_choices()
    if value is None:
        choices.pop(question_id, None)
    else:
        choices[question_id] = value
    st.session_state[_CHOICES] = choices
    _clear_results()


# --- Questionnaire progress and results -----------------------------------------------------


def get_step() -> int:
    return st.session_state.get(_STEP, 0)


def set_step(step: int) -> None:
    st.session_state[_STEP] = step


def get_assessment() -> SuitabilityAssessment | None:
    return st.session_state.get(_ASSESSMENT)


def set_assessment(assessment: SuitabilityAssessment) -> None:
    st.session_state[_ASSESSMENT] = assessment


def get_audit_entry() -> AuditEntry | None:
    """The audit entry recorded for the current answers, if any."""
    return st.session_state.get(_AUDIT_ENTRY)


def set_audit_entry(entry: AuditEntry) -> None:
    st.session_state[_AUDIT_ENTRY] = entry


def _clear_results() -> None:
    st.session_state.pop(_ASSESSMENT, None)
    st.session_state.pop(_AUDIT_ENTRY, None)


# --- Portfolio ------------------------------------------------------------------------------


def get_portfolio() -> Portfolio | None:
    return st.session_state.get(_PORTFOLIO)


def set_portfolio(portfolio: Portfolio | None) -> None:
    """Replace the portfolio and start a fresh editor (call it from a widget callback)."""
    st.session_state[_PORTFOLIO] = portfolio
    st.session_state.pop(_TARGET, None)
    _drop_widgets(_PORTFOLIO_EDITOR_PREFIX, _TARGET_EDITOR_PREFIX)


def portfolio_editor_key() -> str:
    """Widget key of the lots editor; it changes whenever the portfolio is replaced."""
    return f"{_PORTFOLIO_EDITOR_PREFIX}{st.session_state.get(_GENERATION, 0)}"


def _drop_widgets(*prefixes: str) -> None:
    """Forget the widgets with these key prefixes and move to new keys."""
    for key in [k for k in st.session_state if str(k).startswith(prefixes)]:
        del st.session_state[key]
    st.session_state[_GENERATION] = st.session_state.get(_GENERATION, 0) + 1


# --- Target portfolio of the migration plan -------------------------------------------------


def get_target() -> dict[str, Decimal] | None:
    """Target weights (%) chosen for the migration plan; None until one is applied."""
    target = st.session_state.get(_TARGET)
    return dict(target) if target is not None else None


def set_target(weights: dict[str, Decimal] | None) -> None:
    """Replace the target weights and start a fresh editor (call it from a widget callback)."""
    st.session_state[_TARGET] = dict(weights) if weights is not None else None
    _drop_widgets(_TARGET_EDITOR_PREFIX)


def target_editor_key() -> str:
    """Widget key of the target editor; it changes whenever the target is replaced."""
    return f"{_TARGET_EDITOR_PREFIX}{st.session_state.get(_GENERATION, 0)}"


# --- One-off messages -----------------------------------------------------------------------


def flash(level: str, message: str) -> None:
    """Queue a message to show on the next run (callbacks cannot draw)."""
    st.session_state[_FLASH] = (level, message)


def pop_flash() -> tuple[str, str] | None:
    return st.session_state.pop(_FLASH, None)


def get_upload() -> Any:
    """The case file in the import widget (an `UploadedFile`), if any."""
    return st.session_state.get(CASE_UPLOAD_KEY)
