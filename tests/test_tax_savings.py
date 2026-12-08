"""Tests for the savings income tax scale and `savings_tax`."""

from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given
from hypothesis import strategies as st

from asesor_core.common.config import ConfigError
from asesor_core.common.paths import PROJECT_ROOT
from asesor_core.tax.savings_base import savings_base
from asesor_core.tax.savings_tax import (
    TAX_RULES_PATH,
    UnknownTaxYearError,
    load_tax_rules,
    savings_tax,
)

RULES = load_tax_rules()
YEARS = sorted(RULES.tax_years)

amounts = st.decimals(min_value=Decimal(0), max_value=Decimal(1_000_000), places=2, allow_nan=False)
positive_amounts = st.decimals(
    min_value=Decimal("0.01"), max_value=Decimal(1_000_000), places=2, allow_nan=False
)
years = st.sampled_from(YEARS)


@pytest.mark.parametrize("year", [2025, 2026])
@pytest.mark.parametrize(
    ("base", "expected"),
    [
        ("6000", "1140"),
        ("50000", "10380"),
        ("200000", "44880"),
        ("300000", "71880"),
        ("400000", "101880"),
    ],
)
def test_tax_at_each_bracket_limit(year: int, base: str, expected: str) -> None:
    # Ley 35/2006, arts. 66.1 and 76: 19/21/23/27/30 % with cuts at 6k/50k/200k/300k.
    assert savings_tax(Decimal(base), year) == Decimal(expected)


def test_tax_just_above_a_limit_uses_the_next_rate() -> None:
    assert savings_tax(Decimal("6000.01"), 2025) == Decimal("1140.0021")


def test_zero_base_pays_no_tax() -> None:
    assert savings_tax(Decimal(0), 2025) == 0
    assert savings_tax(Decimal(0), 2025, other_savings_income=Decimal(80_000)) == 0


def test_negative_base_pays_no_tax_and_never_lowers_other_income_tax() -> None:
    assert savings_tax(Decimal(-5000), 2025) == 0
    assert savings_tax(Decimal(-5000), 2025, other_savings_income=Decimal(20_000)) == 0


def test_tax_is_incremental_on_top_of_other_income() -> None:
    # 1,000 € on top of 5,500 €: 500 € at 19 % and 500 € at 21 %.
    tax = savings_tax(Decimal(1000), 2025, other_savings_income=Decimal(5500))
    assert tax == Decimal("200")


def test_negative_other_income_is_rejected() -> None:
    with pytest.raises(ValueError, match="cannot be negative"):
        savings_tax(Decimal(1000), 2025, other_savings_income=Decimal(-1))


def test_unknown_tax_year() -> None:
    with pytest.raises(UnknownTaxYearError, match="2024"):
        savings_tax(Decimal(1000), 2024)


def test_tax_is_never_rounded() -> None:
    assert savings_tax(Decimal("0.01"), 2025) == Decimal("0.0019")


def test_max_rate_is_thirty_percent() -> None:
    for year in YEARS:
        assert RULES.scale(year).max_rate_pct == Decimal(30)


@given(base=amounts, extra=amounts, year=years, other=amounts)
def test_tax_is_monotone(base: Decimal, extra: Decimal, year: int, other: Decimal) -> None:
    assert savings_tax(base + extra, year, other) >= savings_tax(base, year, other)


@given(base=amounts, extra=positive_amounts, year=years, other=amounts)
def test_marginal_rate_never_exceeds_the_maximum(
    base: Decimal, extra: Decimal, year: int, other: Decimal
) -> None:
    marginal = (savings_tax(base + extra, year, other) - savings_tax(base, year, other)) / extra
    assert 0 <= marginal <= RULES.scale(year).max_rate_pct / 100


@given(base=amounts, year=years, other=amounts)
def test_tax_with_other_income_is_at_least_the_tax_without(
    base: Decimal, year: int, other: Decimal
) -> None:
    assert savings_tax(base, year, other) >= savings_tax(base, year)


@given(base=amounts, split=st.floats(min_value=0, max_value=1), year=years)
def test_splitting_the_base_does_not_change_the_total(
    base: Decimal, split: float, year: int
) -> None:
    first = (base * Decimal(str(split))).quantize(Decimal("0.01"))
    second = base - first
    total = savings_tax(first, year) + savings_tax(second, year, other_savings_income=first)
    assert total == savings_tax(base, year)


# --- Configuration ------------------------------------------------------------------------


def _write_variant(tmp_path: Path, change: Any) -> Path:
    data = yaml.safe_load(TAX_RULES_PATH.read_text(encoding="utf-8"))
    change(data)
    path = tmp_path / "tax.yaml"
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def _brackets(data: dict[str, Any]) -> list[dict[str, Any]]:
    return data["tax_years"][2025]["savings_brackets"]


def _minimum(data: dict[str, Any]) -> dict[str, Any]:
    return data["tax_years"][2025]["personal_minimum"]


def test_losses_are_lost_at_once_without_carry_forward(tmp_path: Path) -> None:
    def no_carry_forward(data: dict[str, Any]) -> None:
        data["tax_years"][2025]["offsetting"]["carry_forward_years"] = 0

    rules = load_tax_rules(_write_variant(tmp_path, no_carry_forward))
    result = savings_base(Decimal(-100), Decimal(0), 2025, rules=rules)
    assert result.pending == ()
    assert [item.amount for item in result.expired] == [Decimal(100)]


def test_yaml_has_metadata_and_every_year() -> None:
    assert RULES.version
    assert YEARS == [2025, 2026]


@pytest.mark.parametrize(
    ("change", "message"),
    [
        (lambda d: _brackets(d)[0].update(lower="100"), "start at 0"),
        (lambda d: _brackets(d)[2].update(lower="6000"), "strictly increasing"),
        (lambda d: _brackets(d)[4].update(state_pct="1"), "must not decrease"),
        (lambda d: _brackets(d)[0].update(state_pct="-1"), "greater than or equal"),
        (lambda d: d.update(rules=[]), "rules"),
        (lambda d: d["rules"].append(d["rules"][0]), "unique"),
        (lambda d: d["rules"][0].update(id="TAX-OTHER"), "TAX-SAV"),
        (lambda d: _minimum(d).update(descendants=["2400", "-1"]), "cannot be negative"),
        (lambda d: _minimum(d).update(elderly_age=65), "elderly_age"),
        (lambda d: _minimum(d).update(severe_disability_degree_pct=33), "severe_disability"),
        (lambda d: d["tax_years"].update({2024: d["tax_years"][2025]}), "outside"),
    ],
)
def test_invalid_yaml_is_rejected(tmp_path: Path, change: Any, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load_tax_rules(_write_variant(tmp_path, change))


def test_custom_rules_can_be_passed() -> None:
    rules = load_tax_rules(TAX_RULES_PATH)
    assert savings_tax(Decimal(6000), 2026, rules=rules) == Decimal(1140)


def test_every_tax_rule_is_in_the_regulatory_matrix() -> None:
    matrix = (PROJECT_ROOT / "docs" / "regulatory_matrix.md").read_text(encoding="utf-8")
    for rule_id in RULES.rule_ids():
        assert f"| {rule_id} |" in matrix, f"add {rule_id} to docs/regulatory_matrix.md"
