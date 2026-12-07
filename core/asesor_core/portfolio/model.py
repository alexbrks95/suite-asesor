"""A client's portfolio: positions in funds, each made of tax lots.

A lot is one purchase (date, units and price per unit). Lots are kept because the tax
module needs them: a redemption is matched against the oldest lots first (FIFO), and a
fund transfer carries over their acquisition dates and cost.

The portfolio stores units, not weights: weights are derived from units and each fund's
net asset value (`metrics.portfolio_weights`), so they always add up to 100%.
"""

from datetime import date
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from asesor_core.common.isin import is_valid_isin


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Lot(_Frozen):
    purchase_date: date
    units: Decimal = Field(gt=0)
    unit_price: Decimal = Field(gt=0, description="Euros per unit at purchase")

    @property
    def cost(self) -> Decimal:
        """Acquisition cost in euros (unrounded)."""
        return self.units * self.unit_price


class Position(_Frozen):
    isin: str
    lots: tuple[Lot, ...] = Field(min_length=1, description="In purchase order, oldest first")

    @field_validator("isin")
    @classmethod
    def _valid_isin(cls, isin: str) -> str:
        if not is_valid_isin(isin):
            raise ValueError(f"{isin!r} is not a valid ISIN")
        return isin

    @field_validator("lots")
    @classmethod
    def _chronological(cls, lots: tuple[Lot, ...]) -> tuple[Lot, ...]:
        dates = [lot.purchase_date for lot in lots]
        if dates != sorted(dates):
            raise ValueError("Lots must be in purchase order, oldest first")
        return lots

    @property
    def units(self) -> Decimal:
        return sum((lot.units for lot in self.lots), Decimal(0))

    @property
    def cost(self) -> Decimal:
        return sum((lot.cost for lot in self.lots), Decimal(0))


class Portfolio(_Frozen):
    positions: tuple[Position, ...] = Field(min_length=1)

    @field_validator("positions")
    @classmethod
    def _one_position_per_fund(cls, positions: tuple[Position, ...]) -> tuple[Position, ...]:
        isins = [position.isin for position in positions]
        if len(isins) != len(set(isins)):
            raise ValueError("A fund can only appear once; add its purchases as lots")
        return positions

    @property
    def isins(self) -> tuple[str, ...]:
        return tuple(position.isin for position in self.positions)
