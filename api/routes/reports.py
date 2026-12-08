"""Reports: the PDF of each step of a client case, in the language requested.

The same generators as the app (`asesor_core.*.report`, built on `common/pdf.py`), so a
report downloaded from the API is the one the app gives for the same inputs.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Body, Depends, Response

from api import deps, examples
from api.problems import ProblemError, ProblemType, problem_responses
from api.routes.common import DEFAULT_LANG, Lang, assess, check_tax_year
from api.routes.tax import plan
from api.schemas import (
    MigrationReportRequest,
    PortfolioReportRequest,
    SuitabilityReportRequest,
)
from asesor_core.common.i18n import Language, format_amount
from asesor_core.portfolio.analysis import analyse_portfolio
from asesor_core.portfolio.data import LocalFundDataProvider, UnknownFundError
from asesor_core.portfolio.fit import assess_portfolio_fit
from asesor_core.portfolio.report import portfolio_report
from asesor_core.portfolio.rules import PortfolioRules
from asesor_core.suitability.fit import FitRules
from asesor_core.suitability.presentation import profile_label
from asesor_core.suitability.products import Product
from asesor_core.suitability.questionnaire import Questionnaire
from asesor_core.suitability.report import suitability_report
from asesor_core.tax.report import migration_report, transfer_simulation_report
from asesor_core.tax.savings_tax import TaxRules
from asesor_core.tax.simulator import SimulationInput, simulate_transfer_vs_redemption

PDF = "application/pdf"

router = APIRouter(prefix="/reports", tags=["reports"])

QuestionnaireDep = Annotated[Questionnaire, Depends(deps.questionnaire)]
FitRulesDep = Annotated[FitRules, Depends(deps.fit_rules)]
FundsDep = Annotated[LocalFundDataProvider, Depends(deps.fund_provider)]
TaxRulesDep = Annotated[TaxRules, Depends(deps.tax_rules)]

_PDF_RESPONSE: dict[int | str, dict[str, Any]] = {
    200: {
        "description": "The report as a PDF file",
        "content": {PDF: {"schema": {"type": "string", "format": "binary"}}},
    }
}


def _pdf(data: bytes, name: str, lang: Language) -> Response:
    return Response(
        content=data,
        media_type=PDF,
        headers={"Content-Disposition": f'attachment; filename="{name}-{lang.value}.pdf"'},
    )


@router.post(
    "/suitability",
    response_class=Response,
    summary="Suitability report (PDF)",
    responses=_PDF_RESPONSE | problem_responses(409, 422),
)
def post_suitability_report(
    request: Annotated[
        SuitabilityReportRequest, Body(openapi_examples=examples.REPORT_SUITABILITY)
    ],
    questionnaire: QuestionnaireDep,
    fit_rules: FitRulesDep,
    products: Annotated[tuple[Product, ...], Depends(deps.products)],
    lang: Lang = DEFAULT_LANG,
) -> Response:
    """The client's profile, the reasons behind it and the fit of every example product."""
    assessment = assess(request.answers, questionnaire)
    data = suitability_report(
        answers=request.answers,
        assessment=assessment,
        questionnaire=questionnaire,
        products=products,
        fit_rules=fit_rules,
        client_id=request.client_id,
        lang=lang,
        client_label=request.client_label,
    )
    return _pdf(data, f"suitability-{str(request.client_id)[:8]}", lang)


@router.post(
    "/portfolio",
    response_class=Response,
    summary="Portfolio analysis report (PDF)",
    responses=_PDF_RESPONSE | problem_responses(409, 422),
)
def post_portfolio_report(
    request: Annotated[PortfolioReportRequest, Body(openapi_examples=examples.REPORT_PORTFOLIO)],
    questionnaire: QuestionnaireDep,
    fit_rules: FitRulesDep,
    provider: FundsDep,
    rules: Annotated[PortfolioRules, Depends(deps.portfolio_rules)],
    lang: Lang = DEFAULT_LANG,
) -> Response:
    """The analysis of the portfolio and, with the client's answers, its fit."""
    assessment = None if request.answers is None else assess(request.answers, questionnaire)
    try:
        analysis = analyse_portfolio(request.portfolio, provider, rules)
    except UnknownFundError as error:
        raise ProblemError(ProblemType.UNKNOWN_FUND, isin=error.args[0]) from None
    fit = (
        None
        if assessment is None
        else assess_portfolio_fit(assessment, analysis.weights, provider, fit_rules, rules)
    )
    data = portfolio_report(
        portfolio=request.portfolio,
        analysis=analysis,
        provider=provider,
        rules=rules,
        fit_rules=fit_rules,
        client_id=request.client_id,
        lang=lang,
        client_label=request.client_label,
        fit=fit,
        profile_text=None if assessment is None else profile_label(assessment.profile, lang),
    )
    return _pdf(data, f"portfolio-report-{str(request.client_id)[:8]}", lang)


@router.post(
    "/transfer-simulation",
    response_class=Response,
    summary="Transfer simulation report (PDF)",
    responses=_PDF_RESPONSE | problem_responses(422),
)
def post_simulation_report(
    params: Annotated[SimulationInput, Body(openapi_examples=examples.SIMULATION)],
    rules: TaxRulesDep,
    lang: Lang = DEFAULT_LANG,
) -> Response:
    """Switch against redemption and reinvestment, with the year-by-year detail."""
    check_tax_year(params.tax_year, rules)
    result = simulate_transfer_vs_redemption(params, rules)
    return _pdf(transfer_simulation_report(result, lang, rules), "transfer-simulation", lang)


@router.post(
    "/migration-plan",
    response_class=Response,
    summary="Migration plan report (PDF)",
    responses=_PDF_RESPONSE | problem_responses(422),
)
def post_migration_report(
    request: Annotated[MigrationReportRequest, Body(openapi_examples=examples.REPORT_MIGRATION)],
    provider: FundsDep,
    rules: TaxRulesDep,
    lang: Lang = DEFAULT_LANG,
) -> Response:
    """The current portfolio, the illustrative target, the moves, their tax and alerts."""
    result = plan(request, provider, rules)
    data = migration_report(
        plan=result,
        current=request.portfolio,
        provider=provider,
        client_id=request.client_id,
        lang=lang,
        client_label=request.client_label,
        other_savings_income_text=format_amount(request.other_savings_income, lang),
        rules=rules,
    )
    return _pdf(data, f"migration-plan-{str(request.client_id)[:8]}", lang)
