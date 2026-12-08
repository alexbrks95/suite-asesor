"""Redemption of fund units first-in, first-out (Ley 35/2006, art. 94.1.a).

When a client redeems part of a holding, the units sold are taken from the oldest lots
first. The gain or loss is the redemption value minus the acquisition cost of those units.
Amounts are `Decimal` and never rounded.
"""

from collections.abc import Sequence
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from asesor_core.portfolio.model import Lot


class FifoRedemption(BaseModel):
    """Outcome of redeeming units: what was sold, at what cost, and the lots left."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    units: Decimal = Field(gt=0)
    proceeds: Decimal
    cost: Decimal
    sold: tuple[Lot, ...]
    remaining: tuple[Lot, ...]

    @property
    def gain(self) -> Decimal:
        """Capital gain (negative: loss) of the redemption, in euros."""
        return self.proceeds - self.cost


def redeem_fifo(lots: Sequence[Lot], units: Decimal, price: Decimal) -> FifoRedemption:
    """Redeem `units` at `price` euros per unit from `lots`, oldest purchase first.

    `lots` must be in purchase order, as `Position` keeps them. A lot partly sold is split:
    the part sold goes to `sold` and the rest stays in `remaining` with the same date and
    price per unit, so the acquisition cost of what is left is kept.

    Raises `ValueError` if `units` is not positive or exceeds the units held, or if `price`
    is not positive.
    """
    if units <= 0:
        raise ValueError("units to redeem must be positive")
    if price <= 0:
        raise ValueError("redemption price must be positive")
    dates = [lot.purchase_date for lot in lots]
    if dates != sorted(dates):
        raise ValueError("lots must be in purchase order, oldest first")
    held = sum((lot.units for lot in lots), Decimal(0))
    if units > held:
        raise ValueError(f"cannot redeem {units} units: only {held} are held")

    sold: list[Lot] = []
    remaining: list[Lot] = []
    to_sell = units
    for lot in lots:
        if to_sell <= 0:
            remaining.append(lot)
        elif lot.units <= to_sell:
            sold.append(lot)
            to_sell -= lot.units
        else:
            sold.append(lot.model_copy(update={"units": to_sell}))
            remaining.append(lot.model_copy(update={"units": lot.units - to_sell}))
            to_sell = Decimal(0)

    cost = sum((lot.cost for lot in sold), Decimal(0))
    return FifoRedemption(
        units=units,
        proceeds=units * price,
        cost=cost,
        sold=tuple(sold),
        remaining=tuple(remaining),
    )
