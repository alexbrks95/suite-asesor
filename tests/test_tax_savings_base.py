"""Tests for the offsetting of the savings base (art. 49)."""

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from asesor_core.tax.savings_base import (
    Offset,
    PendingLoss,
    SavingsBase,
    SavingsPart,
    savings_base,
)

INCOME = SavingsPart.CAPITAL_INCOME
GAINS = SavingsPart.CAPITAL_GAINS
D = Decimal


def loss(year: int, part: SavingsPart, amount: str) -> PendingLoss:
    return PendingLoss(tax_year=year, part=part, amount=D(amount))


def total(items: tuple[PendingLoss, ...] | tuple[Offset, ...]) -> Decimal:
    return sum((item.amount for item in items), D(0))


def test_positive_parts_add_up() -> None:
    result = savings_base(D(1000), D(4000), 2026)
    assert result.base == D(5000)
    assert result.offsets == () and result.pending == () and result.expired == ()


def test_negative_income_offsets_gains_below_the_cap() -> None:
    result = savings_base(D(-1000), D(10_000), 2026)
    assert (result.capital_income, result.capital_gains) == (D(0), D(9000))
    assert result.offsets == (
        Offset(origin_year=2026, origin_part=INCOME, applied_to=GAINS, amount=D(1000)),
    )
    assert result.pending == ()


def test_negative_income_above_the_cap_is_carried_forward() -> None:
    result = savings_base(D(-5000), D(10_000), 2026)
    assert result.capital_gains == D(7500)  # 25 % of 10,000 offset
    assert result.pending == (loss(2026, INCOME, "2500"),)


def test_losses_offset_income_within_the_cap() -> None:
    result = savings_base(D(8000), D(-5000), 2026)
    assert result.capital_income == D(6000)
    assert result.pending == (loss(2026, GAINS, "3000"),)


def test_both_parts_negative_are_both_carried_forward() -> None:
    result = savings_base(D(-100), D(-200), 2026)
    assert result.base == 0
    assert result.offsets == ()
    assert result.pending == (loss(2026, INCOME, "100"), loss(2026, GAINS, "200"))


def test_earlier_losses_first_against_their_own_part_oldest_first() -> None:
    pending = [loss(2023, GAINS, "2000"), loss(2022, GAINS, "3000")]
    result = savings_base(D(1000), D(4000), 2026, pending)

    assert result.offsets == (
        Offset(origin_year=2022, origin_part=GAINS, applied_to=GAINS, amount=D(3000)),
        Offset(origin_year=2023, origin_part=GAINS, applied_to=GAINS, amount=D(1000)),
        Offset(origin_year=2023, origin_part=GAINS, applied_to=INCOME, amount=D(250)),
    )
    assert (result.capital_income, result.capital_gains) == (D(750), D(0))
    assert result.pending == (loss(2023, GAINS, "750"),)
    assert result.expired == ()


def test_cross_cap_is_shared_with_earlier_losses() -> None:
    # 25 % of 8,000 = 2,000: 1,000 used by this year's income loss, 1,000 left for 2024's.
    result = savings_base(D(-1000), D(8000), 2026, [loss(2024, INCOME, "3000")])
    cross = [offset.amount for offset in result.offsets if offset.is_cross]
    assert cross == [D(1000), D(1000)]
    assert result.capital_gains == D(6000)
    assert result.pending == (loss(2024, INCOME, "2000"),)


def test_losses_out_of_term_are_expired_and_not_used() -> None:
    result = savings_base(D(0), D(5000), 2026, [loss(2021, GAINS, "1000")])
    assert result.capital_gains == D(5000)
    assert result.expired == (loss(2021, GAINS, "1000"),)


def test_losses_left_in_their_last_year_expire() -> None:
    result = savings_base(D(0), D(1000), 2026, [loss(2022, GAINS, "5000")])
    assert result.capital_gains == 0
    assert result.pending == ()
    assert result.expired == (loss(2022, GAINS, "4000"),)


def test_losses_carried_from_a_year_before_are_still_alive() -> None:
    result = savings_base(D(0), D(0), 2026, [loss(2023, GAINS, "500")])
    assert result.pending == (loss(2023, GAINS, "500"),)


def test_pending_loss_must_be_from_an_earlier_year() -> None:
    with pytest.raises(ValueError, match="not earlier"):
        savings_base(D(0), D(0), 2026, [loss(2026, GAINS, "1")])


def test_pending_loss_must_be_positive() -> None:
    with pytest.raises(ValueError):
        loss(2024, GAINS, "0")


# --- Properties -----------------------------------------------------------------------------

balances = st.decimals(
    min_value=D(-100_000), max_value=D(100_000), places=2, allow_nan=False, allow_infinity=False
)
pending_losses = st.lists(
    st.builds(
        PendingLoss,
        tax_year=st.integers(min_value=2019, max_value=2025),
        part=st.sampled_from(SavingsPart),
        amount=st.decimals(min_value=D("0.01"), max_value=D(50_000), places=2),
    ),
    max_size=6,
)


def _run(income: Decimal, gains: Decimal, pending: list[PendingLoss]) -> SavingsBase:
    return savings_base(income, gains, 2026, pending)


@given(income=balances, gains=balances, pending=pending_losses)
def test_cross_offsetting_never_exceeds_the_cap(
    income: Decimal, gains: Decimal, pending: list[PendingLoss]
) -> None:
    result = _run(income, gains, pending)
    for part, start in ((INCOME, income), (GAINS, gains)):
        cross = sum((o.amount for o in result.offsets if o.is_cross and o.applied_to is part), D(0))
        assert cross <= max(D(0), start) * D("0.25")


@given(income=balances, gains=balances, pending=pending_losses)
def test_no_loss_disappears_without_being_used_or_expiring(
    income: Decimal, gains: Decimal, pending: list[PendingLoss]
) -> None:
    result = _run(income, gains, pending)
    losses_in = total(tuple(pending)) + max(D(0), -income) + max(D(0), -gains)
    assert losses_in == total(result.offsets) + total(result.pending) + total(result.expired)


@given(income=balances, gains=balances, pending=pending_losses)
def test_base_is_the_positive_balances_minus_the_offsets(
    income: Decimal, gains: Decimal, pending: list[PendingLoss]
) -> None:
    result = _run(income, gains, pending)
    positive = max(D(0), income) + max(D(0), gains)
    assert result.base == positive - total(result.offsets)
    assert 0 <= result.base <= positive


@given(income=balances, gains=balances, pending=pending_losses)
def test_pending_losses_are_alive_next_year(
    income: Decimal, gains: Decimal, pending: list[PendingLoss]
) -> None:
    result = _run(income, gains, pending)
    assert all(item.tax_year + 4 > 2026 for item in result.pending)
    assert all(item.tax_year + 4 <= 2026 for item in result.expired)
