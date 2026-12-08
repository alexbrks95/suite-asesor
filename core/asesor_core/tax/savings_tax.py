"""Savings income tax (IRPF, renta del ahorro) by tax year (`config/tax_es.yaml`).

The savings base is taxed with a progressive scale: each slice of the base pays the rate of
its bracket (Ley 35/2006, arts. 66.1 and 76). The part of the savings base covered by the
personal and family minimum is taxed at the same scale and that amount is subtracted
(arts. 66.1.2.º and 76.2.º), so the minimum takes the lowest brackets. Amounts are `Decimal`
and are never rounded here; round only when presenting.

This module also loads the tax parameters used by `savings_base` (offsetting, art. 49),
`personal_minimum` (arts. 56-61) and `transfers` (art. 94).

Limits of the model (not implemented):

- Deductions from the tax due are left out.
- The regions may change the personal and family minimum for the regional half (art. 56.3);
  the state amounts are used for both halves.
- Taxpayers resident abroad under arts. 8.2 and 10.1 pay the scale of art. 66.2, which has
  the same total rates, all of them state, so the result is the same. Non-residents pay the
  non-resident income tax (IRNR), which is out of scope.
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
OFFSETTING_RULE = "TAX-INT"
MINIMUM_RULE = "TAX-MIN"
FIFO_RULE = "TAX-FIFO"
TRANSFER_RULE = "TAX-TRF"
TRANSFER_ETF_RULE = "TAX-TRF-ETF"
TRANSFER_ETF_TRANSITIONAL_RULE = "TAX-TRF-ETF-DT"
BUY_BACK_RULE = "TAX-BUYBACK"
REQUIRED_RULES = (
    SAVINGS_SCALE_RULE,
    OFFSETTING_RULE,
    MINIMUM_RULE,
    FIFO_RULE,
    TRANSFER_RULE,
    TRANSFER_ETF_RULE,
    TRANSFER_ETF_TRANSITIONAL_RULE,
    BUY_BACK_RULE,
)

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


class OffsettingParams(_Frozen):
    """Offsetting between the two parts of the savings base (art. 49)."""

    cross_limit_pct: Decimal = Field(ge=0, le=100)
    carry_forward_years: int = Field(ge=0, le=20)


class MinimumParams(_Frozen):
    """State amounts of the personal and family minimum (arts. 57-60), in euros."""

    taxpayer: Decimal = Field(ge=0)
    senior_increase: Decimal = Field(ge=0)
    elderly_increase: Decimal = Field(ge=0)
    descendants: tuple[Decimal, ...] = Field(min_length=1)
    young_child_increase: Decimal = Field(ge=0)
    ascendant: Decimal = Field(ge=0)
    ascendant_elderly_increase: Decimal = Field(ge=0)
    disability: Decimal = Field(ge=0)
    severe_disability: Decimal = Field(ge=0)
    assistance: Decimal = Field(ge=0)
    senior_age: int = Field(ge=0, le=120)
    elderly_age: int = Field(ge=0, le=120)
    descendant_age_limit: int = Field(ge=0, le=120)
    young_child_age_limit: int = Field(ge=0, le=120)
    disability_degree_pct: int = Field(gt=0, le=100)
    severe_disability_degree_pct: int = Field(gt=0, le=100)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if any(amount < 0 for amount in self.descendants):
            raise ValueError("descendant minimums cannot be negative")
        if self.elderly_age <= self.senior_age:
            raise ValueError("elderly_age must be above senior_age")
        if self.severe_disability_degree_pct <= self.disability_degree_pct:
            raise ValueError("severe_disability_degree_pct must be above disability_degree_pct")
        return self


class TransferParams(_Frozen):
    """Requirements of the fund switch deferral regime for foreign funds (art. 94.2)."""

    min_unitholders: int = Field(ge=0)
    eu_countries: frozenset[str] = Field(min_length=1)
    etf_transitional_before: date


class BuyBackParams(_Frozen):
    """Losses on units of the same fund bought back (art. 33.5.f)."""

    window_months: int = Field(ge=0, le=24)


class TaxYear(_Frozen):
    """The savings scale and the other tax parameters of one tax year."""

    savings_brackets: tuple[SavingsBracket, ...] = Field(min_length=1)
    offsetting: OffsettingParams
    personal_minimum: MinimumParams
    transfers: TransferParams
    buy_back: BuyBackParams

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
        """Scale applied to a savings base of `amount` euros; zero if it is zero or negative."""
        tax = _ZERO
        brackets = self.savings_brackets
        uppers = [bracket.lower for bracket in brackets[1:]] + [None]
        for bracket, upper in zip(brackets, uppers, strict=True):
            if amount <= bracket.lower:
                break
            top = amount if upper is None else min(amount, upper)
            tax += (top - bracket.lower) * bracket.rate_pct / _HUNDRED
        return tax

    def tax_with_minimum(self, amount: Decimal, savings_minimum: Decimal) -> Decimal:
        """Tax on a savings base of `amount` when `savings_minimum` of the minimum falls on it.

        The part of the base covered by the minimum is taxed at the scale and subtracted
        (arts. 66.1.2.º and 76.2.º); it is never more than the base itself.
        """
        if amount <= 0:
            return _ZERO
        return self.tax_on(amount) - self.tax_on(min(savings_minimum, amount))


class TaxRule(_Frozen):
    id: str = Field(min_length=1)
    source: str = Field(min_length=1)
    description: LocalizedText


class TaxRules(_Frozen):
    version: str
    rules: tuple[TaxRule, ...] = Field(min_length=1)
    tax_years: dict[int, TaxYear] = Field(min_length=1)

    @model_validator(mode="after")
    def _check(self) -> Self:
        ids = [rule.id for rule in self.rules]
        if len(ids) != len(set(ids)):
            raise ValueError("tax rule ids must be unique")
        missing = [rule for rule in REQUIRED_RULES if rule not in ids]
        if missing:
            raise ValueError(f"the rules must define {', '.join(missing)}")
        return self

    def scale(self, tax_year: int) -> TaxYear:
        try:
            return self.tax_years[tax_year]
        except KeyError:
            known = ", ".join(str(year) for year in sorted(self.tax_years))
            raise UnknownTaxYearError(
                f"no tax parameters for tax year {tax_year} (known: {known})"
            ) from None

    def rule_ids(self) -> tuple[str, ...]:
        return tuple(rule.id for rule in self.rules)

    def rule(self, rule_id: str) -> TaxRule:
        try:
            return next(rule for rule in self.rules if rule.id == rule_id)
        except StopIteration:
            raise KeyError(rule_id) from None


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
def default_tax_rules() -> TaxRules:
    """The tax parameters in `config/tax_es.yaml`, loaded once."""
    return load_tax_rules()


def savings_minimum(personal_minimum: Decimal, general_base: Decimal) -> Decimal:
    """Part of the personal and family minimum that falls on the savings base (art. 56.2).

    The minimum goes first to the general taxable base; only what that base does not absorb
    goes to the savings base. A negative general base counts as zero.
    """
    if personal_minimum < 0:
        raise ValueError("personal_minimum cannot be negative")
    return max(_ZERO, personal_minimum - max(_ZERO, general_base))


def savings_tax(
    base: Decimal,
    tax_year: int,
    other_savings_income: Decimal = _ZERO,
    rules: TaxRules | None = None,
    minimum: Decimal = _ZERO,
) -> Decimal:
    """Tax due on `base` euros of savings income in `tax_year`, unrounded.

    The tax is incremental: when the taxpayer already has `other_savings_income` that year,
    `base` is stacked on top of it and pays the rates of the brackets it falls in, so the
    result is the tax on both together minus the tax on the other income alone.

    `minimum` is the part of the personal and family minimum that falls on the savings base
    (see `savings_minimum`); the first `minimum` euros of the savings base pay no tax.

    A zero or negative `base` pays no tax and never lowers the tax on the other income:
    offsetting losses against gains (art. 49) is done before, by `savings_base`.
    `other_savings_income` is the other net savings base of the year and cannot be negative.

    Raises `UnknownTaxYearError` if there are no parameters for `tax_year`.
    """
    if other_savings_income < 0:
        raise ValueError("other_savings_income cannot be negative")
    if minimum < 0:
        raise ValueError("minimum cannot be negative")
    year = (rules or default_tax_rules()).scale(tax_year)
    if base <= 0:
        return _ZERO
    return year.tax_with_minimum(other_savings_income + base, minimum) - year.tax_with_minimum(
        other_savings_income, minimum
    )
