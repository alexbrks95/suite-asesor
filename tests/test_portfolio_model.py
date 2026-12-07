"""Tests for portfolios held as tax lots, and for the example clients' portfolios."""

from datetime import date
from decimal import Decimal

import pytest
from pydantic import ValidationError

from asesor_core.common.clients import load_clients
from asesor_core.portfolio.data import LocalFundDataProvider
from asesor_core.portfolio.model import (
    Lot,
    LotRowError,
    Portfolio,
    Position,
    portfolio_from_rows,
)

ISIN = "ZZFND0000013"
OTHER_ISIN = "ZZFND0000021"


def lot(day: date, units: str, price: str) -> Lot:
    return Lot(purchase_date=day, units=Decimal(units), unit_price=Decimal(price))


def test_lot_cost() -> None:
    assert lot(date(2020, 1, 1), "2.5", "10.40").cost == Decimal("26.000")


def test_position_adds_up_its_lots() -> None:
    position = Position(
        isin=ISIN,
        lots=(lot(date(2020, 1, 1), "100", "10"), lot(date(2021, 1, 1), "50.5", "12")),
    )

    assert position.units == Decimal("150.5")
    assert position.cost == Decimal("1606.0")


def test_lots_must_be_in_purchase_order() -> None:
    with pytest.raises(ValidationError, match="oldest first"):
        Position(
            isin=ISIN,
            lots=(lot(date(2021, 1, 1), "1", "10"), lot(date(2020, 1, 1), "1", "10")),
        )


def test_lots_on_the_same_day_are_allowed() -> None:
    day = date(2021, 1, 1)

    assert Position(isin=ISIN, lots=(lot(day, "1", "10"), lot(day, "2", "11"))).units == 3


@pytest.mark.parametrize("field, value", [("units", "0"), ("unit_price", "-1")])
def test_lot_amounts_must_be_positive(field: str, value: str) -> None:
    data = {"purchase_date": date(2020, 1, 1), "units": "1", "unit_price": "1"}

    with pytest.raises(ValidationError):
        Lot.model_validate(data | {field: value})


def test_position_needs_a_lot_and_a_valid_isin() -> None:
    with pytest.raises(ValidationError):
        Position(isin=ISIN, lots=())
    with pytest.raises(ValidationError, match="valid ISIN"):
        Position(isin="ZZFND0000014", lots=(lot(date(2020, 1, 1), "1", "1"),))


def test_a_fund_appears_only_once() -> None:
    position = Position(isin=ISIN, lots=(lot(date(2020, 1, 1), "1", "1"),))

    with pytest.raises(ValidationError, match="only appear once"):
        Portfolio(positions=(position, position))


def test_empty_portfolio_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Portfolio(positions=())


def test_example_portfolios_use_known_funds_and_past_purchases() -> None:
    provider = LocalFundDataProvider()

    for client in load_clients():
        assert client.portfolio is not None
        for position in client.portfolio.positions:
            fund = provider.get_fund(position.isin)
            assert all(item.purchase_date < fund.nav_date for item in position.lots)


def test_example_portfolios_tell_their_stories() -> None:
    """Case 1: three funds from one manager; case 2: an ETF; both have lots at a loss."""
    provider = LocalFundDataProvider()
    case_1, case_2, _ = load_clients()
    assert case_1.portfolio is not None and case_2.portfolio is not None

    managers = {provider.get_fund(isin).manager for isin in case_1.portfolio.isins}
    assert len(managers) == 1
    assert any(provider.get_fund(isin).is_etf for isin in case_2.portfolio.isins)
    for portfolio in (case_1.portfolio, case_2.portfolio):
        assert any(
            item.unit_price > provider.get_fund(position.isin).nav
            for position in portfolio.positions
            for item in position.lots
        )


# --- Flat lots, as an edited table holds them ------------------------------------------------


def test_lot_rows_and_from_lots_round_trip() -> None:
    for client in load_clients():
        if client.portfolio is not None:
            assert Portfolio.from_lots(client.portfolio.lot_rows()) == client.portfolio


def test_from_lots_groups_by_fund_and_sorts_each_fund_by_date() -> None:
    rows = [
        (ISIN, lot(date(2022, 1, 1), "1", "10")),
        (OTHER_ISIN, lot(date(2021, 1, 1), "2", "20")),
        (ISIN, lot(date(2020, 1, 1), "3", "30")),
    ]
    portfolio = Portfolio.from_lots(rows)

    assert portfolio.isins == (ISIN, OTHER_ISIN)
    dates = [item.purchase_date for item in portfolio.positions[0].lots]
    assert dates == [date(2020, 1, 1), date(2022, 1, 1)]


def test_portfolio_from_rows_reads_numbers_and_strings_as_decimals() -> None:
    portfolio = portfolio_from_rows(
        [
            (ISIN, date(2020, 1, 1), 1.1, "10.25"),
            (None, None, None, None),  # a blank row is skipped
            (OTHER_ISIN, date(2021, 1, 1), Decimal("2"), 20),
        ]
    )

    assert portfolio is not None
    first = portfolio.positions[0].lots[0]
    assert first.units == Decimal("1.1")  # not the binary float 1.100000000000000088...
    assert first.unit_price == Decimal("10.25")
    assert portfolio.isins == (ISIN, OTHER_ISIN)


def test_portfolio_from_rows_without_lots_is_none() -> None:
    assert portfolio_from_rows([]) is None
    assert portfolio_from_rows([(None, None, None, None)]) is None


@pytest.mark.parametrize(
    "row",
    [
        (ISIN, None, 1, 10),  # incomplete
        ("", date(2020, 1, 1), 1, 10),
        (ISIN, date(2020, 1, 1), 0, 10),  # not positive
        (ISIN, date(2020, 1, 1), 1, -5),
        (ISIN, date(2020, 1, 1), "abc", 10),  # unreadable
        (ISIN, date(2020, 1, 1), float("nan"), 10),
        ("ZZFND0000014", date(2020, 1, 1), 1, 10),  # wrong check digit
    ],
)
def test_portfolio_from_rows_rejects_invalid_rows(row: tuple) -> None:
    with pytest.raises(LotRowError):
        portfolio_from_rows([row])
