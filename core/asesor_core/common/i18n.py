"""Internationalisation of user-facing text (Spanish and English).

User-facing text never lives in the code. It comes from two catalogues,
`locales/es.yaml` and `locales/en.yaml`, which must have exactly the same keys and the
same `{placeholders}` (enforced by tests). Nested YAML keys are addressed with dots:
`translate("nav.suitability", Language.EN)`.

Business logic returns message keys and parameters; translation happens when the result
is presented (app, API or PDF).
"""

from enum import StrEnum
from functools import cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

LOCALES_DIR = Path(__file__).parent / "locales"


class Language(StrEnum):
    ES = "es"
    EN = "en"


DEFAULT_LANGUAGE = Language.ES


class MissingTranslationError(KeyError):
    """A message key does not exist in the catalogue of the requested language."""


class LocalizedText(BaseModel):
    """A user-facing text stored in data files in both languages: `{es: ..., en: ...}`."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    es: str = Field(min_length=1)
    en: str = Field(min_length=1)

    def get(self, lang: Language) -> str:
        return self.es if lang is Language.ES else self.en


def _flatten(tree: dict[str, Any], prefix: str = "") -> dict[str, str]:
    flat: dict[str, str] = {}
    for key, value in tree.items():
        full_key = f"{prefix}{key}"
        if isinstance(value, dict):
            flat.update(_flatten(value, f"{full_key}."))
        else:
            flat[full_key] = str(value)
    return flat


@cache
def load_catalog(lang: Language) -> dict[str, str]:
    """Flat `{dotted.key: text}` catalogue for one language (read once and cached)."""
    path = LOCALES_DIR / f"{lang.value}.yaml"
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Locale catalogue {path} must contain a mapping at the top level")
    return _flatten(data)


def translate(key: str, lang: Language = DEFAULT_LANGUAGE, **params: Any) -> str:
    """User-facing text for `key` in `lang`, with `{placeholders}` filled from `params`."""
    try:
        template = load_catalog(lang)[key]
    except KeyError as error:
        raise MissingTranslationError(f"No '{lang.value}' translation for key {key!r}") from error
    return template.format(**params)


def format_years(years: int, lang: Language = DEFAULT_LANGUAGE) -> str:
    """A whole number of years in words: "menos de 1 año", "1 año", "5 años"."""
    if years < 1:
        return translate("common.years.under_one", lang)
    if years == 1:
        return translate("common.years.one", lang)
    return translate("common.years.many", lang, years=years)
