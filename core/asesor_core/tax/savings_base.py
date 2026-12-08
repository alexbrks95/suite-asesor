"""Integration and offsetting of income in the savings base (Ley 35/2006, art. 49).

The savings base has two parts, each netted on its own every tax year:

- income from capital (art. 25.1-3: interest, dividends, insurance) and
- capital gains and losses from transfers (art. 46.b: e.g. redeeming fund units).

Following the AEAT's Manual práctico de Renta ("Integración y compensación de rentas en la
base imponible del ahorro"), the offsetting runs in this order:

1. A negative balance of one part this year offsets the positive balance of the other, up to
   `cross_limit_pct` (25 %) of that positive balance before any offsetting.
2. The pending negative balances of earlier years offset what is left of the positive
   balance of their own part, with no limit.
3. What is left of them offsets the positive balance of the other part, within the same 25 %
   cap, which they share with step 1.
4. A negative balance left this year is carried forward; a pending balance can be used for
   `carry_forward_years` (4) years after its own and is lost afterwards (art. 49.2: always the
   maximum amount each year).

Pending balances are applied oldest first. This is a documented assumption: neither the
law nor the AEAT's manuals state the order between balances of different years. It is
the order that loses least; art. 49.2 forbids carrying a balance past its 4 years by
stacking it on later ones; the worked example of the AEAT's Manual práctico de Renta
2025 offsets 2021 before 2022; and Renta Web is reported to apply the oldest first.

Amounts are `Decimal` and never rounded.
"""

from collections.abc import Sequence
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from asesor_core.tax.savings_tax import TaxRules, default_tax_rules

_ZERO = Decimal(0)
_HUNDRED = Decimal(100)


class SavingsPart(StrEnum):
    CAPITAL_INCOME = "capital_income"
    CAPITAL_GAINS = "capital_gains"

    @property
    def other(self) -> "SavingsPart":
        if self is SavingsPart.CAPITAL_INCOME:
            return SavingsPart.CAPITAL_GAINS
        return SavingsPart.CAPITAL_INCOME


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class PendingLoss(_Frozen):
    """A negative balance of one part of the savings base, from `tax_year`, not yet used."""

    tax_year: int
    part: SavingsPart
    amount: Decimal = Field(gt=0)


class Offset(_Frozen):
    """An amount of a negative balance (from `origin_year`, `origin_part`) used against the
    positive balance of `applied_to` in the year being computed."""

    origin_year: int
    origin_part: SavingsPart
    applied_to: SavingsPart
    amount: Decimal = Field(gt=0)

    @property
    def is_cross(self) -> bool:
        return self.origin_part is not self.applied_to


class SavingsBase(_Frozen):
    """The savings base of a tax year and what happened to every negative balance."""

    tax_year: int
    capital_income: Decimal = Field(ge=0)
    capital_gains: Decimal = Field(ge=0)
    offsets: tuple[Offset, ...]
    pending: tuple[PendingLoss, ...]
    expired: tuple[PendingLoss, ...]

    @property
    def base(self) -> Decimal:
        return self.capital_income + self.capital_gains


def savings_base(
    capital_income: Decimal,
    capital_gains: Decimal,
    tax_year: int,
    pending: Sequence[PendingLoss] = (),
    rules: TaxRules | None = None,
) -> SavingsBase:
    """Savings base of `tax_year` from the net balance of each part and the earlier losses.

    `capital_income` and `capital_gains` are each part's balance this year, already netted
    within the part (either can be negative). `pending` are negative balances of earlier
    years still to be offset.

    The result gives the positive balance left in each part (their sum is the base), every
    offset applied, the balances still pending afterwards (including this year's) and those
    that can no longer be used: already out of term, or left over in their last year.
    """
    params = (rules or default_tax_rules()).scale(tax_year).offsetting
    years = params.carry_forward_years
    for loss in pending:
        if loss.tax_year >= tax_year:
            raise ValueError(f"pending loss from {loss.tax_year} is not earlier than {tax_year}")

    balance = {SavingsPart.CAPITAL_INCOME: capital_income, SavingsPart.CAPITAL_GAINS: capital_gains}
    cap = {
        part: max(_ZERO, value) * params.cross_limit_pct / _HUNDRED
        for part, value in balance.items()
    }
    offsets: list[Offset] = []

    def apply(
        origin_year: int, origin_part: SavingsPart, available: Decimal, to: SavingsPart
    ) -> Decimal:
        room = balance[to] if to is origin_part else min(balance[to], cap[to])
        amount = min(available, max(_ZERO, room))
        if amount > 0:
            balance[to] -= amount
            if to is not origin_part:
                cap[to] -= amount
            offsets.append(
                Offset(
                    origin_year=origin_year, origin_part=origin_part, applied_to=to, amount=amount
                )
            )
        return amount

    # 1. This year's negative balance of one part against the other part.
    for part in SavingsPart:
        if balance[part] < 0:
            balance[part] += apply(tax_year, part, -balance[part], part.other)

    # 2 and 3. Earlier balances, oldest first: own part, then the other part within the cap.
    expired = [loss for loss in pending if loss.tax_year + years < tax_year]
    alive = sorted(
        (loss for loss in pending if loss.tax_year + years >= tax_year),
        key=lambda loss: loss.tax_year,
    )
    left = [loss.amount for loss in alive]
    for index, loss in enumerate(alive):
        left[index] -= apply(loss.tax_year, loss.part, left[index], loss.part)
    for index, loss in enumerate(alive):
        left[index] -= apply(loss.tax_year, loss.part, left[index], loss.part.other)

    still_pending: list[PendingLoss] = []
    for loss, amount in zip(alive, left, strict=True):
        if amount > 0:
            remaining = loss.model_copy(update={"amount": amount})
            (expired if loss.tax_year + years <= tax_year else still_pending).append(remaining)

    # 4. This year's negative balances are carried forward (lost at once if there are no
    # years to carry them to).
    for part in SavingsPart:
        if balance[part] < 0:
            loss = PendingLoss(tax_year=tax_year, part=part, amount=-balance[part])
            (still_pending if years > 0 else expired).append(loss)
            balance[part] = _ZERO

    return SavingsBase(
        tax_year=tax_year,
        capital_income=balance[SavingsPart.CAPITAL_INCOME],
        capital_gains=balance[SavingsPart.CAPITAL_GAINS],
        offsets=tuple(offsets),
        pending=tuple(still_pending),
        expired=tuple(expired),
    )
