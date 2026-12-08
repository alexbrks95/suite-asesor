"""Portfolio: the analysis of a portfolio and, with the client's answers, its fit."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends

from api import deps, examples
from api.problems import ProblemError, ProblemType, ValidationIssue, problem_responses
from api.routes.common import DEFAULT_LANG, Lang, assess, disclaimer
from api.schemas import (
    DEFAULT_TOTAL_VALUE,
    PortfolioAnalysisRequest,
    PortfolioAnalysisResponse,
    RuleMessage,
)
from asesor_core.portfolio.analysis import PortfolioAnalysis, analyse_portfolio, analyse_weights
from asesor_core.portfolio.data import LocalFundDataProvider, UnknownFundError
from asesor_core.portfolio.fit import assess_portfolio_fit
from asesor_core.portfolio.metrics import WeightsError
from asesor_core.portfolio.presentation import portfolio_outcome_text, risk_basis_text
from asesor_core.portfolio.rules import PortfolioRules, portfolio_message
from asesor_core.suitability.fit import FitRules
from asesor_core.suitability.questionnaire import Questionnaire

router = APIRouter(prefix="/portfolio", tags=["portfolio"])


def _analyse(
    request: PortfolioAnalysisRequest, provider: LocalFundDataProvider, rules: PortfolioRules
) -> PortfolioAnalysis:
    try:
        if request.portfolio is not None:
            return analyse_portfolio(request.portfolio, provider, rules)
        assert request.weights is not None  # checked by PortfolioAnalysisRequest
        total = request.total_value or DEFAULT_TOTAL_VALUE
        return analyse_weights(request.weights, total, provider, rules)
    except UnknownFundError as error:
        raise ProblemError(ProblemType.UNKNOWN_FUND, isin=error.args[0]) from None
    except WeightsError as error:
        issue = ValidationIssue(loc=("body", "weights"), msg=str(error), type="invalid_weights")
        raise ProblemError(ProblemType.INVALID_WEIGHTS, errors=[issue]) from None


@router.post(
    "/analysis",
    response_model=PortfolioAnalysisResponse,
    summary="Analyse a portfolio",
    responses=problem_responses(409, 422),
)
def post_analysis(
    request: Annotated[PortfolioAnalysisRequest, Body(openapi_examples=examples.PORTFOLIO)],
    provider: Annotated[LocalFundDataProvider, Depends(deps.fund_provider)],
    rules: Annotated[PortfolioRules, Depends(deps.portfolio_rules)],
    questionnaire: Annotated[Questionnaire, Depends(deps.questionnaire)],
    fit_rules: Annotated[FitRules, Depends(deps.fit_rules)],
    lang: Lang = DEFAULT_LANG,
) -> PortfolioAnalysisResponse:
    """Value and weights, ongoing charges and their cost over time, exposure, repeated
    holdings, performance and risk, the indicative risk class and the alerts.

    With the client's `answers`, also the fit of the portfolio with their profile: each
    fund's target market, the diversification allowance and the risk class limit.
    """
    assessment = None if request.answers is None else assess(request.answers, questionnaire)
    analysis = _analyse(request, provider, rules)
    versions = {"portfolio": rules.version}
    response = PortfolioAnalysisResponse(
        disclaimer=disclaimer(lang),
        versions=versions,
        analysis=analysis,
        risk_summary=risk_basis_text(analysis, lang),
        alerts=[
            RuleMessage(
                rule_id=alert.rule_id, message=portfolio_message(alert, rules, provider, lang)
            )
            for alert in analysis.alerts
        ],
    )
    if assessment is None:
        return response

    fit = assess_portfolio_fit(
        assessment, analysis.weights, provider, fit_rules, rules, request.client_type
    )
    versions |= {"questionnaire": questionnaire.version, "product_fit": fit_rules.version}
    return response.model_copy(
        update={
            "versions": versions,
            "fit": fit,
            "fit_outcome_text": portfolio_outcome_text(fit.outcome, lang),
            "fit_reasons": [
                RuleMessage(
                    rule_id=check.rule_id,
                    message=portfolio_message(check, rules, provider, lang),
                )
                for check in fit.failed_checks
            ],
        }
    )
