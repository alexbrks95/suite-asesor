"""Tests for the ISIN validator and the fictitious ISIN generator."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

from asesor_core.common.isin import (
    FICTITIOUS_PREFIX,
    compute_check_digit,
    generate_fictitious_isin,
    is_fictitious_isin,
    is_valid_isin,
)

# Real, public ISINs, used only as positive format cases.
REAL_ISINS = [
    "US0378331005",  # Apple Inc.
    "US5949181045",  # Microsoft Corp.
    "ES0113900J37",  # Banco Santander
    "DE0007164600",  # SAP SE
    "IE00B4L5Y983",  # iShares Core MSCI World UCITS ETF
]

NSIN = st.text(alphabet="ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789", min_size=9, max_size=9)


@pytest.mark.parametrize("isin", REAL_ISINS)
def test_real_isins_are_valid(isin: str) -> None:
    assert is_valid_isin(isin)


@pytest.mark.parametrize("isin", REAL_ISINS)
def test_real_isins_are_not_fictitious(isin: str) -> None:
    assert not is_fictitious_isin(isin)


@pytest.mark.parametrize(
    "code",
    [
        "US0378331006",  # wrong check digit
        "us0378331005",  # lower case
        "US037833100",  # 11 characters
        "US03783310055",  # 13 characters
        "1S0378331005",  # the prefix must be letters
        "US037833100A",  # the check digit must be a number
        "US03783-1005",  # non-alphanumeric character
        "",
    ],
)
def test_invalid_isins(code: str) -> None:
    assert not is_valid_isin(code)


def test_generate_fictitious_isin() -> None:
    isin = generate_fictitious_isin("000000001")

    # Checked by hand: "ZZ" -> 35 35, Luhn over 3535000000001 gives a check digit of 6.
    assert isin == "ZZ0000000016"
    assert isin.startswith(FICTITIOUS_PREFIX)
    assert is_valid_isin(isin)
    assert is_fictitious_isin(isin)


def test_generate_fictitious_isin_accepts_lower_case() -> None:
    assert generate_fictitious_isin("abc123def") == generate_fictitious_isin("ABC123DEF")


@pytest.mark.parametrize("nsin", ["12345678", "1234567890", "1234-6789", "ÑAB123456"])
def test_generate_fictitious_isin_rejects_invalid_nsin(nsin: str) -> None:
    with pytest.raises(ValueError):
        generate_fictitious_isin(nsin)


def test_check_digit_of_a_real_isin() -> None:
    assert compute_check_digit("US037833100") == 5


@pytest.mark.parametrize("base", ["US03783310", "US0378331005", "US03783-100"])
def test_check_digit_rejects_invalid_base(base: str) -> None:
    with pytest.raises(ValueError):
        compute_check_digit(base)


@given(NSIN)
def test_property_every_generated_isin_is_valid_and_fictitious(nsin: str) -> None:
    isin = generate_fictitious_isin(nsin)

    assert is_valid_isin(isin)
    assert is_fictitious_isin(isin)


@given(NSIN, st.integers(min_value=1, max_value=9))
def test_property_changing_the_check_digit_invalidates(nsin: str, shift: int) -> None:
    isin = generate_fictitious_isin(nsin)
    other_digit = (int(isin[-1]) + shift) % 10

    assert not is_valid_isin(isin[:-1] + str(other_digit))
