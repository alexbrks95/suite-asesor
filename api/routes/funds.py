"""Funds: whether an example fund can be switched without tax."""

from typing import Annotated

from fastapi import APIRouter, Depends, Path, Query

from api import deps
from api.problems import ProblemError, ProblemType, problem_responses
from api.routes.common import DEFAULT_LANG, Lang, check_tax_year, disclaimer
from api.schemas import TransferabilityResponse, TransferReasonView
from asesor_core.common.isin import Isin
from asesor_core.portfolio.data import LocalFundDataProvider, UnknownFundError
from asesor_core.tax.savings_tax import TaxRules
from asesor_core.tax.transfers import is_transferable, transfer_reason_text

router = APIRouter(prefix="/funds", tags=["funds"])


@router.get(
    "/{isin}/transferability",
    response_model=TransferabilityResponse,
    summary="Can the fund be switched?",
    responses=problem_responses(404, 422),
)
def get_transferability(
    isin: Annotated[Isin, Path(description="ISIN of an example fund", examples=["ZZFND0000047"])],
    provider: Annotated[LocalFundDataProvider, Depends(deps.fund_provider)],
    rules: Annotated[TaxRules, Depends(deps.tax_rules)],
    tax_year: Annotated[
        int | None, Query(description="By default, the latest year with tax parameters")
    ] = None,
    lang: Lang = DEFAULT_LANG,
) -> TransferabilityResponse:
    """Whether the fund qualifies for the switch regime (Ley 35/2006, art. 94), as origin
    or destination, with every reason it does not and the rule behind it."""
    year = max(rules.tax_years) if tax_year is None else tax_year
    check_tax_year(year, rules)
    try:
        fund = provider.get_fund(isin)
    except UnknownFundError:
        raise ProblemError(ProblemType.UNKNOWN_FUND, status=404, isin=isin) from None
    result = is_transferable(fund, year, rules)
    return TransferabilityResponse(
        disclaimer=disclaimer(lang),
        versions={"tax": rules.version},
        transferability=result,
        fund_name=fund.name.get(lang),
        tax_year=year,
        reasons=[
            TransferReasonView(
                code=reason.code,
                rule_id=reason.rule_id,
                message=transfer_reason_text(reason, lang),
            )
            for reason in result.reasons
        ],
    )
