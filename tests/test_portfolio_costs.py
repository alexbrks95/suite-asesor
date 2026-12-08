"""Tests for the cumulative effect of costs and whether each fund earns them (`fees.py`), and
for ALR-TER, which flags charges above the category's reference not made up for by results."""

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from asesor_core.common.clients import load_clients
from asesor_core.common.i18n import Language
from asesor_core.portfolio.alerts import portfolio_alerts
from asesor_core.portfolio.data import Fund, FundCategory, LocalFundDataProvider
from asesor_core.portfolio.fees import (
    CostVerdict,
    cost_justification,
    project_fee_cost,
    reference_ter,
)
from asesor_core.portfolio.history import PriceHistory, month_end, next_month_end
from asesor_core.portfolio.metrics import portfolio_weights
from asesor_core.portfolio.performance import Period
from asesor_core.portfolio.rules import (
    FeeAssumptions,
    PortfolioRuleId,
    load_portfolio_rules,
    portfolio_message,
)

RULES = load_portfolio_rules()
REAL = LocalFundDataProvider()
CLIENTS = load_clients()

# --- Cumulative effect of costs -------------------------------------------------------------

ASSUMPTIONS = FeeAssumptions(gross_return_pct=Decimal("4"), horizons_years=(1, 2))


def test_cumulative_cost_by_hand() -> None:
    projection = project_fee_cost(Decimal(10_000), Decimal("1.20"), Decimal("0.90"), ASSUMPTIONS)

    # Year 1: current 10,000 x 1.028 = 10,280; typical 10,000 x 1.031 = 10,310; no charges
    # 10,000 x 1.04 = 10,400.
    year1 = projection.at(1)
    assert year1.value_with_costs == Decimal("10280")
    assert year1.value_reference == Decimal("10310")
    assert year1.value_without_costs == Decimal("10400")
    assert year1.cost_vs_reference == Decimal("30")
    assert year1.fee_cost == Decimal("120")
    # Year 2: 10,280 x 1.028 = 10,567.84; 10,310 x 1.031 = 10,629.61; 10,400 x 1.04 = 10,816.
    # The charges also take the return the first year's charges would have earned.
    year2 = projection.at(2)
    assert year2.cost_vs_reference == Decimal("10629.61") - Decimal("10567.84")
    assert year2.fee_cost == Decimal("248.16")
    assert [h.year for h in projection.horizons] == [1, 2]
    assert projection.at(0).fee_cost == projection.at(0).cost_vs_reference == 0
    assert not projection.cheaper_than_reference


def test_without_charges_nothing_is_paid() -> None:
    projection = project_fee_cost(Decimal(5000), Decimal(0), Decimal(0), RULES.fee_projection)

    assert all(year.fee_cost == 0 == year.cost_vs_reference for year in projection.years)
    assert projection.reduction_in_yield_pct == 0


def test_the_cost_grows_with_the_horizon() -> None:
    projection = project_fee_cost(
        Decimal(100_000), Decimal("1.7"), Decimal("1.4"), RULES.fee_projection
    )
    costs = [year.fee_cost for year in projection.horizons]
    extra = [year.cost_vs_reference for year in projection.horizons]

    assert len(projection.years) == 31
    assert costs == sorted(costs) and costs[0] > 0
    assert extra == sorted(extra) and extra[0] > 0


def test_a_portfolio_cheaper_than_typical_has_a_negative_difference() -> None:
    projection = project_fee_cost(Decimal(10_000), Decimal("0.25"), Decimal("1.40"), ASSUMPTIONS)

    assert projection.cheaper_than_reference
    assert projection.at(2).cost_vs_reference < 0 < projection.at(2).fee_cost


@given(
    ter=st.decimals(min_value=0, max_value=5, places=2),
    reference=st.decimals(min_value=0, max_value=5, places=2),
    gross=st.decimals(min_value=-5, max_value=10, places=1),
)
def test_reduction_in_yield_equals_the_ter(
    ter: Decimal, reference: Decimal, gross: Decimal
) -> None:
    assumptions = FeeAssumptions(gross_return_pct=gross, horizons_years=(10,))
    projection = project_fee_cost(Decimal(10_000), ter, reference, assumptions)

    assert projection.reduction_in_yield_pct == ter
    assert projection.net_return_pct == gross - ter
    for before, after in zip(projection.years, projection.years[1:], strict=False):
        with_return = after.value_with_costs / before.value_with_costs - 1
        reference_return = after.value_reference / before.value_reference - 1
        without_return = after.value_without_costs / before.value_without_costs - 1
        assert abs((without_return - with_return) * 100 - ter) < Decimal("1e-20")
        assert abs((reference_return - with_return) * 100 - (ter - reference)) < Decimal("1e-20")
        assert after.fee_cost >= before.fee_cost


def test_reference_ter_weights_each_fund_by_its_category() -> None:
    # Bonds (0.83 %) and equity (1.43 %), half and half.
    weights = {"AAFND0000134": Decimal(50), "AAFND0000043": Decimal(50)}

    assert reference_ter(weights, REAL, RULES) == Decimal("1.13")


def test_case_costs_against_typical_charges() -> None:
    cheaper = []
    for example in CLIENTS:
        assert example.portfolio is not None
        weights = portfolio_weights(example.portfolio, REAL)
        ter = sum((w * REAL.get_fund(isin).ter_pct for isin, w in weights.items()), Decimal(0))
        projection = project_fee_cost(
            Decimal(100_000), ter / 100, reference_ter(weights, REAL, RULES), RULES.fee_projection
        )
        cheaper.append(projection.cheaper_than_reference)

    # Case 1: three funds that charge more than their categories; cases 2 and 3: cheaper.
    assert cheaper == [False, True, True]


# --- Whether each fund earns its charges ----------------------------------------------------

END = month_end(2026, 11)
BENCHMARK = "Test index"
CASH_MONTHLY = 0.002
PATTERN = [0.03, -0.02, 0.015, -0.01, 0.025, -0.03, 0.01, 0.005, -0.015, 0.02, 0.0, -0.005]


def _months_before(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 - months
    return month_end(index // 12, index % 12 + 1)


def _history(name: str, returns: list[float]) -> PriceHistory:
    """A base-100 history with these monthly returns, ending in November 2026."""
    dates, values = [_months_before(END, len(returns))], [100.0]
    for value in returns:
        dates.append(next_month_end(dates[-1]))
        values.append(values[-1] * (1 + value))
    assert dates[-1] == END
    return PriceHistory(name=name, dates=tuple(dates), values=tuple(values))


MONTHS = 72
BENCH_RETURNS = (PATTERN * 6)[:MONTHS]
CASH = _history("cash", [CASH_MONTHLY] * MONTHS)
INDEX = _history(BENCHMARK, BENCH_RETURNS)


def _fund(isin: str, ter: str, category: FundCategory = FundCategory.EQUITY) -> Fund:
    template = REAL.get_fund("AAFND0000035")  # actively managed global equity
    return template.model_copy(
        update={"isin": isin, "ter_pct": Decimal(ter), "category": category, "benchmark": BENCHMARK}
    )


def _nav(isin: str, alpha: float, months: int = MONTHS, noise: float = 0.0) -> PriceHistory:
    """Benchmark returns plus `alpha` a year (beta 1), over the last `months` months."""
    returns = [
        r + alpha / 12 + (noise if k % 2 else -noise) for k, r in enumerate(BENCH_RETURNS[-months:])
    ]
    return _history(isin, returns)


class FakeProvider:
    def __init__(self, funds: dict[str, tuple[Fund, PriceHistory]], cash_benchmark: bool = False):
        self.funds = funds
        self.cash_benchmark = cash_benchmark

    def get_fund(self, isin: str) -> Fund:
        return self.funds[isin][0]

    def list_funds(self) -> tuple[Fund, ...]:
        return tuple(fund for fund, _ in self.funds.values())

    def get_nav_history(self, isin: str) -> PriceHistory:
        return self.funds[isin][1]

    def get_benchmark_history(self, benchmark: str) -> PriceHistory:
        return CASH if self.cash_benchmark else INDEX

    def get_risk_free_history(self) -> PriceHistory:
        return CASH


# Equity reference: 1.43 %.
PROVIDER = FakeProvider(
    {
        "EXPENSIVE_LOSING": (_fund("EXPENSIVE_LOSING", "2.00"), _nav("EXPENSIVE_LOSING", -0.01)),
        "EXPENSIVE_EARNING": (_fund("EXPENSIVE_EARNING", "2.00"), _nav("EXPENSIVE_EARNING", 0.01)),
        "CHEAP_LOSING": (_fund("CHEAP_LOSING", "1.00"), _nav("CHEAP_LOSING", -0.01)),
        "YOUNG": (_fund("YOUNG", "2.00"), _nav("YOUNG", -0.01, months=40)),
        "TOO_YOUNG": (_fund("TOO_YOUNG", "2.00"), _nav("TOO_YOUNG", -0.05, months=30)),
    }
)


def test_net_alpha_decides_whether_the_charges_are_covered() -> None:
    costs = cost_justification(PROVIDER.funds, PROVIDER, RULES)
    by_isin = {c.isin: c for c in costs}

    losing, earning = by_isin["EXPENSIVE_LOSING"], by_isin["EXPENSIVE_EARNING"]
    assert losing.net_alpha == pytest.approx(-0.01)
    assert losing.months == 60 and losing.verdict is CostVerdict.NOT_COVERED
    assert losing.above_reference and losing.unjustified
    assert earning.net_alpha == pytest.approx(0.01)
    assert earning.verdict is CostVerdict.COVERED and not earning.unjustified
    excess = earning.excess_return[Period.Y3]
    assert excess is not None and excess > 0
    # Below its category's reference: not covered, but not unjustified.
    cheap = by_isin["CHEAP_LOSING"]
    assert cheap.reference_ter_pct == Decimal("1.43")
    assert cheap.verdict is CostVerdict.NOT_COVERED and not cheap.unjustified


def test_three_years_when_there_are_not_five_and_no_verdict_below_three() -> None:
    by_isin = {c.isin: c for c in cost_justification(PROVIDER.funds, PROVIDER, RULES)}

    young, too_young = by_isin["YOUNG"], by_isin["TOO_YOUNG"]
    assert young.months == 36 and young.excess_return[Period.Y5] is None
    assert young.verdict is CostVerdict.NOT_COVERED
    assert too_young.verdict is CostVerdict.NO_DATA
    assert too_young.months is None and too_young.net_alpha is None
    assert not too_young.unjustified


def test_a_fund_compared_with_the_cash_rate_uses_its_mean_excess_return() -> None:
    fund = _fund("MONEY", "0.50", FundCategory.MONEY_MARKET)
    returns = [CASH_MONTHLY - 0.003 / 12 + (0.0002 if k % 2 else -0.0002) for k in range(MONTHS)]
    provider = FakeProvider({"MONEY": (fund, _history("MONEY", returns))}, cash_benchmark=True)

    (cost,) = cost_justification(["MONEY"], provider, RULES)

    assert cost.net_alpha == pytest.approx(-0.003)
    assert cost.verdict is CostVerdict.NOT_COVERED and cost.unjustified


# --- ALR-TER --------------------------------------------------------------------------------


def _ter_alerts(isin: str) -> list[dict[str, Decimal | int | str]]:
    alerts = portfolio_alerts({isin: Decimal(100)}, PROVIDER, RULES)
    return [a.params for a in alerts if a.rule_id is PortfolioRuleId.TER]


def test_ter_alert_only_when_charges_are_high_and_not_made_up_for() -> None:
    (params,) = _ter_alerts("EXPENSIVE_LOSING")

    assert params["fund_isin"] == "EXPENSIVE_LOSING"
    assert params["ter_pct"] == Decimal("2.00") and params["reference_pct"] == Decimal("1.43")
    assert params["months"] == 60
    assert Decimal(params["alpha_pct"]) == pytest.approx(Decimal(-1))
    assert _ter_alerts("EXPENSIVE_EARNING") == []  # high, but covered
    assert _ter_alerts("CHEAP_LOSING") == []  # not covered, but not high
    assert _ter_alerts("YOUNG")[0]["months"] == 36


def test_no_ter_alert_without_three_years_of_history() -> None:
    assert _ter_alerts("TOO_YOUNG") == []


def test_ter_alert_at_the_reference_is_not_raised() -> None:
    fund = _fund("AT_REFERENCE", "1.43")
    provider = FakeProvider({"AT_REFERENCE": (fund, _nav("AT_REFERENCE", -0.02))})
    alerts = portfolio_alerts({"AT_REFERENCE": Decimal(100)}, provider, RULES)

    assert PortfolioRuleId.TER not in {a.rule_id for a in alerts}


def test_ter_alert_message() -> None:
    (alert,) = [
        a
        for a in portfolio_alerts({"AAFND0000035": Decimal(100)}, REAL, RULES)
        if a.rule_id is PortfolioRuleId.TER
    ]
    text = portfolio_message(alert, RULES, REAL, Language.ES)

    assert text.startswith(
        "Fondo Renta Variable Global Selección (demo) tiene unos gastos corrientes del 1,85 %,"
        " por encima de la referencia de su categoría (1,43 %), y en los últimos 60 meses"
    )
    assert "sus resultados no han compensado ese coste" in text
    assert "−" in text or "-" in text  # a negative alpha
    assert portfolio_message(alert, RULES, REAL, Language.EN).endswith(
        "its results have not made up for that cost."
    )


# --- Demo data ------------------------------------------------------------------------------


def test_demo_funds_show_both_cases() -> None:
    costs = {
        c.isin: c for c in cost_justification([f.isin for f in REAL.list_funds()], REAL, RULES)
    }

    # Charges above the reference for bond funds, made up for by the results.
    bond = costs["AAFND0000134"]
    assert bond.category is FundCategory.BONDS and bond.above_reference
    assert bond.verdict is CostVerdict.COVERED
    assert costs["AAFND0000118"].verdict is CostVerdict.COVERED  # European value
    # Charges above the reference, not made up for.
    assert {isin for isin, c in costs.items() if c.unjustified} == {
        "AAFND0000019",
        "AAFND0000027",
        "AAFND0000035",
        "AAFND0000126",
    }
    # Index funds trail their index by about their charges.
    world = costs["AAFND0000043"]
    assert world.net_alpha is not None and -0.005 < world.net_alpha < 0


def test_case_alerts_name_each_fund_whose_charges_are_not_justified() -> None:
    by_case = []
    for example in CLIENTS:
        assert example.portfolio is not None
        weights = portfolio_weights(example.portfolio, REAL)
        alerts = portfolio_alerts(weights, REAL, RULES)
        by_case.append([a.params["fund_isin"] for a in alerts if a.rule_id is PortfolioRuleId.TER])

    assert by_case == [
        ["AAFND0000019", "AAFND0000027", "AAFND0000035"],  # by weight
        [],  # its active bond fund charges more than its category, but has covered it
        ["AAFND0000126"],
    ]
