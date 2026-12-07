"""A client's portfolio: positions in funds, each made of tax lots.

A lot is one purchase (date, units and price per unit). Lots are kept because the tax
module needs them: a redemption is matched against the oldest lots first (FIFO), and a
fund transfer carries over their acquisition dates and cost.

The portfolio stores units, not weights: weights are derived from units and each fund's
net asset value (`metrics.portfolio_weights`), so they always add up to 100%.
"""

from collections.abc import Iterable
from datetime import date
from decimal import Decimal, InvalidOperation

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from asesor_core.common.isin import is_valid_isin


class LotRowError(ValueError):
    """A row of an edited lots table is incomplete or invalid."""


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

    def lot_rows(self) -> list[tuple[str, Lot]]:
        """Every lot with its fund, in portfolio order: the flat form a table edits."""
        return [(position.isin, lot) for position in self.positions for lot in position.lots]

    @classmethod
    def from_lots(cls, rows: Iterable[tuple[str, Lot]]) -> "Portfolio":
        """Group (isin, lot) rows into positions, in order of first appearance.

        Each fund's lots are sorted by purchase date, so rows can come in any order.
        """
        grouped: dict[str, list[Lot]] = {}
        for isin, lot in rows:
            grouped.setdefault(isin, []).append(lot)
        return cls(
            positions=tuple(
                Position(isin=isin, lots=tuple(sorted(lots, key=lambda lot: lot.purchase_date)))
                for isin, lots in grouped.items()
            )
        )


LotRow = tuple[str | None, date | None, object, object]


def portfolio_from_rows(rows: Iterable[LotRow]) -> Portfolio | None:
    """A portfolio from the rows of an edited table: (ISIN, purchase date, units, price).

    Blank rows (every cell empty) are skipped; None means no lots at all. Units and prices
    may come as numbers or strings and are read as decimals. Raises `LotRowError` for an
    incomplete row, a non-positive or unreadable amount, or an invalid ISIN.
    """
    lots: list[tuple[str, Lot]] = []
    for index, (isin, purchase_date, units, price) in enumerate(rows):
        if isin is None and purchase_date is None and units is None and price is None:
            continue
        if not isin or purchase_date is None or units is None or price is None:
            raise LotRowError(f"Row {index + 1} is incomplete")
        try:
            lot = Lot(
                purchase_date=purchase_date,
                units=Decimal(str(units)),
                unit_price=Decimal(str(price)),
            )
        except (ValidationError, InvalidOperation) as error:
            raise LotRowError(f"Row {index + 1} is not a valid lot") from error
        lots.append((isin, lot))
    if not lots:
        return None
    try:
        return Portfolio.from_lots(lots)
    except ValidationError as error:
        raise LotRowError(f"Not a valid portfolio: {error}") from error
