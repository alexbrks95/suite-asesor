"""Fund switch (traspaso) against redemption and reinvestment, over N years.

Two scenarios with the same money, the same funds and the same switches:

- **A, switch (traspaso)**: under the deferral regime (art. 94) a switch is not taxed and the
  new fund keeps the acquisition cost and dates; tax is paid only on the final redemption.
- **B, redeem and reinvest**: every change of fund is a redemption; the gain is taxed that
  year at the savings scale on top of the client's other savings income, and the net amount
  is reinvested.

Both are shown before and after the final redemption: deferring tax is worth what it is
because the money is eventually redeemed.

Assumptions of the model (an illustration, not a forecast):

- Each fund grows every year by the gross return minus its ongoing charges (additive, as
  in the portfolio cost projection). Contributions are made at the start of every year after
  the first. The switches fall at the end of years spread evenly over the period.
- Each year's tax is the extra tax the fund causes: the tax on the savings base with the
  fund's gain or loss minus the tax on the other savings income alone. It is settled in the
  year of the redemption and the net amount is reinvested; a saving on the other income from
  carried-forward losses is reinvested too.
- The other savings income is taken to be income from capital (interest, dividends), so a
  fund loss offsets it only up to 25 % (art. 49); unused losses are carried forward four
  years (see `savings_base`). The tax parameters of the first tax year are used for every
  later year.
- The rule on losses when homogeneous units are bought back (art. 33.5.f) never applies
  here. Units are homogeneous only within the same fund, and the AEAT treats funds that
  publish a daily net asset value like listed securities, with a window of two months
  before or after the sale (help for Modelo 100, 2025, "Integración diferida"). Here a
  redemption is always followed by buying a different fund, and the contributions to the
  fund sold were made at least eleven months earlier. With monthly contributions to the
  same fund, a loss would be deferred until those units are sold.

Amounts are `Decimal` and never rounded.
"""

from collections.abc import Sequence
from datetime import date
from decimal import Decimal
from enum import StrEnum
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, computed_field, model_validator

from asesor_core.portfolio.model import Lot
from asesor_core.tax.fifo import redeem_fifo
from asesor_core.tax.savings_base import PendingLoss, savings_base
from asesor_core.tax.savings_tax import TaxRules, default_tax_rules

_ZERO = Decimal(0)
_HUNDRED = Decimal(100)
_START_NAV = Decimal(10)


class Scenario(StrEnum):
    TRANSFER = "transfer"
    REDEMPTION = "redemption"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class SimulationInput(_Frozen):
    initial_capital: Decimal = Field(gt=0)
    yearly_contribution: Decimal = Field(default=_ZERO, ge=0)
    gross_return_pct: Decimal = Field(ge=-50, le=50)
    ter_pcts: tuple[Decimal, ...] = Field(
        min_length=1, description="Ongoing charges of each fund held, in order: switches + 1"
    )
    years: int = Field(ge=1, le=60)
    switches: int = Field(default=0, ge=0)
    tax_year: int
    other_savings_income: Decimal = Field(default=_ZERO, ge=0)
    savings_minimum: Decimal = Field(default=_ZERO, ge=0)

    @model_validator(mode="after")
    def _check(self) -> Self:
        if self.switches >= self.years:
            raise ValueError("there must be fewer switches than years")
        if len(self.ter_pcts) != self.switches + 1:
            raise ValueError("ter_pcts needs one value per fund held: switches + 1")
        if any(not 0 <= ter <= 10 for ter in self.ter_pcts):
            raise ValueError("ter_pcts values must be within 0..10")
        return self

    @property
    def switch_years(self) -> tuple[int, ...]:
        """Years (1-based) at whose end the fund is changed, spread evenly."""
        return tuple(self.years * i // (self.switches + 1) for i in range(1, self.switches + 1))


class YearRow(_Frozen):
    year: int
    tax_year: int
    switch: bool
    value: Decimal = Field(description="Value at the end of the year, before any redemption")
    gain: Decimal = Field(description="Gain or loss realised this year")
    tax: Decimal = Field(description="Extra tax the fund causes this year (negative: saving)")


class ScenarioResult(_Frozen):
    scenario: Scenario
    rows: tuple[YearRow, ...]
    contributed: Decimal
    final_value_before_redemption: Decimal
    final_value_after_redemption: Decimal
    pending_losses: tuple[PendingLoss, ...]
    expired_losses: tuple[PendingLoss, ...]

    @computed_field
    @property
    def total_tax(self) -> Decimal:
        return sum((row.tax for row in self.rows), _ZERO)


class SimulationResult(_Frozen):
    input: SimulationInput
    switch_years: tuple[int, ...]
    transfer: ScenarioResult
    redemption: ScenarioResult

    @computed_field
    @property
    def difference(self) -> Decimal:
        """Final value after redemption of A minus that of B, in euros."""
        return (
            self.transfer.final_value_after_redemption
            - self.redemption.final_value_after_redemption
        )

    @computed_field
    @property
    def deferred_tax(self) -> Decimal:
        """Tax B pays on the switches before the final year: what the switches (A) defer."""
        last = self.input.years
        return sum((row.tax for row in self.redemption.rows if row.year < last), _ZERO)

    @computed_field
    @property
    def difference_pct(self) -> Decimal | None:
        """The difference as a percentage of B's final value; None if that is not positive."""
        base = self.redemption.final_value_after_redemption
        return self.difference / base * _HUNDRED if base > 0 else None


def _rules_for_every_year(rules: TaxRules, first: int, last: int) -> TaxRules:
    """The parameters of `first` applied to every year up to `last`."""
    year = rules.scale(first)
    return rules.model_copy(update={"tax_years": {y: year for y in range(first, last + 1)}})


def _run(
    params: SimulationInput, rules: TaxRules, scenario: Scenario, switch_years: Sequence[int]
) -> ScenarioResult:
    last_year = params.tax_year + params.years - 1
    tax_rules = _rules_for_every_year(rules, params.tax_year, last_year)
    scale = tax_rules.scale(params.tax_year)
    baseline = scale.tax_with_minimum(params.other_savings_income, params.savings_minimum)

    nav = _START_NAV
    lots: list[Lot] = []
    pending: list[PendingLoss] = []
    expired: list[PendingLoss] = []
    rows: list[YearRow] = []
    contributed = _ZERO
    fund = 0
    final_before = final_after = _ZERO

    def buy(amount: Decimal, when: date) -> None:
        if amount > 0:
            lots.append(Lot(purchase_date=when, units=amount / nav, unit_price=nav))

    def settle(tax_year: int, gain: Decimal) -> Decimal:
        nonlocal pending
        result = savings_base(params.other_savings_income, gain, tax_year, pending, rules=tax_rules)
        pending = list(result.pending)
        expired.extend(result.expired)
        return scale.tax_with_minimum(result.base, params.savings_minimum) - baseline

    for year in range(1, params.years + 1):
        tax_year = params.tax_year + year - 1
        amount = params.initial_capital if year == 1 else params.yearly_contribution
        buy(amount, date(tax_year, 1, 1))
        contributed += amount

        nav *= 1 + (params.gross_return_pct - params.ter_pcts[fund]) / _HUNDRED
        units = sum((lot.units for lot in lots), _ZERO)
        value = units * nav
        switch = year in switch_years
        realise = year == params.years or (switch and scenario is Scenario.REDEMPTION)

        gain = _ZERO
        if realise:
            redemption = redeem_fifo(lots, units, nav)
            gain = redemption.gain
            lots = []
        tax = settle(tax_year, gain)

        if year == params.years:
            final_before = value
            final_after = value - tax
        elif realise:
            buy(value - tax, date(tax_year, 12, 31))
        elif tax < 0:
            buy(-tax, date(tax_year, 12, 31))
        if switch:
            fund += 1
        rows.append(
            YearRow(year=year, tax_year=tax_year, switch=switch, value=value, gain=gain, tax=tax)
        )

    return ScenarioResult(
        scenario=scenario,
        rows=tuple(rows),
        contributed=contributed,
        final_value_before_redemption=final_before,
        final_value_after_redemption=final_after,
        pending_losses=tuple(pending),
        expired_losses=tuple(expired),
    )


def simulate_transfer_vs_redemption(
    params: SimulationInput, rules: TaxRules | None = None
) -> SimulationResult:
    """Run both scenarios with the same inputs and compare their final values."""
    rules = rules or default_tax_rules()
    switch_years = params.switch_years
    return SimulationResult(
        input=params,
        switch_years=switch_years,
        transfer=_run(params, rules, Scenario.TRANSFER, switch_years),
        redemption=_run(params, rules, Scenario.REDEMPTION, switch_years),
    )
