"""Savings income tax (IRPF, renta del ahorro) by tax year (`config/tax_es.yaml`).

The savings base is taxed with a progressive scale: each slice of the base pays the rate of
its bracket (Ley 35/2006, arts. 66.1 and 76). Amounts are `Decimal` and are never rounded
here; round only when presenting.

Limits of the model (not implemented):

- The tax is the full scale applied to the savings base. The part of the personal and
  family minimum that falls on the savings base (arts. 66.1.2º and 76.2º), deductions and
  the special scale for taxpayers resident abroad (art. 66.2) are left out.
- Offsetting between the two parts of the savings base (art. 49: income from capital, and
  capital gains and losses) is the caller's job: `base` is already the net amount. A
  negative balance offsets the other part only up to 25 % of it, and the rest is carried
  forward to the next four years; neither is modelled here.
"""

from datetime import date
from decimal import Decimal
from functools import cache
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from asesor_core.common.config import ConfigError, load_versioned_yaml
from asesor_core.common.i18n import LocalizedText
from asesor_core.common.paths import CONFIG_DIR

TAX_RULES_PATH = CONFIG_DIR / "tax_es.yaml"
SAVINGS_SCALE_RULE = "TAX-SAV"

_HUNDRED = Decimal(100)
_ZERO = Decimal(0)


class UnknownTaxYearError(ValueError):
    """The tax parameters have no entry for the requested tax year."""


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SavingsBracket(_Frozen):
    """A bracket of the savings scale: from `lower` euros up to the next bracket."""

    lower: Decimal = Field(ge=0)
    state_pct: Decimal = Field(ge=0, le=100)
    regional_pct: Decimal = Field(ge=0, le=100)

    @property
    def rate_pct(self) -> Decimal:
        return self.state_pct + self.regional_pct


class SavingsScale(_Frozen):
    """The progressive savings scale of one tax year."""

    savings_brackets: tuple[SavingsBracket, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        brackets = self.savings_brackets
        if brackets[0].lower != 0:
            raise ValueError("the first savings bracket must start at 0")
        lowers = [bracket.lower for bracket in brackets]
        if lowers != sorted(set(lowers)):
            raise ValueError("savings bracket lower bounds must be strictly increasing")
        rates = [bracket.rate_pct for bracket in brackets]
        if rates != sorted(rates) or rates[-1] > 100:
            raise ValueError("savings rates must not decrease and must not exceed 100%")
        return self

    @property
    def max_rate_pct(self) -> Decimal:
        return self.savings_brackets[-1].rate_pct

    def tax_on(self, amount: Decimal) -> Decimal:
        """Tax on a savings base of `amount` euros; zero if it is zero or negative."""
        tax = _ZERO
        brackets = self.savings_brackets
        for bracket, upper in zip(brackets, [b.lower for b in brackets[1:]] + [None], strict=True):
            if amount <= bracket.lower:
                break
            top = amount if upper is None else min(amount, upper)
            tax += (top - bracket.lower) * bracket.rate_pct / _HUNDRED
        return tax


class TaxRule(_Frozen):
    id: str = Field(min_length=1)
    source: str = Field(min_length=1)
    description: LocalizedText


class TaxRules(_Frozen):
    version: str
    rules: tuple[TaxRule, ...] = Field(min_length=1)
    tax_years: dict[int, SavingsScale] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        ids = [rule.id for rule in self.rules]
        if len(ids) != len(set(ids)):
            raise ValueError("tax rule ids must be unique")
        if SAVINGS_SCALE_RULE not in ids:
            raise ValueError(f"the rules must define {SAVINGS_SCALE_RULE}")
        return self

    def scale(self, tax_year: int) -> SavingsScale:
        try:
            return self.tax_years[tax_year]
        except KeyError:
            known = ", ".join(str(year) for year in sorted(self.tax_years))
            raise UnknownTaxYearError(
                f"no savings tax scale for tax year {tax_year} (known: {known})"
            ) from None

    def rule_ids(self) -> tuple[str, ...]:
        return tuple(rule.id for rule in self.rules)


def load_tax_rules(path: Path = TAX_RULES_PATH) -> TaxRules:
    """Load and validate the tax parameters from their versioned YAML file.

    Every tax year must fall within the file's validity.
    """
    config = load_versioned_yaml(path)
    try:
        rules = TaxRules.model_validate({"version": config.version, **config.content})
    except ValueError as error:
        raise ConfigError(f"Invalid tax parameters in {path}:\n{error}") from error
    outside = [year for year in rules.tax_years if not config.validity.includes(date(year, 1, 1))]
    if outside:
        raise ConfigError(f"{path}: tax years {outside} fall outside the file's validity")
    return rules


@cache
def _default_rules() -> TaxRules:
    return load_tax_rules()


def savings_tax(
    base: Decimal,
    tax_year: int,
    other_savings_income: Decimal = _ZERO,
    rules: TaxRules | None = None,
) -> Decimal:
    """Tax due on `base` euros of savings income in `tax_year`, unrounded.

    The tax is incremental: when the taxpayer already has `other_savings_income` that year,
    `base` is stacked on top of it and pays the rates of the brackets it falls in, so the
    result is the tax on both together minus the tax on the other income alone.

    A zero or negative `base` pays no tax and never lowers the tax on the other income:
    offsetting losses against gains (art. 49) is done by the caller before this call.
    `other_savings_income` is the other net savings base of the year and cannot be negative.

    Raises `UnknownTaxYearError` if there is no scale for `tax_year`.
    """
    if other_savings_income < 0:
        raise ValueError("other_savings_income cannot be negative")
    scale = (rules or _default_rules()).scale(tax_year)
    if base <= 0:
        return _ZERO
    return scale.tax_on(other_savings_income + base) - scale.tax_on(other_savings_income)
