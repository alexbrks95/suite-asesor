"""Fund switches under the deferral regime of Ley 35/2006, art. 94 (traspasos).

When the money from redeeming fund units goes straight into another fund, through the
procedure the regulation sets, no gain or loss is computed: the new units keep the value
and date of acquisition of the old ones (art. 94.1.a). Who qualifies (verified in the BOE
on 2026-12-08):

- Units of investment funds with contractual form (fondos de inversión), whatever their
  number of unitholders (art. 94.1.a.1.º).
- Shares of investment companies (corporate form: SICAV, Irish ICAV or plc) with more than
  500 shareholders (art. 94.1.a.2.º); for a foreign one, counted in each sub-fund
  (art. 94.2.a.2.º).
- Either of them, if foreign, only when it is a UCITS domiciled in another EU country and
  registered with the CNMV for marketing in Spain, bought and sold through CNMV-registered
  distributors (art. 94.2.a).
- Never exchange-traded funds, as origin or as destination (art. 94.1.a, last paragraph,
  and 94.2.a.3.º).

The AEAT's Manual práctico de Renta 2025 ("Régimen especial de diferimiento de la
tributación") reads the law the same way: the 500-holder and 5 % conditions apply only to
investment companies, so a foreign contractual fund (e.g. a Luxembourg FCP) qualifies with
any number of unitholders.

Checked by the caller, not here: that the money is never made available to the client, that
the client has not held more than 5 % of an investment company in the last 12 months, that
the fund is not domiciled in a tax haven, and the transitional rule for foreign ETFs bought
before 1 January 2022, which may still be switched into a fund that is not an ETF (Ley
35/2006, transitional provision 36).

The result carries rule ids and reason keys, never sentences: `transfer_reason_text`
translates them.
"""

from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, computed_field

from asesor_core.common.i18n import Language, format_number, translate
from asesor_core.portfolio.data import Fund, FundLegalForm
from asesor_core.tax.savings_tax import (
    TRANSFER_ETF_RULE,
    TRANSFER_RULE,
    TaxRules,
    default_tax_rules,
)


class TransferReasonCode(StrEnum):
    ETF = "etf"
    OUTSIDE_EU = "outside_eu"
    NOT_REGISTERED = "not_registered"
    FEW_UNITHOLDERS = "few_unitholders"
    UNKNOWN_UNITHOLDERS = "unknown_unitholders"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class TransferReason(_Frozen):
    """Why a fund cannot be switched under the deferral regime."""

    code: TransferReasonCode
    rule_id: str
    params: dict[str, int | str | Decimal] = {}


class Transferability(_Frozen):
    isin: str
    reasons: tuple[TransferReason, ...]

    @computed_field
    @property
    def transferable(self) -> bool:
        return not self.reasons


def is_transferable(fund: Fund, tax_year: int, rules: TaxRules | None = None) -> Transferability:
    """Whether `fund` can be switched from or to without tax, with every reason it cannot."""
    params = (rules or default_tax_rules()).scale(tax_year).transfers
    reasons: list[TransferReason] = []

    def fail(code: TransferReasonCode, rule_id: str = TRANSFER_RULE, **values: int) -> None:
        reasons.append(TransferReason(code=code, rule_id=rule_id, params=dict(values)))

    if fund.is_etf:
        fail(TransferReasonCode.ETF, TRANSFER_ETF_RULE)
    if not fund.is_spanish:
        if fund.domicile not in params.eu_countries:
            fail(TransferReasonCode.OUTSIDE_EU)
        if not fund.cnmv_registered:
            fail(TransferReasonCode.NOT_REGISTERED)
    if fund.legal_form is FundLegalForm.CORPORATE:
        if fund.unitholders is None:
            fail(TransferReasonCode.UNKNOWN_UNITHOLDERS, minimum=params.min_unitholders)
        elif fund.unitholders <= params.min_unitholders:
            fail(
                TransferReasonCode.FEW_UNITHOLDERS,
                unitholders=fund.unitholders,
                minimum=params.min_unitholders,
            )
    return Transferability(isin=fund.isin, reasons=tuple(reasons))


def can_switch(
    origin: Fund, destination: Fund, tax_year: int, rules: TaxRules | None = None
) -> bool:
    """Whether a switch from `origin` to `destination` qualifies: both funds must."""
    return (
        is_transferable(origin, tax_year, rules).transferable
        and is_transferable(destination, tax_year, rules).transferable
    )


def transfer_reason_text(reason: TransferReason, lang: Language) -> str:
    """User-facing text of a reason, in `lang`, citing its rule id."""
    params = {
        name: format_number(value, lang, decimals=0) if isinstance(value, int) else value
        for name, value in reason.params.items()
    }
    return translate(
        f"tax.transfer_reason.{reason.code.value}", lang, rule=reason.rule_id, **params
    )
