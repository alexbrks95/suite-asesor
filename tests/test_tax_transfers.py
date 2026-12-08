"""Tests for the requirements of the fund switch deferral regime (art. 94)."""

import pytest

from asesor_core.common.i18n import Language
from asesor_core.portfolio.data import Fund, FundLegalForm, LocalFundDataProvider
from asesor_core.tax.transfers import (
    TransferReasonCode,
    can_switch,
    is_transferable,
    transfer_reason_text,
)

PROVIDER = LocalFundDataProvider()
SPANISH = PROVIDER.get_fund("AAFND0000019")
IRISH = PROVIDER.get_fund("AAFND0000043")
ETF = PROVIDER.get_fund("AAFND0000068")
UNREGISTERED = PROVIDER.get_fund("AAFND0000118")
FEW_HOLDERS = PROVIDER.get_fund("AAFND0000126")


def codes(fund: Fund) -> list[TransferReasonCode]:
    return [reason.code for reason in is_transferable(fund, 2026).reasons]


def test_spanish_fund_is_transferable() -> None:
    result = is_transferable(SPANISH, 2026)
    assert result.transferable
    assert result.isin == SPANISH.isin


def test_registered_eu_fund_with_enough_holders_is_transferable() -> None:
    assert is_transferable(IRISH, 2026).transferable


def test_etf_is_not_transferable() -> None:
    result = is_transferable(ETF, 2026)
    assert not result.transferable
    assert result.reasons[0].rule_id == "TAX-TRF-ETF"
    assert codes(ETF) == [TransferReasonCode.ETF]
    unknown = ETF.model_copy(update={"unitholders": None})
    assert codes(unknown) == [TransferReasonCode.ETF, TransferReasonCode.UNKNOWN_UNITHOLDERS]


def test_spanish_etf_is_not_transferable() -> None:
    # A Spanish ETF is a listed investment fund, with contractual form.
    spanish_etf = ETF.model_copy(update={"domicile": "ES", "legal_form": FundLegalForm.CONTRACTUAL})
    assert codes(spanish_etf) == [TransferReasonCode.ETF]


def test_fund_not_registered_with_the_cnmv() -> None:
    assert codes(UNREGISTERED) == [TransferReasonCode.NOT_REGISTERED]


def test_fund_with_500_holders_or_fewer() -> None:
    assert codes(FEW_HOLDERS) == [TransferReasonCode.FEW_UNITHOLDERS]
    assert codes(IRISH.model_copy(update={"unitholders": 500})) == [
        TransferReasonCode.FEW_UNITHOLDERS
    ]
    assert codes(IRISH.model_copy(update={"unitholders": 501})) == []


def test_contractual_funds_need_no_minimum_of_unitholders() -> None:
    # A Luxembourg FCP or a Spanish fund qualifies with any number of unitholders.
    fcp = FEW_HOLDERS.model_copy(update={"legal_form": FundLegalForm.CONTRACTUAL})
    assert is_transferable(fcp, 2026).transferable
    small_spanish = SPANISH.model_copy(update={"unitholders": 120})
    assert is_transferable(small_spanish, 2026).transferable


def test_spanish_investment_company_needs_500_shareholders() -> None:
    sicav = SPANISH.model_copy(update={"legal_form": FundLegalForm.CORPORATE, "unitholders": 300})
    assert codes(sicav) == [TransferReasonCode.FEW_UNITHOLDERS]


def test_fund_outside_the_eu() -> None:
    swiss = IRISH.model_copy(update={"domicile": "CH"})
    assert codes(swiss) == [TransferReasonCode.OUTSIDE_EU]


def test_switch_needs_both_funds_to_qualify() -> None:
    assert can_switch(SPANISH, IRISH, 2026)
    assert not can_switch(SPANISH, ETF, 2026)
    assert not can_switch(ETF, SPANISH, 2026)


@pytest.mark.parametrize(
    ("lang", "expected"),
    [
        (
            Language.ES,
            "Es una sociedad de inversión con 340 accionistas; hacen falta más de 500 (TAX-TRF).",
        ),
        (
            Language.EN,
            "It is an investment company with 340 shareholders; "
            "more than 500 are needed (TAX-TRF).",
        ),
    ],
)
def test_reason_text(lang: Language, expected: str) -> None:
    (reason,) = is_transferable(FEW_HOLDERS, 2026).reasons
    assert transfer_reason_text(reason, lang) == expected


def test_reasons_carry_parameters_not_sentences() -> None:
    (reason,) = is_transferable(FEW_HOLDERS, 2026).reasons
    assert reason.params == {"unitholders": 340, "minimum": 500}


@pytest.mark.parametrize("lang", list(Language))
def test_every_reason_has_a_text(lang: Language) -> None:
    for fund in (ETF, UNREGISTERED, FEW_HOLDERS, IRISH.model_copy(update={"domicile": "CH"})):
        for reason in is_transferable(fund, 2026).reasons:
            assert reason.rule_id in transfer_reason_text(reason, lang)
