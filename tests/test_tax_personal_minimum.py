"""Tests for the personal and family minimum and its effect on the savings tax."""

from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from asesor_core.tax.personal_minimum import (
    Dependant,
    Household,
    Person,
    personal_family_minimum,
)
from asesor_core.tax.savings_tax import savings_minimum, savings_tax

D = Decimal


def minimum(taxpayer: Person, descendants=(), ascendants=()) -> Decimal:
    household = Household(
        taxpayer=taxpayer, descendants=tuple(descendants), ascendants=tuple(ascendants)
    )
    return personal_family_minimum(household, 2026)


@pytest.mark.parametrize(("age", "expected"), [(40, "5550"), (65, "6700"), (75, "8100")])
def test_taxpayer_minimum_by_age(age: int, expected: str) -> None:
    assert minimum(Person(age=age)) == D(expected)


@pytest.mark.parametrize(
    ("disability", "assistance", "expected"),
    [(20, False, "5550"), (33, False, "8550"), (33, True, "11550"), (65, False, "17550")],
)
def test_taxpayer_disability(disability: int, assistance: bool, expected: str) -> None:
    person = Person(age=40, disability_pct=disability, needs_assistance=assistance)
    assert minimum(person) == D(expected)


def test_descendants_are_numbered_from_the_oldest() -> None:
    # The 10-year-old is the first (2,400); the 2-year-old the second (2,700 + 2,800).
    assert minimum(Person(age=40), [Dependant(age=2), Dependant(age=10)]) == D(13_450)


def test_fourth_and_following_descendants() -> None:
    children = [Dependant(age=age) for age in (20, 15, 12, 8, 5)]
    assert minimum(Person(age=40), children) == D(5550 + 2400 + 2700 + 4000 + 4500 + 4500)


def test_shared_descendants_are_prorated() -> None:
    children = [Dependant(age=2, share=D("0.5")), Dependant(age=10, share=D("0.5"))]
    assert minimum(Person(age=40), children) == D(5550 + 7900 / 2)


def test_descendant_over_the_age_limit_counts_only_with_a_disability() -> None:
    assert minimum(Person(age=50), [Dependant(age=25)]) == D(5550)
    assert minimum(Person(age=50), [Dependant(age=30, disability_pct=33)]) == D(5550 + 2400 + 3000)


@pytest.mark.parametrize(
    ("parent", "expected"),
    [
        (Dependant(age=60), "0"),
        (Dependant(age=70), "1150"),
        (Dependant(age=80), "2550"),
        (Dependant(age=60, disability_pct=65), "13150"),
    ],
)
def test_ascendants(parent: Dependant, expected: str) -> None:
    assert minimum(Person(age=50), ascendants=[parent]) == D(5550) + D(expected)


@pytest.mark.parametrize(
    ("general_base", "expected"),
    [("20000", "0"), ("2000", "3550"), ("0", "5550"), ("-100", "5550")],
)
def test_minimum_goes_first_to_the_general_base(general_base: str, expected: str) -> None:
    assert savings_minimum(D(5550), D(general_base)) == D(expected)


def test_negative_minimum_is_rejected() -> None:
    with pytest.raises(ValueError, match="cannot be negative"):
        savings_minimum(D(-1), D(0))
    with pytest.raises(ValueError, match="cannot be negative"):
        savings_tax(D(100), 2026, minimum=D(-1))


def test_minimum_takes_the_lowest_brackets() -> None:
    # 10,000 € taxed: 1,980 €; the 5,550 € of minimum at the scale: 1,054.50 €.
    assert savings_tax(D(10_000), 2026, minimum=D(5550)) == D("925.5")
    # On top of 3,000 € of other income, already within the minimum.
    assert savings_tax(D(10_000), 2026, D(3000), minimum=D(5550)) == D("1555.5")


def test_minimum_split_between_both_bases() -> None:
    # General base 2,000 €: 3,550 € of the minimum go to the savings base.
    part = savings_minimum(D(5550), D(2000))
    assert savings_tax(D(10_000), 2026, minimum=part) == D("1305.5")


def test_base_within_the_minimum_pays_no_tax() -> None:
    assert savings_tax(D(5000), 2026, minimum=D(5550)) == 0


amounts = st.decimals(min_value=D(0), max_value=D(500_000), places=2)
minimums = st.decimals(min_value=D(0), max_value=D(40_000), places=2)


@given(base=amounts, other=amounts, part=minimums)
def test_minimum_never_raises_the_tax_nor_makes_it_negative(
    base: Decimal, other: Decimal, part: Decimal
) -> None:
    with_minimum = savings_tax(base, 2026, other, minimum=part)
    assert D(0) <= with_minimum <= savings_tax(base, 2026, other)


@given(base=amounts, extra=amounts, other=amounts, part=minimums)
def test_tax_with_minimum_is_monotone(
    base: Decimal, extra: Decimal, other: Decimal, part: Decimal
) -> None:
    assert savings_tax(base + extra, 2026, other, minimum=part) >= savings_tax(
        base, 2026, other, minimum=part
    )


@given(
    age=st.integers(min_value=0, max_value=110),
    children=st.lists(st.integers(min_value=0, max_value=60), max_size=6),
)
def test_minimum_is_at_least_the_taxpayer_minimum(age: int, children: list[int]) -> None:
    value = minimum(Person(age=age), [Dependant(age=child) for child in children])
    assert value >= D(5550)
