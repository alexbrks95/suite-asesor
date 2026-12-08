"""Tax: the savings income tax, switch against redemption, and the migration plan."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends

from api import deps, examples
from api.problems import ProblemError, ProblemType, ValidationIssue, problem_responses
from api.routes.common import DEFAULT_LANG, Lang, check_tax_year, disclaimer
from api.schemas import (
    LabelValue,
    MigrationAlertView,
    MigrationPlanRequest,
    MigrationPlanResponse,
    SavingsTaxRequest,
    SavingsTaxResponse,
    SimulationResponse,
)
from asesor_core.common.i18n import Language, format_amount, translate
from asesor_core.portfolio.data import LocalFundDataProvider, UnknownFundError
from asesor_core.portfolio.metrics import WeightsError
from asesor_core.tax.migration import (
    MigrationPlan,
    MoveDateError,
    migration_alert_text,
    plan_migration,
)
from asesor_core.tax.presentation import migration_summary_items, simulation_conclusion
from asesor_core.tax.savings_tax import TaxRules, savings_tax
from asesor_core.tax.simulator import SimulationInput, simulate_transfer_vs_redemption

router = APIRouter(prefix="/tax", tags=["tax"])

TaxRulesDep = Annotated[TaxRules, Depends(deps.tax_rules)]
FundsDep = Annotated[LocalFundDataProvider, Depends(deps.fund_provider)]


@router.post(
    "/savings-tax",
    response_model=SavingsTaxResponse,
    summary="Savings income tax",
    responses=problem_responses(422),
)
def post_savings_tax(
    request: Annotated[SavingsTaxRequest, Body(openapi_examples=examples.SAVINGS_TAX)],
    rules: TaxRulesDep,
    lang: Lang = DEFAULT_LANG,
) -> SavingsTaxResponse:
    """The personal income tax (IRPF) on a savings base, at the scale of the tax year.

    The tax is incremental: the base is stacked on top of the client's other savings
    income, so it pays the rates of the brackets it falls in. A zero or negative base pays
    nothing.
    """
    check_tax_year(request.tax_year, rules)
    tax = savings_tax(
        request.base,
        request.tax_year,
        request.other_savings_income,
        rules=rules,
        minimum=request.savings_minimum,
    )
    return SavingsTaxResponse(
        disclaimer=disclaimer(lang),
        versions={"tax": rules.version},
        tax=tax,
        tax_text=format_amount(tax, lang),
        scale=list(rules.scale(request.tax_year).savings_brackets),
    )


@router.post(
    "/transfer-simulation",
    response_model=SimulationResponse,
    summary="Switch against redemption and reinvestment",
    responses=problem_responses(422),
)
def post_transfer_simulation(
    params: Annotated[SimulationInput, Body(openapi_examples=examples.SIMULATION)],
    rules: TaxRulesDep,
    lang: Lang = DEFAULT_LANG,
) -> SimulationResponse:
    """Two scenarios with the same money and the same changes of fund over the years.

    A switches (no tax until the final redemption); B redeems and reinvests at each change,
    paying the tax that year. Both are given before and after the final redemption. An
    illustration with a constant return, not a forecast.
    """
    check_tax_year(params.tax_year, rules)
    result = simulate_transfer_vs_redemption(params, rules)
    return SimulationResponse(
        disclaimer=disclaimer(lang),
        versions={"tax": rules.version},
        result=result,
        conclusion=simulation_conclusion(result, lang),
    )


def plan(
    request: MigrationPlanRequest, provider: LocalFundDataProvider, rules: TaxRules
) -> MigrationPlan:
    """The migration plan of the request, or the problem that prevents it."""
    check_tax_year(request.tax_year, rules)
    try:
        return plan_migration(
            request.portfolio,
            request.target_weights,
            provider,
            request.tax_year,
            request.other_savings_income,
            request.pending_losses,
            request.savings_minimum,
            on=request.on,
            rules=rules,
        )
    except UnknownFundError as error:
        raise ProblemError(ProblemType.UNKNOWN_FUND, isin=error.args[0]) from None
    except WeightsError as error:
        loc = ("body", "target_weights")
        issue = ValidationIssue(loc=loc, msg=str(error), type="invalid_weights")
        raise ProblemError(ProblemType.INVALID_WEIGHTS, errors=[issue]) from None
    except MoveDateError as error:
        if request.on is not None:
            field = "on"
        else:
            field = "tax_year" if error.code == "tax_year" else "portfolio"
        issue = ValidationIssue(
            loc=("body", field), msg=str(error), type=f"moves_date_{error.code}"
        )
        raise ProblemError(ProblemType.VALIDATION, errors=[issue]) from None


def plan_alerts(
    result: MigrationPlan, provider: LocalFundDataProvider, lang: Language
) -> list[MigrationAlertView]:
    return [
        MigrationAlertView(
            code=alert.code,
            rule_id=alert.rule_id,
            isin=alert.isin,
            message=migration_alert_text(alert, provider, lang),
        )
        for alert in result.alerts
    ]


@router.post(
    "/migration-plan",
    response_model=MigrationPlanResponse,
    summary="Migration plan with its tax cost",
    responses=problem_responses(422),
)
def post_migration_plan(
    request: Annotated[MigrationPlanRequest, Body(openapi_examples=examples.MIGRATION)],
    provider: FundsDep,
    rules: TaxRulesDep,
    lang: Lang = DEFAULT_LANG,
) -> MigrationPlanResponse:
    """The moves from the current portfolio to an illustrative target, and their tax.

    Each fund keeps what the target gives it; the rest is switched where both funds allow
    it and sold otherwise, oldest units first. The response gives the tax of the plan, the
    tax if every move were a sale, the tax avoided and alerts with their rules. The target
    is an illustrative example, never a recommendation.
    """
    result = plan(request, provider, rules)
    return MigrationPlanResponse(
        disclaimer=disclaimer(lang),
        versions={"tax": rules.version},
        plan=result,
        illustrative=translate("tax.migration.illustrative", lang),
        summary=[
            LabelValue(label=label, value=value)
            for label, value in migration_summary_items(result, lang)
        ],
        alerts=plan_alerts(result, provider, lang),
    )
