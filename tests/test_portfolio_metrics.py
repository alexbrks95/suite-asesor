"""Tests for the base portfolio metrics, with figures that can be checked by hand."""

from datetime import date
from decimal import Decimal
from itertools import combinations
from typing import Any

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from asesor_core.common.isin import generate_fictitious_isin
from asesor_core.portfolio.data import FUNDS_PATH, Fund, LocalFundDataProvider, Region, Sector
from asesor_core.portfolio.metrics import (
    WeightsError,
    exposure_by_region,
    exposure_by_sector,
    fund_overlap,
    pairwise_overlaps,
    portfolio_value,
    portfolio_weights,
    position_values,
    validate_weights,
    weighted_ter,
)
from asesor_core.portfolio.model import Lot, Portfolio, Position

TEMPLATE: dict[str, Any] = yaml.safe_load(FUNDS_PATH.read_text(encoding="utf-8"))["funds"][0]


def make_fund(code: str, **fields: Any) -> Fund:
    return Fund.model_validate(TEMPLATE | {"isin": generate_fictitious_isin(code)} | fields)


def holdings(**weights: str) -> list[dict[str, str]]:
    return [{"name": name, "weight_pct": weight} for name, weight in weights.items()]


FUND_A = make_fund(
    "TSTA00001",
    ter_pct="1.00",
    nav="10",
    regions={"north_america": "60", "europe": "40"},
    sectors={"information_technology": "50", "financials": "50"},
    top_holdings=holdings(X="10", Y="5", Z="5"),
)
FUND_B = make_fund(
    "TSTB00001",
    ter_pct="0.20",
    nav="20",
    regions={"north_america": "100"},
    sectors={"information_technology": "100"},
    top_holdings=holdings(X="4", Y="8", W="2"),
)
FUND_C = make_fund(
    "TSTC00001",
    ter_pct="0.50",
    nav="5",
    regions={"europe": "50", "japan": "50"},
    sectors={"government": "100"},
    top_holdings=holdings(V="3"),
)


class InMemoryProvider:
    """Any object with `get_fund` and `list_funds` can feed the metrics."""

    def __init__(self, *funds: Fund) -> None:
        self._funds = {fund.isin: fund for fund in funds}

    def get_fund(self, isin: str) -> Fund:
        return self._funds[isin]

    def list_funds(self) -> tuple[Fund, ...]:
        return tuple(self._funds.values())


PROVIDER = InMemoryProvider(FUND_A, FUND_B, FUND_C)


def position(fund: Fund, units: str) -> Position:
    return Position(
        isin=fund.isin,
        lots=(Lot(purchase_date=date(2020, 1, 1), units=Decimal(units), unit_price=Decimal(1)),),
    )


# A: 100 x 10 = 1,000 EUR; B: 100 x 20 = 2,000 EUR; C: 400 x 5 = 2,000 EUR. Total 5,000.
THREE_FUNDS = Portfolio(
    positions=(position(FUND_A, "100"), position(FUND_B, "100"), position(FUND_C, "400"))
)
ONE_FUND = Portfolio(positions=(position(FUND_A, "100"),))


def test_values_and_weights_of_three_funds() -> None:
    assert position_values(THREE_FUNDS, PROVIDER) == {
        FUND_A.isin: 1000,
        FUND_B.isin: 2000,
        FUND_C.isin: 2000,
    }
    assert portfolio_value(THREE_FUNDS, PROVIDER) == 5000
    assert portfolio_weights(THREE_FUNDS, PROVIDER) == {
        FUND_A.isin: 20,
        FUND_B.isin: 40,
        FUND_C.isin: 40,
    }


def test_ter_of_three_funds() -> None:
    # 20% x 1.00 + 40% x 0.20 + 40% x 0.50 = 0.20 + 0.08 + 0.20
    weights = portfolio_weights(THREE_FUNDS, PROVIDER)

    assert weighted_ter(weights, PROVIDER) == Decimal("0.48")


def test_exposure_of_three_funds() -> None:
    weights = portfolio_weights(THREE_FUNDS, PROVIDER)

    # North America: 20% x 60 + 40% x 100; Europe: 20% x 40 + 40% x 50; Japan: 40% x 50.
    assert exposure_by_region(weights, PROVIDER) == {
        Region.NORTH_AMERICA: 52,
        Region.EUROPE: 28,
        Region.JAPAN: 20,
    }
    assert list(exposure_by_sector(weights, PROVIDER).items()) == [
        (Sector.INFORMATION_TECHNOLOGY, 50),
        (Sector.GOVERNMENT, 40),
        (Sector.FINANCIALS, 10),
    ]


def test_one_fund_portfolio_is_the_fund() -> None:
    weights = portfolio_weights(ONE_FUND, PROVIDER)

    assert weights == {FUND_A.isin: 100}
    assert weighted_ter(weights, PROVIDER) == FUND_A.ter_pct
    assert exposure_by_region(weights, PROVIDER) == FUND_A.regions
    assert exposure_by_sector(weights, PROVIDER) == FUND_A.sectors
    assert pairwise_overlaps(ONE_FUND.isins, PROVIDER) == ()


def test_overlap_takes_the_smaller_weight_of_shared_holdings() -> None:
    overlap = fund_overlap(FUND_A, FUND_B)

    # X: min(10, 4) + Y: min(5, 8); Z and W are not shared.
    assert overlap.overlap_pct == 9
    assert overlap.common_holdings == ("X", "Y")


def test_pairwise_overlaps_highest_first() -> None:
    overlaps = pairwise_overlaps(THREE_FUNDS.isins, PROVIDER)

    assert [(o.isin_a, o.isin_b, o.overlap_pct) for o in overlaps] == [
        (FUND_A.isin, FUND_B.isin, 9),
        (FUND_A.isin, FUND_C.isin, 0),
        (FUND_B.isin, FUND_C.isin, 0),
    ]


def test_case_1_funds_share_most_of_their_top_holdings() -> None:
    provider = LocalFundDataProvider()
    overlap = fund_overlap(provider.get_fund("ZZFND0000013"), provider.get_fund("ZZFND0000039"))

    assert overlap.overlap_pct == Decimal("19.1")
    assert len(overlap.common_holdings) == 8


@pytest.mark.parametrize(
    "weights",
    [
        {"a": Decimal("33.33"), "b": Decimal("33.33"), "c": Decimal("33.33")},
        {"a": Decimal("100.01")},
    ],
)
def test_weights_within_tolerance(weights: dict[str, Decimal]) -> None:
    validate_weights(weights)


@pytest.mark.parametrize(
    "weights, message",
    [
        ({}, "at least one"),
        ({"a": Decimal(0), "b": Decimal(100)}, "positive"),
        ({"a": Decimal(-10), "b": Decimal(110)}, "positive"),
        ({"a": Decimal("33.3"), "b": Decimal("33.3"), "c": Decimal("33.3")}, "add up to 100"),
    ],
)
def test_invalid_weights(weights: dict[str, Decimal], message: str) -> None:
    with pytest.raises(WeightsError, match=message):
        validate_weights(weights)


def test_metrics_reject_invalid_weights() -> None:
    with pytest.raises(WeightsError):
        weighted_ter({FUND_A.isin: Decimal(50)}, PROVIDER)


REAL = LocalFundDataProvider()
REAL_ISINS = [fund.isin for fund in REAL.list_funds()]


@given(
    st.dictionaries(
        st.sampled_from(REAL_ISINS), st.integers(min_value=1, max_value=10_000), min_size=1
    )
)
def test_property_look_through_exposure_adds_up_to_100(units: dict[str, int]) -> None:
    portfolio = Portfolio(
        positions=tuple(
            Position(
                isin=isin,
                lots=(
                    Lot(purchase_date=date(2020, 1, 1), units=Decimal(n), unit_price=Decimal(1)),
                ),
            )
            for isin, n in units.items()
        )
    )
    weights = portfolio_weights(portfolio, REAL)
    ters = [REAL.get_fund(isin).ter_pct for isin in units]

    for exposure in (exposure_by_region(weights, REAL), exposure_by_sector(weights, REAL)):
        assert abs(sum(exposure.values()) - 100) < Decimal("1e-20")
    assert (
        min(ters) - Decimal("1e-20") <= weighted_ter(weights, REAL) <= max(ters) + Decimal("1e-20")
    )


@pytest.mark.parametrize("isin_a, isin_b", list(combinations(REAL_ISINS, 2)))
def test_overlap_is_symmetric_and_bounded(isin_a: str, isin_b: str) -> None:
    a, b = REAL.get_fund(isin_a), REAL.get_fund(isin_b)
    known = min(sum(h.weight_pct for h in f.top_holdings) for f in (a, b))

    assert fund_overlap(a, b).overlap_pct == fund_overlap(b, a).overlap_pct
    assert 0 <= fund_overlap(a, b).overlap_pct <= known
