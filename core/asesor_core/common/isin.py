"""ISIN validation (ISO 6166) and generation of fictitious ISINs for the example data.

An ISIN has 12 characters: a 2-letter country prefix, 9 alphanumeric characters (the NSIN)
and a check digit. The check digit is computed by turning each letter into a number
(A=10 … Z=35) and applying the Luhn algorithm to the resulting string of digits.

The example ISINs in this project are **fictitious but valid**: their format and check
digit are correct, but they use a country prefix that is not assigned to any country, so
they can never match a real instrument.
"""

import re
from typing import Annotated

from pydantic import AfterValidator
from pydantic_core import PydanticCustomError

# Pydantic error type of an invalid ISIN, so adapters can tell it from other errors.
INVALID_ISIN_ERROR = "invalid_isin"

# "ZZ" is a user-assigned code in ISO 3166-1, so no country has it, and ISIN prefixes are
# country codes or a few codes for international securities (ISO 6166). The risk that a
# real ISIN starts with it is therefore very low, but it cannot be ruled out: ANNA does
# not publish the prefixes its members use. # TODO-VERIFY with ANNA if this ever matters.
FICTITIOUS_PREFIX = "ZZ"

_ISIN_PATTERN = re.compile(r"^[A-Z]{2}[A-Z0-9]{9}[0-9]$")
_NSIN_PATTERN = re.compile(r"^[A-Z0-9]{9}$")


def compute_check_digit(base: str) -> int:
    """Check digit for the first 11 characters of an ISIN."""
    if len(base) != 11 or not base.isalnum() or not base.isascii():
        raise ValueError(f"An ISIN base must have 11 alphanumeric characters: {base!r}")
    digits = "".join(str(int(char, 36)) for char in base.upper())
    total = 0
    # Luhn: double every digit in an even position counting from the right (starting at 0),
    # because the check digit, which would be the rightmost one, is not there yet.
    for position, char in enumerate(reversed(digits)):
        value = int(char)
        if position % 2 == 0:
            value *= 2
            if value > 9:
                value -= 9
        total += value
    return (10 - total % 10) % 10


def is_valid_isin(code: str) -> bool:
    """Whether `code` is an ISIN with a correct format and check digit.

    It does not check that the prefix is an assigned country code, so the project's
    fictitious ISINs are accepted. Use `is_fictitious_isin` to tell them apart.
    """
    if not _ISIN_PATTERN.fullmatch(code):
        return False
    return compute_check_digit(code[:11]) == int(code[11])


def generate_fictitious_isin(nsin: str) -> str:
    """Build a valid fictitious ISIN from a 9-character alphanumeric NSIN."""
    nsin = nsin.upper()
    if not _NSIN_PATTERN.fullmatch(nsin):
        raise ValueError(f"The NSIN must have 9 alphanumeric characters: {nsin!r}")
    base = FICTITIOUS_PREFIX + nsin
    return f"{base}{compute_check_digit(base)}"


def is_fictitious_isin(code: str) -> bool:
    """Whether `code` is a valid ISIN with the project's fictitious prefix."""
    return is_valid_isin(code) and code.startswith(FICTITIOUS_PREFIX)


def check_isin(code: str) -> str:
    """`code` if it is a valid ISIN; otherwise a validation error of type `invalid_isin`."""
    if not is_valid_isin(code):
        raise PydanticCustomError(
            INVALID_ISIN_ERROR, "'{isin}' is not a valid ISIN", {"isin": code}
        )
    return code


Isin = Annotated[str, AfterValidator(check_isin)]
"""A field that holds a valid ISIN (format and check digit)."""
