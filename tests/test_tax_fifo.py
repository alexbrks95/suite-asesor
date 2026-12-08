"""Tests for FIFO redemption of fund units."""

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from asesor_core.portfolio.model import Lot
from asesor_core.tax.fifo import redeem_fifo

D = Decimal
LOTS = (
    Lot(purchase_date=date(2020, 3, 1), units=D(100), unit_price=D(10)),
    Lot(purchase_date=date(2021, 6, 1), units=D(50), unit_price=D(12)),
    Lot(purchase_date=date(2023, 1, 15), units=D(80), unit_price=D(9)),
)


def test_redeems_the_oldest_lots_first_and_splits_the_last_one() -> None:
    result = redeem_fifo(LOTS, D(120), D(15))

    assert result.sold == (LOTS[0], LOTS[1].model_copy(update={"units": D(20)}))
    assert result.remaining == (LOTS[1].model_copy(update={"units": D(30)}), LOTS[2])
    assert result.proceeds == D(1800)
    assert result.cost == D(100 * 10 + 20 * 12)
    assert result.gain == D(560)


def test_whole_holding_and_a_loss() -> None:
    result = redeem_fifo(LOTS, D(230), D(8))
    assert result.remaining == ()
    assert result.gain == D(230 * 8) - D(1000 + 600 + 720)


def test_exactly_one_lot() -> None:
    result = redeem_fifo(LOTS, D(100), D(11))
    assert result.sold == (LOTS[0],)
    assert result.remaining == LOTS[1:]


@pytest.mark.parametrize(
    ("units", "price", "message"),
    [(D(0), D(10), "positive"), (D(231), D(10), "only 230"), (D(10), D(0), "price")],
)
def test_invalid_redemptions(units: Decimal, price: Decimal, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        redeem_fifo(LOTS, units, price)


def test_lots_must_be_in_purchase_order() -> None:
    with pytest.raises(ValueError, match="purchase order"):
        redeem_fifo(tuple(reversed(LOTS)), D(10), D(10))


lots_strategy = st.lists(
    st.tuples(
        st.decimals(min_value=D("0.001"), max_value=D(10_000), places=3),
        st.decimals(min_value=D("0.01"), max_value=D(1000), places=2),
    ),
    min_size=1,
    max_size=6,
).map(
    lambda items: tuple(
        Lot(purchase_date=date(2015 + i, 1, 1), units=units, unit_price=price)
        for i, (units, price) in enumerate(items)
    )
)


@given(lots=lots_strategy, fraction=st.decimals(min_value=D("0.01"), max_value=D(1), places=2))
def test_units_and_cost_are_conserved(lots: tuple[Lot, ...], fraction: Decimal) -> None:
    held = sum((lot.units for lot in lots), D(0))
    units = held * fraction
    result = redeem_fifo(lots, units, D(10))

    sold = sum((lot.units for lot in result.sold), D(0))
    left = sum((lot.units for lot in result.remaining), D(0))
    assert sold == units
    assert sold + left == held
    cost_left = sum((lot.cost for lot in result.remaining), D(0))
    assert result.cost + cost_left == sum((lot.cost for lot in lots), D(0))
