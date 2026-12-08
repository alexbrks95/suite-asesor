"""Tests for the switch against redemption simulator."""

from decimal import Decimal

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from pydantic import ValidationError

from asesor_core.tax.savings_base import SavingsPart
from asesor_core.tax.simulator import SimulationInput, simulate_transfer_vs_redemption

D = Decimal
TOLERANCE = D("1e-12")


def simulate(**overrides: object):
    values: dict[str, object] = {
        "initial_capital": D(10_000),
        "gross_return_pct": D(7),
        "ter_pcts": (D(0), D(0), D(0)),
        "years": 15,
        "switches": 2,
        "tax_year": 2026,
    }
    values.update(overrides)
    return simulate_transfer_vs_redemption(SimulationInput.model_validate(values))


def test_hand_checked_case() -> None:
    # 10,000 € at 7 % for 15 years, switches at the end of years 5 and 10, no charges.
    result = simulate()
    assert result.switch_years == (5, 10)

    a, b = result.transfer, result.redemption
    growth = D("1.07") ** 15
    assert abs(a.final_value_before_redemption - D(10_000) * growth) < TOLERANCE
    gain_a = D(10_000) * (growth - 1)
    assert abs(a.total_tax - (D(1140) + (gain_a - D(6000)) * D("0.21"))) < TOLERANCE

    taxed = [row for row in b.rows if row.tax]
    assert [row.year for row in taxed] == [5, 10, 15]
    first_gain = D(10_000) * (D("1.07") ** 5 - 1)
    assert abs(taxed[0].tax - first_gain * D("0.19")) < TOLERANCE

    assert round(a.final_value_after_redemption, 2) == D("24016.35")
    assert round(b.final_value_after_redemption, 2) == D("23296.70")
    assert result.difference > 0
    assert result.difference_pct is not None and result.difference_pct > 0


def test_without_switches_both_scenarios_match() -> None:
    result = simulate(switches=0, ter_pcts=(D("1.2"),), yearly_contribution=D(1000))
    assert result.transfer.final_value_after_redemption == (
        result.redemption.final_value_after_redemption
    )
    assert result.difference == 0


def test_transfer_has_no_tax_before_the_final_redemption() -> None:
    result = simulate()
    assert all(row.tax == 0 for row in result.transfer.rows[:-1])
    assert result.transfer.rows[-1].tax > 0


@pytest.mark.parametrize("gross", [D(0), D(-5)])
def test_no_return_or_losses_pay_no_tax_and_record_the_losses(gross: Decimal) -> None:
    result = simulate(gross_return_pct=gross, ter_pcts=(D(1), D(1), D(1)))
    for scenario in (result.transfer, result.redemption):
        assert scenario.total_tax == 0
        assert scenario.final_value_after_redemption < scenario.contributed
        recorded = scenario.pending_losses + scenario.expired_losses
        assert recorded and all(loss.part is SavingsPart.CAPITAL_GAINS for loss in recorded)


def test_losses_offset_other_income_and_are_a_saving() -> None:
    result = simulate(gross_return_pct=D(-5), other_savings_income=D(4000))
    switch_year = result.redemption.rows[4]
    assert switch_year.gain < 0
    assert switch_year.tax == -D(1000) * D("0.19")  # 25 % of 4,000 € offset at 19 %


def test_brackets_and_other_income_raise_the_tax() -> None:
    alone = simulate()
    on_top = simulate(other_savings_income=D(60_000))
    assert on_top.redemption.total_tax > alone.redemption.total_tax
    assert on_top.transfer.total_tax > alone.transfer.total_tax


def test_minimum_lowers_the_tax() -> None:
    assert simulate(savings_minimum=D(5550)).transfer.total_tax < simulate().transfer.total_tax


def test_each_fund_has_its_own_charges() -> None:
    cheap_last = simulate(ter_pcts=(D(2), D(2), D(0)))
    expensive_last = simulate(ter_pcts=(D(0), D(0), D(2)))
    assert cheap_last.transfer.final_value_before_redemption != (
        expensive_last.transfer.final_value_before_redemption
    )


def test_series_has_one_row_per_year() -> None:
    result = simulate(years=6, switches=1, ter_pcts=(D(0), D(0)))
    assert [row.tax_year for row in result.redemption.rows] == list(range(2026, 2032))
    assert [row.switch for row in result.redemption.rows] == [
        False,
        False,
        True,
        False,
        False,
        False,
    ]


@pytest.mark.parametrize(
    ("overrides", "message"),
    [
        ({"switches": 15, "ter_pcts": (D(0),) * 16}, "fewer switches"),
        ({"ter_pcts": (D(0),)}, "one value per fund"),
        ({"ter_pcts": (D(0), D(0), D(11))}, "within 0..10"),
    ],
)
def test_invalid_input(overrides: dict[str, object], message: str) -> None:
    with pytest.raises(ValidationError, match=message):
        simulate(**overrides)


def test_difference_pct_is_none_without_a_final_value() -> None:
    result = simulate()
    zero = result.redemption.model_copy(update={"final_value_after_redemption": D(0)})
    assert result.model_copy(update={"redemption": zero}).difference_pct is None


@settings(max_examples=40, deadline=None)
@given(
    gross=st.decimals(min_value=D(0), max_value=D(12), places=1),
    years=st.integers(min_value=2, max_value=20),
    data=st.data(),
)
def test_redeeming_never_leaves_more_invested_before_the_end(
    gross: Decimal, years: int, data: st.DataObject
) -> None:
    switches = data.draw(st.integers(min_value=0, max_value=min(3, years - 1)))
    result = simulate(
        gross_return_pct=gross, years=years, switches=switches, ter_pcts=(D(0),) * (switches + 1)
    )
    a, b = result.transfer, result.redemption
    assert b.final_value_before_redemption <= a.final_value_before_redemption + TOLERANCE
    assert a.total_tax >= 0 and b.total_tax >= 0
