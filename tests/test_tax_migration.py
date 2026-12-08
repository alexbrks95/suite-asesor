"""Tests for the migration plan from the current to a target portfolio."""

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import example, given, settings
from hypothesis import strategies as st

from asesor_core.common.clients import load_clients
from asesor_core.common.i18n import Language
from asesor_core.portfolio.data import Fund, LocalFundDataProvider, UnknownFundError
from asesor_core.portfolio.metrics import WeightsError, portfolio_weights, position_values
from asesor_core.portfolio.model import Lot, Portfolio, Position
from asesor_core.tax.migration import (
    MigrationAlertCode,
    MoveDateError,
    MoveKind,
    _months_before,
    _units_bought_back,
    migration_alert_text,
    moves_date,
    plan_migration,
)
from asesor_core.tax.savings_base import PendingLoss, SavingsPart

D = Decimal
PROVIDER = LocalFundDataProvider()
CLIENTS = load_clients()


def _portfolio(index: int) -> Portfolio:
    portfolio = CLIENTS[index].portfolio
    assert portfolio is not None
    return portfolio


CONSERVATIVE, MODERATE = _portfolio(0), _portfolio(1)

SPANISH_EQUITY, SPANISH_BONDS = "ZZFND0000070", "ZZFND0000088"
WORLD_INDEX, GLOBAL_BONDS, FLEXIBLE_BONDS = "ZZFND0000047", "ZZFND0000104", "ZZFND0000138"
ETF, UNREGISTERED, SMALL_SICAV = "ZZFND0000062", "ZZFND0000112", "ZZFND0000120"
TOLERANCE = D("1e-12")


def lot(day: str, units: str, price: str) -> Lot:
    return Lot(purchase_date=date.fromisoformat(day), units=D(units), unit_price=D(price))


def codes(plan) -> list[MigrationAlertCode]:
    return [alert.code for alert in plan.alerts]


def test_only_switches_cost_nothing() -> None:
    plan = plan_migration(
        CONSERVATIVE, {SPANISH_EQUITY: D(50), SPANISH_BONDS: D(50)}, PROVIDER, 2026
    )

    assert {move.kind for move in plan.moves} == {MoveKind.TRANSFER}
    assert plan.tax == 0
    assert plan.realised_gain == 0
    assert plan.tax_avoided > 0  # the conservative client's funds have gains
    assert plan.alerts == ()


def test_switch_keeps_the_oldest_lots_cost() -> None:
    plan = plan_migration(CONSERVATIVE, {SPANISH_EQUITY: D(100)}, PROVIDER, 2026)
    first = plan.moves_of(MoveKind.TRANSFER)[0]
    position = CONSERVATIVE.positions[0]
    assert first.origin_isin == position.isin
    assert first.units == position.units
    assert first.cost == position.cost


def test_moderate_client_with_an_etf() -> None:
    target = {WORLD_INDEX: D(50), GLOBAL_BONDS: D(30), FLEXIBLE_BONDS: D(20)}
    plan = plan_migration(MODERATE, target, PROVIDER, 2026)

    (sale,) = plan.moves_of(MoveKind.SALE)
    assert sale.origin_isin == ETF
    assert sale.gain is not None
    assert sale.gain == D(140) * D("98.35") - (D(80) * D("76.10") + D(60) * D("92.40"))
    assert MigrationAlertCode.SOLD_NOT_TRANSFERABLE in codes(plan)
    assert plan.alerts[0].rule_id == "TAX-TRF-ETF"
    # 2,137 € of gain at 19 %, and the tax would be higher if the switches were sales.
    assert plan.tax == sale.gain * D("0.19")
    assert plan.tax_if_all_sold > plan.tax
    assert {m.destination_isin for m in plan.moves_of(MoveKind.PURCHASE)} <= set(target)


def test_gain_and_loss_are_offset_in_the_same_plan() -> None:
    nav_sicav, nav_unregistered = D("41.20"), D("187.30")
    current = Portfolio(
        positions=(
            Position(isin=SMALL_SICAV, lots=(lot("2020-01-10", "100", "30.00"),)),
            Position(isin=UNREGISTERED, lots=(lot("2020-01-10", "10", "250.00"),)),
        )
    )
    plan = plan_migration(current, {SPANISH_EQUITY: D(100)}, PROVIDER, 2026)

    gains = sorted(move.gain or D(0) for move in plan.moves_of(MoveKind.SALE))
    assert gains == [D(10) * (nav_unregistered - 250), D(100) * (nav_sicav - 30)]
    assert plan.realised_gain == sum(gains, D(0))
    assert plan.tax == plan.realised_gain * D("0.19")
    assert MigrationAlertCode.LOSS_BUY_BACK in codes(plan)


def test_net_loss_pays_no_tax_and_is_carried_forward() -> None:
    current = Portfolio(
        positions=(Position(isin=UNREGISTERED, lots=(lot("2020-01-10", "10", "250.00"),)),)
    )
    plan = plan_migration(current, {SPANISH_EQUITY: D(100)}, PROVIDER, 2026)
    assert plan.tax == 0
    (pending,) = plan.pending_losses
    assert pending.part is SavingsPart.CAPITAL_GAINS
    assert pending.amount == D(10) * (250 - D("187.30"))


def test_other_income_and_earlier_losses_change_the_tax() -> None:
    target = {WORLD_INDEX: D(50), GLOBAL_BONDS: D(30), FLEXIBLE_BONDS: D(20)}
    base = plan_migration(MODERATE, target, PROVIDER, 2026)
    on_top = plan_migration(MODERATE, target, PROVIDER, 2026, other_savings_income=D(60_000))
    with_losses = plan_migration(
        MODERATE,
        target,
        PROVIDER,
        2026,
        pending=[PendingLoss(tax_year=2024, part=SavingsPart.CAPITAL_GAINS, amount=D(1000))],
    )
    assert on_top.tax > base.tax
    assert with_losses.tax == (base.realised_gain - 1000) * D("0.19")


def test_foreign_etf_bought_before_2022_can_be_switched() -> None:
    current = Portfolio(
        positions=(
            Position(
                isin=ETF, lots=(lot("2021-03-01", "50", "70.00"), lot("2023-03-01", "50", "85.00"))
            ),
        )
    )
    plan = plan_migration(current, {SPANISH_EQUITY: D(100)}, PROVIDER, 2026)

    (switch,) = plan.moves_of(MoveKind.TRANSFER)
    (sale,) = plan.moves_of(MoveKind.SALE)
    assert switch.units == D(50) and switch.cost == D(3500)
    assert sale.units == D(50) and sale.cost == D(4250)
    assert codes(plan)[0] is MigrationAlertCode.ETF_TRANSITIONAL
    assert plan.alerts[0].rule_id == "TAX-TRF-ETF-DT"


class _Funds:
    """Provider of a fixed set of funds."""

    def __init__(self, *funds: Fund) -> None:
        self._funds = {fund.isin: fund for fund in funds}

    def get_fund(self, isin: str) -> Fund:
        return self._funds[isin]

    def list_funds(self) -> tuple[Fund, ...]:
        return tuple(self._funds.values())


@pytest.mark.parametrize(
    "update",
    [
        {"listed_in_spain": True},
        {"cnmv_registered": False},
        {"unitholders": 400},
        {"unitholders": None},
        {"domicile": "US"},
    ],
)
def test_transitional_regime_needs_every_other_requirement(update: dict[str, object]) -> None:
    etf = PROVIDER.get_fund(ETF).model_copy(update=update)
    provider = _Funds(etf, PROVIDER.get_fund(SPANISH_EQUITY))
    current = Portfolio(positions=(Position(isin=ETF, lots=(lot("2021-03-01", "50", "70.00"),)),))
    plan = plan_migration(current, {SPANISH_EQUITY: D(100)}, provider, 2026)
    assert not plan.moves_of(MoveKind.TRANSFER)
    assert MigrationAlertCode.ETF_TRANSITIONAL not in codes(plan)


def test_buying_an_etf_is_a_purchase_with_an_alert() -> None:
    plan = plan_migration(CONSERVATIVE, {ETF: D(100)}, PROVIDER, 2026)
    assert {m.kind for m in plan.moves} == {MoveKind.SALE, MoveKind.PURCHASE}
    assert MigrationAlertCode.SOLD_FOR_PURCHASE in codes(plan)
    alert = next(a for a in plan.alerts if a.code is MigrationAlertCode.PURCHASE_NOT_TRANSFERABLE)
    assert (alert.isin, alert.rule_id) == (ETF, "TAX-TRF-ETF")


@pytest.mark.parametrize("client", [CONSERVATIVE, MODERATE])
def test_current_weights_as_target_move_nothing(client: Portfolio) -> None:
    # The weights are computed from the values, so they carry rounding residues (1E-23 €).
    plan = plan_migration(client, portfolio_weights(client, PROVIDER), PROVIDER, 2026)
    assert {m.kind for m in plan.moves} == {MoveKind.KEEP}
    assert plan.alerts == ()
    assert plan.tax == 0


def test_keeping_part_of_a_fund() -> None:
    plan = plan_migration(MODERATE, {WORLD_INDEX: D(100)}, PROVIDER, 2026)
    (keep,) = plan.moves_of(MoveKind.KEEP)
    assert keep.origin_isin == WORLD_INDEX
    assert keep.amount == position_values(MODERATE, PROVIDER)[WORLD_INDEX]


def test_loss_with_recent_purchases_is_deferred() -> None:
    # Half the holding is kept; the units sold (oldest) have a loss, and 4 units bought in
    # the two months before remain, so the loss on 4 of the 6 units sold is deferred.
    current = Portfolio(
        positions=(
            Position(
                isin=UNREGISTERED,
                lots=(lot("2020-01-10", "6", "250.00"), lot("2026-10-15", "4", "190.00")),
            ),
        )
    )
    nav = D("187.30")
    plan = plan_migration(current, {UNREGISTERED: D(40), SPANISH_EQUITY: D(60)}, PROVIDER, 2026)

    (sale,) = plan.moves_of(MoveKind.SALE)
    assert sale.units is not None
    assert abs(sale.units - D(6)) < TOLERANCE
    loss = D(6) * (nav - 250)
    assert abs(sale.deferred_loss - loss * 4 / 6) < TOLERANCE
    assert abs(plan.realised_gain - loss * 2 / 6) < TOLERANCE
    assert MigrationAlertCode.LOSS_DEFERRED in codes(plan)


def test_switch_as_a_hypothetical_sale_follows_the_buy_back_rule() -> None:
    # 6 of 10 units are switched at a loss of 10 € each, and the 4 bought in the two months
    # before remain: as a sale, the loss on 4 of the 6 units would be deferred.
    nav = PROVIDER.get_fund(SPANISH_BONDS).nav
    price = str(nav + 10)
    current = Portfolio(
        positions=(
            Position(
                isin=SPANISH_BONDS,
                lots=(lot("2020-01-10", "6", price), lot("2026-10-15", "4", price)),
            ),
        )
    )
    target = {SPANISH_BONDS: D(40), SPANISH_EQUITY: D(60)}
    plan = plan_migration(current, target, PROVIDER, 2026, other_savings_income=D(1000))

    (switch,) = plan.moves_of(MoveKind.TRANSFER)
    assert switch.gain is not None and abs(switch.gain - D(-60)) < TOLERANCE
    assert plan.tax == 0
    # Only the 20 € of loss not deferred would offset the other income, at 19 %.
    assert abs(plan.tax_avoided - D(-20) * D("0.19")) < TOLERANCE


def test_moves_date_must_be_in_the_tax_year_and_after_the_purchases() -> None:
    target = {SPANISH_EQUITY: D(100)}
    with pytest.raises(MoveDateError) as error:
        plan_migration(CONSERVATIVE, target, PROVIDER, 2026, on=date(2025, 12, 31))
    assert error.value.code == "tax_year"
    with pytest.raises(MoveDateError) as error:
        plan_migration(CONSERVATIVE, target, PROVIDER, 2025)  # dated at the 2026 NAVs
    assert error.value.code == "tax_year"

    late = Portfolio(
        positions=(Position(isin=SPANISH_BONDS, lots=(lot("2026-12-01", "10", "10.00"),)),)
    )
    with pytest.raises(MoveDateError) as error:
        plan_migration(late, target, PROVIDER, 2026)
    assert error.value.code == "before_purchase"
    assert moves_date(CONSERVATIVE, PROVIDER) == date(2026, 11, 30)


def test_units_bought_back_follow_the_aeat_procedure() -> None:
    start, on = date(2026, 9, 30), date(2026, 11, 30)
    old, recent = lot("2020-01-10", "10", "1"), lot("2026-10-15", "4", "1")
    # Fewer units left than bought in the window: only those left count.
    assert _units_bought_back([old, recent], [lot("2026-10-15", "3", "1")], start, on) == 3
    assert _units_bought_back([old, recent], [recent, lot("2026-11-01", "9", "1")], start, on) == 4
    # A single purchase in the window with nothing held before does not count.
    assert _units_bought_back([recent], [lot("2026-10-15", "2", "1")], start, on) == 0
    assert _units_bought_back([old], [old], start, on) == 0


@pytest.mark.parametrize(
    ("day", "months", "expected"),
    [
        ("2026-11-30", 2, "2026-09-30"),
        ("2026-04-30", 2, "2026-02-28"),
        ("2026-01-15", 2, "2025-11-15"),
    ],
)
def test_months_before(day: str, months: int, expected: str) -> None:
    assert _months_before(date.fromisoformat(day), months) == date.fromisoformat(expected)


def test_invalid_inputs() -> None:
    with pytest.raises(WeightsError):
        plan_migration(CONSERVATIVE, {SPANISH_EQUITY: D(90)}, PROVIDER, 2026)
    with pytest.raises(UnknownFundError):
        plan_migration(CONSERVATIVE, {"ZZFND9999990": D(100)}, PROVIDER, 2026)
    with pytest.raises(ValueError, match="cannot be negative"):
        plan_migration(CONSERVATIVE, {SPANISH_EQUITY: D(100)}, PROVIDER, 2026, D(-1))


@pytest.mark.parametrize("lang", list(Language))
def test_every_alert_has_a_text_with_its_rule(lang: Language) -> None:
    current = Portfolio(
        positions=(
            Position(
                isin=ETF, lots=(lot("2021-03-01", "50", "70.00"), lot("2023-03-01", "50", "85.00"))
            ),
            Position(
                isin=UNREGISTERED,
                lots=(lot("2020-01-10", "6", "250.00"), lot("2026-10-15", "4", "190.00")),
            ),
            Position(isin=SPANISH_BONDS, lots=(lot("2020-01-10", "1000", "10.00"),)),
        )
    )
    target = {UNREGISTERED: D(3), SPANISH_EQUITY: D(67), SMALL_SICAV: D(30)}
    plan = plan_migration(current, target, PROVIDER, 2026)
    assert set(codes(plan)) == set(MigrationAlertCode)
    for alert in plan.alerts:
        text = migration_alert_text(alert, PROVIDER, lang)
        assert alert.rule_id in text
        assert PROVIDER.get_fund(alert.isin).name.get(lang) in text


def test_alert_text_formats_dates_and_amounts() -> None:
    current = Portfolio(positions=(Position(isin=ETF, lots=(lot("2021-03-01", "50", "70.00"),)),))
    plan = plan_migration(current, {SPANISH_EQUITY: D(100)}, PROVIDER, 2026)
    text = migration_alert_text(plan.alerts[0], PROVIDER, Language.ES)
    assert "01/01/2022" in text


# --- Properties -----------------------------------------------------------------------------

TARGET_FUNDS = [SPANISH_EQUITY, SPANISH_BONDS, WORLD_INDEX, GLOBAL_BONDS, ETF, SMALL_SICAV]
CLIENT_PORTFOLIOS = [c.portfolio for c in CLIENTS if c.portfolio is not None]


@settings(max_examples=40, deadline=None)
@given(
    client=st.sampled_from(CLIENT_PORTFOLIOS),
    weights=st.lists(st.integers(min_value=1, max_value=10), min_size=1, max_size=6),
)
# A switch whose amount / NAV rounds up to every unit held left a residue to sell from no lots.
@example(client=CLIENT_PORTFOLIOS[0], weights=[8, 8, 10])
def test_money_is_conserved(client: Portfolio, weights: list[int]) -> None:
    target = {
        isin: D(w) * 100 / sum(weights) for isin, w in zip(TARGET_FUNDS, weights, strict=False)
    }
    target[TARGET_FUNDS[0]] += 100 - sum(target.values(), D(0))
    plan = plan_migration(client, target, PROVIDER, 2026)
    values = position_values(client, PROVIDER)

    for isin, value in values.items():
        out = sum((m.amount for m in plan.moves if m.origin_isin == isin), D(0))
        assert abs(out - value) < TOLERANCE
    for isin, weight in target.items():
        into = sum(
            (
                m.amount
                for m in plan.moves
                if (m.destination_isin or m.origin_isin) == isin and m.kind is not MoveKind.SALE
            ),
            D(0),
        )
        assert abs(into - plan.total_value * weight / 100) < TOLERANCE
    sold = sum((m.amount for m in plan.moves_of(MoveKind.SALE)), D(0))
    bought = sum((m.amount for m in plan.moves_of(MoveKind.PURCHASE)), D(0))
    assert abs(sold - bought) < TOLERANCE
