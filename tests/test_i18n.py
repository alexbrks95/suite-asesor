"""Tests for the user-facing text catalogues and translation helpers."""

import re
from datetime import date
from decimal import Decimal
from pathlib import Path
from string import Formatter

import pytest
from pydantic import ValidationError

from asesor_core.common import i18n
from asesor_core.common.i18n import (
    DEFAULT_LANGUAGE,
    Language,
    LocalizedText,
    MissingTranslationError,
    format_amount,
    format_date,
    format_number,
    format_percent,
    format_years,
    load_catalog,
    translate,
    translate_plural,
)


@pytest.mark.parametrize(
    ("years", "es", "en"),
    [
        (0, "menos de 1 año", "less than 1 year"),
        (1, "1 año", "1 year"),
        (5, "5 años", "5 years"),
    ],
)
def test_format_years_handles_singular_and_under_one(years: int, es: str, en: str) -> None:
    assert format_years(years, Language.ES) == es
    assert format_years(years, Language.EN) == en


@pytest.mark.parametrize(
    ("count", "es", "en"),
    [
        (0, "Registro íntegro: 0 evaluaciones verificadas.", "Log intact: 0 assessments verified."),
        (1, "Registro íntegro: 1 evaluación verificada.", "Log intact: 1 assessment verified."),
        (2, "Registro íntegro: 2 evaluaciones verificadas.", "Log intact: 2 assessments verified."),
    ],
)
def test_translate_plural_picks_the_singular_only_for_one(count: int, es: str, en: str) -> None:
    assert translate_plural("audit.valid", count, Language.ES) == es
    assert translate_plural("audit.valid", count, Language.EN) == en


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


def test_catalogue_keys_must_be_texts(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # Unquoted yes, no or on would become booleans and the key would be lost silently.
    (tmp_path / "es.yaml").write_text("common:\n  yes: Sí\n", encoding="utf-8")
    monkeypatch.setattr(i18n, "LOCALES_DIR", tmp_path)
    i18n.load_catalog.cache_clear()
    try:
        with pytest.raises(ValueError, match="quote it"):
            load_catalog(Language.ES)
    finally:
        i18n.load_catalog.cache_clear()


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


@pytest.mark.parametrize(
    "value, lang, expected",
    [
        (Decimal("1234.565"), Language.ES, "1.234,57"),
        (Decimal("1234.565"), Language.EN, "1,234.57"),
        (Decimal("0.005"), Language.ES, "0,01"),
        (Decimal("-1234567.891"), Language.ES, "-1.234.567,89"),
        (7, Language.EN, "7.00"),
    ],
)
def test_format_number_rounds_half_up_with_local_separators(
    value: Decimal | int, lang: Language, expected: str
) -> None:
    assert format_number(value, lang) == expected


def test_format_percent() -> None:
    assert format_percent(Decimal("19.15"), Language.ES) == "19,2 %"
    assert format_percent(Decimal("19.15"), Language.EN) == "19.2%"
    assert format_percent(Decimal("0.48"), Language.EN, decimals=2) == "0.48%"


def test_format_amount() -> None:
    assert format_amount(Decimal("149875.2"), Language.ES) == "149.875,20 €"
    assert format_amount(Decimal("149875.2"), Language.EN) == "€149,875.20"
    assert format_amount(Decimal("-550.149"), Language.EN) == "-€550.15"
    assert format_amount(Decimal("-0.001"), Language.EN) == "€0.00"


def test_format_date() -> None:
    assert format_date(date(2026, 3, 5), Language.ES) == "05/03/2026"
    assert format_date(date(2026, 3, 5), Language.EN) == "2026-03-05"
