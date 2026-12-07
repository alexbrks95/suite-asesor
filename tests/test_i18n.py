"""Tests for the user-facing text catalogues and translation helpers."""

import re
from string import Formatter

import pytest
from pydantic import ValidationError

from asesor_core.common.i18n import (
    DEFAULT_LANGUAGE,
    Language,
    LocalizedText,
    MissingTranslationError,
    load_catalog,
    translate,
)


def _placeholders(template: str) -> set[str]:
    return {field for _, field, _, _ in Formatter().parse(template) if field}


def test_catalogues_have_the_same_keys() -> None:
    spanish = set(load_catalog(Language.ES))
    english = set(load_catalog(Language.EN))

    assert spanish - english == set(), "keys missing in en.yaml"
    assert english - spanish == set(), "keys missing in es.yaml"


def test_catalogues_have_the_same_placeholders() -> None:
    spanish = load_catalog(Language.ES)
    english = load_catalog(Language.EN)

    for key, template in spanish.items():
        assert _placeholders(template) == _placeholders(english[key]), key


@pytest.mark.parametrize("lang", list(Language))
def test_no_empty_texts(lang: Language) -> None:
    assert all(text.strip() for text in load_catalog(lang).values())


def test_default_language_is_spanish() -> None:
    assert DEFAULT_LANGUAGE is Language.ES


def test_disclaimer_in_both_languages() -> None:
    assert translate("disclaimer", Language.ES) == (
        "Herramienta de demostración. No constituye asesoramiento financiero ni fiscal."
    )
    assert translate("disclaimer", Language.EN) == (
        "Demonstration tool. It does not constitute financial or tax advice."
    )


def test_translate_fills_placeholders() -> None:
    assert translate("app.version", Language.EN, version="1.2.3") == "Version 1.2.3"
    assert translate("app.version", Language.ES, version="1.2.3") == "Versión 1.2.3"


def test_translate_uses_default_language() -> None:
    assert translate("nav.home") == "Inicio"


def test_unknown_key_raises() -> None:
    with pytest.raises(MissingTranslationError, match=re.escape("nav.does_not_exist")):
        translate("nav.does_not_exist", Language.EN)


def test_language_parses_from_string() -> None:
    assert Language("en") is Language.EN
    with pytest.raises(ValueError):
        Language("fr")


def test_localized_text_returns_requested_language() -> None:
    text = LocalizedText(es="Hola", en="Hello")

    assert text.get(Language.ES) == "Hola"
    assert text.get(Language.EN) == "Hello"


def test_localized_text_requires_both_languages() -> None:
    with pytest.raises(ValidationError):
        LocalizedText.model_validate({"es": "Hola"})
    with pytest.raises(ValidationError):
        LocalizedText(es="Hola", en="")
