"""Migration plan: from the client's current portfolio to a target portfolio, with its tax cost.

The target portfolio is always an illustrative example written by the advisor, never a
recommendation. The plan works at the funds' latest net asset values:

1. Each current fund keeps what the target gives it; the rest is released. Each target fund
   receives what it lacks.
2. Released money goes by **switch** (traspaso, art. 94) where both funds qualify: no tax,
   and the new units keep the acquisition cost and dates. Funds are matched in the order of
   the current portfolio and of the target. Units of a foreign ETF bought before 2022 may be
   switched too (transitional provision 36).
3. Everything else released is **sold**: units are taken oldest first (FIFO) after any
   switch from the same fund, and the gain or loss is computed. The money buys what the
   target funds still lack (**purchases**).
4. The tax is what the sales add to the year's tax: their net gain is offset with the other
   savings income and earlier losses (art. 49, `savings_base`), taxed at the savings scale,
   and the tax on the other income alone is subtracted. The tax avoided is the extra tax if
   every switch had been a sale (with the same buy-back rule as the sales). It is negative
   when the switches defer losses that a sale would offset this year.
5. A loss is not computed while units of the same fund bought within two months before the
   sale remain (art. 33.5.f), following the AEAT's procedure: units bought in the window
   count as bought back up to the units left after the sale, unless they were a single
   purchase and no units were held when the window began. Buying the same fund back in the
   two months after the sale would also defer the loss: an alert says so.

The moves are dated on one day of the tax year, after every purchase of the current lots
(gains are computed in the year of the transfer, Ley 35/2006, art. 14.1.c).

The tax is shown as a cost; the amounts to invest are not reduced by it. Amounts are
`Decimal`, never rounded. The result carries alert codes, rule ids and parameters, never
sentences.
"""

from collections.abc import Mapping, Sequence
from datetime import date
from decimal import ROUND_DOWN, Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field, computed_field

from asesor_core.common.i18n import Language, format_amount, format_date, translate
from asesor_core.portfolio.data import Fund, FundDataProvider
from asesor_core.portfolio.metrics import validate_weights
from asesor_core.portfolio.model import Lot, Portfolio
from asesor_core.suitability.fit import FitOutcome, FitRules, assess_fit
from asesor_core.suitability.profile import SuitabilityAssessment
from asesor_core.tax.fifo import redeem_fifo
from asesor_core.tax.savings_base import PendingLoss, savings_base
from asesor_core.tax.savings_tax import (
    BUY_BACK_RULE,
    TRANSFER_ETF_RULE,
    TRANSFER_ETF_TRANSITIONAL_RULE,
    TRANSFER_RULE,
    TaxRules,
    TaxYear,
    default_tax_rules,
)
from asesor_core.tax.transfers import TransferReason, TransferReasonCode, is_transferable

_ZERO = Decimal(0)
_HUNDRED = Decimal(100)
_NEGLIGIBLE = Decimal("0.005")  # euros: half a cent


class MoveKind(StrEnum):
    KEEP = "keep"
    TRANSFER = "transfer"
    SALE = "sale"
    PURCHASE = "purchase"


class MigrationAlertCode(StrEnum):
    SOLD_NOT_TRANSFERABLE = "sold_not_transferable"
    SOLD_FOR_PURCHASE = "sold_for_purchase"
    ETF_TRANSITIONAL = "etf_transitional"
    PURCHASE_NOT_TRANSFERABLE = "purchase_not_transferable"
    LOSS_BUY_BACK = "loss_buy_back"
    LOSS_DEFERRED = "loss_deferred"


class MoveDateError(ValueError):
    """The date of the moves is not in the tax year, or comes before a purchase of the lots."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code  # "tax_year" or "before_purchase"; the adapters translate it


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class Move(_Frozen):
    """One step of the plan. Amounts are euros at the latest net asset value."""

    kind: MoveKind
    origin_isin: str | None = None
    destination_isin: str | None = None
    amount: Decimal = Field(ge=0)
    units: Decimal | None = Field(default=None, description="Units of the origin fund")
    cost: Decimal | None = Field(default=None, description="Acquisition cost of those units")
    deferred_loss: Decimal = Field(default=_ZERO, le=0)

    @computed_field
    @property
    def gain(self) -> Decimal | None:
        """Gain or loss of a sale or switch (deferred, not taxed, for a switch)."""
        return None if self.cost is None else self.amount - self.cost


class MigrationAlert(_Frozen):
    code: MigrationAlertCode
    rule_id: str
    isin: str
    params: dict[str, int | str | Decimal] = {}


class MigrationPlan(_Frozen):
    """The moves, their tax cost and alerts. The target is an illustrative example."""

    tax_year: int
    on: date
    total_value: Decimal
    target_weights: dict[str, Decimal]
    moves: tuple[Move, ...]
    tax: Decimal = Field(description="Extra tax the sales cause in the tax year")
    tax_if_all_sold: Decimal
    pending_losses: tuple[PendingLoss, ...]
    alerts: tuple[MigrationAlert, ...]

    def moves_of(self, kind: MoveKind) -> tuple[Move, ...]:
        return tuple(move for move in self.moves if move.kind is kind)

    @computed_field
    @property
    def realised_gain(self) -> Decimal:
        """Net gain of the sales that is computed this year (deferred losses left out)."""
        return sum(
            ((move.gain or _ZERO) - move.deferred_loss for move in self.moves_of(MoveKind.SALE)),
            _ZERO,
        )

    @computed_field
    @property
    def tax_avoided(self) -> Decimal:
        """Extra tax there would be if every switch were a sale; negative when the switches
        defer losses that a sale would offset this year."""
        return self.tax_if_all_sold - self.tax


def _months_before(day: date, months: int) -> date:
    month = day.month - months
    year = day.year + (month - 1) // 12
    month = (month - 1) % 12 + 1
    for last_day in (day.day, 30, 29, 28):
        try:
            return date(year, month, last_day)
        except ValueError:
            continue
    raise AssertionError("unreachable")  # pragma: no cover


def _units_bought_back(lots: Sequence[Lot], left: Sequence[Lot], start: date, on: date) -> Decimal:
    """Units counted as bought back when a holding with `lots` is sold down to `left` (AEAT)."""
    window = [lot for lot in lots if start <= lot.purchase_date <= on]
    if not window:
        return _ZERO
    held_before = any(lot.purchase_date < start for lot in lots)
    if len(window) == 1 and not held_before:
        return _ZERO
    bought = sum((lot.units for lot in window), _ZERO)
    remaining = sum((lot.units for lot in left), _ZERO)
    return min(bought, remaining)


def _deferred_loss(
    gain: Decimal, units: Decimal, lots: Sequence[Lot], left: Sequence[Lot], start: date, on: date
) -> Decimal:
    """Part of the loss of selling `units` (from `lots`, leaving `left`) that is not computed
    because units bought back remain (art. 33.5.f); zero for a gain."""
    if gain >= 0:
        return _ZERO
    return gain * min(_units_bought_back(lots, left, start, on), units) / units


def moves_date(current: Portfolio, provider: FundDataProvider) -> date:
    """Default date of the moves: the latest net asset value date of the current funds."""
    return max(provider.get_fund(isin).nav_date for isin in current.isins)


def check_moves_date(current: Portfolio, on: date, tax_year: int) -> None:
    """Raise `MoveDateError` unless `on` is in `tax_year` and after every purchase."""
    if on.year != tax_year:
        raise MoveDateError("tax_year", f"the moves dated {on} are not in tax year {tax_year}")
    last = max(lot.purchase_date for position in current.positions for lot in position.lots)
    if last > on:
        raise MoveDateError(
            "before_purchase", f"the moves dated {on} come before a purchase on {last}"
        )


def _transitional_units(
    fund: Fund, lots: Sequence[Lot], year: TaxYear, reasons: Sequence[TransferReason]
) -> Decimal:
    """Units of a foreign ETF that may be switched under transitional provision 36.

    The provision only lifts the exclusion of ETFs (art. 94.2.a).3.º) for units bought before
    the cut-off date of a fund not listed on a Spanish exchange: every other requirement of
    art. 94 (`reasons`) must still be met.
    """
    if not fund.is_etf or fund.is_spanish or fund.listed_in_spain:
        return _ZERO
    if any(reason.code is not TransferReasonCode.ETF for reason in reasons):
        return _ZERO
    cutoff = year.transfers.etf_transitional_before
    return sum((lot.units for lot in lots if lot.purchase_date < cutoff), _ZERO)


def _extra_tax(
    gain: Decimal,
    tax_year: int,
    other_income: Decimal,
    pending: Sequence[PendingLoss],
    minimum: Decimal,
    rules: TaxRules,
) -> tuple[Decimal, tuple[PendingLoss, ...]]:
    year = rules.scale(tax_year)
    with_sales = savings_base(other_income, gain, tax_year, pending, rules=rules)
    without = savings_base(other_income, _ZERO, tax_year, pending, rules=rules)
    tax = year.tax_with_minimum(with_sales.base, minimum) - year.tax_with_minimum(
        without.base, minimum
    )
    return tax, with_sales.pending


def plan_migration(
    current: Portfolio,
    target_weights: Mapping[str, Decimal],
    provider: FundDataProvider,
    tax_year: int,
    other_savings_income: Decimal = _ZERO,
    pending: Sequence[PendingLoss] = (),
    minimum: Decimal = _ZERO,
    on: date | None = None,
    rules: TaxRules | None = None,
) -> MigrationPlan:
    """Plan the moves from `current` to `target_weights` (% of the portfolio, adding to 100).

    `on` is the date of the moves, by default the latest net asset value date of the
    current funds (`moves_date`); it sets the window of the buy-back rule. `other_savings_income`,
    `pending` and `minimum` are as in `savings_tax` and `savings_base`.

    Raises `MoveDateError` if `on` is not in `tax_year` or comes before a purchase of the
    current lots.
    """
    if other_savings_income < 0:
        raise ValueError("other_savings_income cannot be negative")
    validate_weights(target_weights)
    rules = rules or default_tax_rules()
    year = rules.scale(tax_year)
    funds = {isin: provider.get_fund(isin) for isin in [*current.isins, *target_weights]}
    on = on or moves_date(current, provider)
    check_moves_date(current, on, tax_year)
    window_start = _months_before(on, year.buy_back.window_months)

    values = {p.isin: p.units * funds[p.isin].nav for p in current.positions}
    total = sum(values.values(), _ZERO)
    weight_total = sum(target_weights.values(), _ZERO)
    target = {isin: total * weight / weight_total for isin, weight in target_weights.items()}
    # A target within half a cent of what a fund already holds is that holding: the gap is
    # rounding (e.g. weights computed from the current values), not a move.
    target = {
        isin: values[isin]
        if isin in values and abs(amount - values[isin]) < _NEGLIGIBLE
        else amount
        for isin, amount in target.items()
    }
    reasons = {isin: is_transferable(fund, tax_year, rules).reasons for isin, fund in funds.items()}
    transferable = {isin: not found for isin, found in reasons.items()}

    moves: list[Move] = []
    alerts: list[MigrationAlert] = []
    lots = {p.isin: list(p.lots) for p in current.positions}
    released: dict[str, Decimal] = {}
    for position in current.positions:
        keep = min(values[position.isin], target.get(position.isin, _ZERO))
        if keep > 0:
            moves.append(Move(kind=MoveKind.KEEP, origin_isin=position.isin, amount=keep))
        released[position.isin] = values[position.isin] - keep
    need = {isin: max(_ZERO, value - values.get(isin, _ZERO)) for isin, value in target.items()}

    def take(isin: str, amount: Decimal) -> tuple[Decimal, Decimal]:
        """Units and cost of `amount` euros of `isin`, oldest lots first."""
        held = sum((lot.units for lot in lots[isin]), _ZERO)
        whole = amount == released[isin] and isin not in target
        units = held if whole else min(held, amount / funds[isin].nav)
        redemption = redeem_fifo(lots[isin], units, funds[isin].nav)
        lots[isin] = list(redemption.remaining)
        # amount / nav can round up to every unit held: what is left released is a residue.
        released[isin] = released[isin] - amount if lots[isin] else _ZERO
        return units, redemption.cost

    # 2. Switches, between funds that qualify.
    hypothetical_gain = _ZERO
    for origin in current.isins:
        fund = funds[origin]
        if transferable[origin]:
            switchable = released[origin]
        else:
            units = _transitional_units(fund, lots[origin], year, reasons[origin])
            switchable = min(released[origin], units * fund.nav)
        for destination, lacking in need.items():
            if switchable <= 0:
                break
            if lacking <= 0 or not transferable[destination]:
                continue
            amount = min(switchable, lacking)
            before = lots[origin]
            units, cost = take(origin, amount)
            moves.append(
                Move(
                    kind=MoveKind.TRANSFER,
                    origin_isin=origin,
                    destination_isin=destination,
                    amount=amount,
                    units=units,
                    cost=cost,
                )
            )
            # As a sale, the switch would follow the same buy-back rule as the real sales.
            gain = amount - cost
            hypothetical_gain += gain - _deferred_loss(
                gain, units, before, lots[origin], window_start, on
            )
            need[destination] -= amount
            switchable -= amount
            already = any(
                a.code is MigrationAlertCode.ETF_TRANSITIONAL and a.isin == origin for a in alerts
            )
            if not transferable[origin] and not already:
                alerts.append(
                    MigrationAlert(
                        code=MigrationAlertCode.ETF_TRANSITIONAL,
                        rule_id=TRANSFER_ETF_TRANSITIONAL_RULE,
                        isin=origin,
                        params={"cutoff": year.transfers.etf_transitional_before.isoformat()},
                    )
                )

    # 3. Sales of everything else released, and purchases with the money.
    for origin in current.isins:
        amount = released[origin]
        if amount <= 0:
            continue
        held_lots = list(lots[origin])
        nav = funds[origin].nav
        units = sum((lot.units for lot in held_lots), _ZERO)
        if amount < units * nav:
            units = amount / nav
        redemption = redeem_fifo(held_lots, units, nav)
        lots[origin] = list(redemption.remaining)
        released[origin] = _ZERO
        gain = amount - redemption.cost
        deferred = _deferred_loss(gain, units, held_lots, redemption.remaining, window_start, on)
        if gain < 0:
            alerts.append(
                MigrationAlert(
                    code=MigrationAlertCode.LOSS_BUY_BACK,
                    rule_id=BUY_BACK_RULE,
                    isin=origin,
                    params={"months": year.buy_back.window_months},
                )
            )
            if deferred < 0:
                alerts.append(
                    MigrationAlert(
                        code=MigrationAlertCode.LOSS_DEFERRED,
                        rule_id=BUY_BACK_RULE,
                        isin=origin,
                        params={"loss": -deferred},
                    )
                )
        moves.append(
            Move(
                kind=MoveKind.SALE,
                origin_isin=origin,
                amount=amount,
                units=units,
                cost=redemption.cost,
                deferred_loss=deferred,
            )
        )
        if not transferable[origin]:
            reason = reasons[origin][0]
            alerts.append(
                MigrationAlert(
                    code=MigrationAlertCode.SOLD_NOT_TRANSFERABLE,
                    rule_id=reason.rule_id,
                    isin=origin,
                )
            )
        else:
            alerts.append(
                MigrationAlert(
                    code=MigrationAlertCode.SOLD_FOR_PURCHASE,
                    rule_id=TRANSFER_RULE,
                    isin=origin,
                )
            )

    for destination, lacking in need.items():
        if lacking > 0:
            moves.append(Move(kind=MoveKind.PURCHASE, destination_isin=destination, amount=lacking))
            if not transferable[destination]:
                fund = funds[destination]
                alerts.append(
                    MigrationAlert(
                        code=MigrationAlertCode.PURCHASE_NOT_TRANSFERABLE,
                        rule_id=TRANSFER_ETF_RULE if fund.is_etf else TRANSFER_RULE,
                        isin=destination,
                    )
                )

    sales = [move for move in moves if move.kind is MoveKind.SALE]
    gain = sum(((move.gain or _ZERO) - move.deferred_loss for move in sales), _ZERO)
    tax, still_pending = _extra_tax(gain, tax_year, other_savings_income, pending, minimum, rules)
    tax_all, _ = _extra_tax(
        gain + hypothetical_gain, tax_year, other_savings_income, pending, minimum, rules
    )
    return MigrationPlan(
        tax_year=tax_year,
        on=on,
        total_value=total,
        target_weights=dict(target_weights),
        moves=tuple(moves),
        tax=tax,
        tax_if_all_sold=tax_all,
        pending_losses=still_pending,
        alerts=tuple(alerts),
    )


def migration_alert_text(alert: MigrationAlert, provider: FundDataProvider, lang: Language) -> str:
    """User-facing text of an alert, in `lang`, with the fund's name and its rule id."""
    params: dict[str, object] = {
        "fund": provider.get_fund(alert.isin).name.get(lang),
        "rule": alert.rule_id,
    }
    for name, value in alert.params.items():
        if name == "cutoff" and isinstance(value, str):
            params[name] = format_date(date.fromisoformat(value), lang)
        elif name == "loss" and isinstance(value, Decimal):
            params[name] = format_amount(value, lang)
        else:
            params[name] = value
    return translate(f"tax.migration_alert.{alert.code.value}", lang, **params)


def illustrative_target(
    assessment: SuitabilityAssessment,
    provider: FundDataProvider,
    fit_rules: FitRules,
    tax_year: int,
    include_if_preferences_adapted: bool = False,
    rules: TaxRules | None = None,
) -> dict[str, Decimal]:
    """An illustrative target portfolio, never a recommendation: equal weights (%) across the
    funds that fit the client and can be switched to, in the provider's order.

    Funds suitable only if the client adapts their sustainability preferences are left out
    unless `include_if_preferences_adapted`. Empty when no fund qualifies (for example, while
    the assessment has contradictions to clarify). Weights have two decimals and add up to
    exactly 100: the first fund takes the remainder.
    """
    outcomes = {FitOutcome.SUITABLE}
    if include_if_preferences_adapted:
        outcomes.add(FitOutcome.SUITABLE_IF_PREFERENCES_ADAPTED)
    isins = [
        fund.isin
        for fund in provider.list_funds()
        if assess_fit(assessment, fund, fit_rules).outcome in outcomes
        and is_transferable(fund, tax_year, rules).transferable
    ]
    if not isins:
        return {}
    share = (_HUNDRED / len(isins)).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
    weights = dict.fromkeys(isins, share)
    weights[isins[0]] += _HUNDRED - share * len(isins)
    return weights


class TargetRowError(ValueError):
    """A row of the target table is incomplete or repeats a fund."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code  # "incomplete" or "duplicate"; the app translates it


TargetRow = tuple[str | None, Decimal | float | int | None]


def target_from_rows(rows: Sequence[TargetRow]) -> dict[str, Decimal]:
    """Target weights (%) from table rows of (ISIN, weight); blank rows are skipped.

    Raises `TargetRowError` for a row with only one of the two values or a fund listed twice,
    and `WeightsError` unless the weights are positive and add up to 100 %.
    """
    weights: dict[str, Decimal] = {}
    for isin, weight in rows:
        if isin is None and weight is None:
            continue
        if isin is None or weight is None:
            raise TargetRowError("incomplete")
        if isin in weights:
            raise TargetRowError("duplicate")
        weights[isin] = Decimal(str(weight))
    validate_weights(weights)
    return weights
