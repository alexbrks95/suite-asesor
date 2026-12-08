"""The full client case at a glance: where each step of the guided walkthrough stands.

The walkthrough follows one client through the whole suite: the suitability test, the
analysis of their current portfolio and the migration plan to an illustrative target, with
the reports of each step. `case_overview` computes every result from the client's answers
and portfolio (never from stored results), and `walkthrough_steps` says in words, in the
chosen language, where each step stands.

Without a target written by the advisor, the migration plan uses the illustrative example
(`illustrative_target`): the same weight in each fund that fits the client and can be
switched to. It is an example, never a recommendation.
"""

from collections.abc import Mapping
from decimal import Decimal
from enum import StrEnum

from pydantic import BaseModel, ConfigDict

from asesor_core.common.i18n import Language, format_amount, format_date, format_percent, translate
from asesor_core.portfolio.analysis import PortfolioAnalysis, analyse_portfolio
from asesor_core.portfolio.data import FundHistoryProvider
from asesor_core.portfolio.fit import PortfolioFit, PortfolioFitOutcome, assess_portfolio_fit
from asesor_core.portfolio.model import Portfolio
from asesor_core.portfolio.presentation import portfolio_outcome_text
from asesor_core.portfolio.rules import PortfolioRules
from asesor_core.suitability.fit import FitRules
from asesor_core.suitability.presentation import profile_label
from asesor_core.suitability.profile import (
    Answers,
    AnswersError,
    AssessmentStatus,
    SuitabilityAssessment,
    assess_suitability,
)
from asesor_core.suitability.questionnaire import Questionnaire
from asesor_core.tax.migration import (
    MigrationPlan,
    MoveDateError,
    MoveKind,
    check_moves_date,
    illustrative_target,
    moves_date,
    plan_migration,
)
from asesor_core.tax.savings_tax import TaxRules

_SUITABLE_PORTFOLIO = (
    PortfolioFitOutcome.SUITABLE,
    PortfolioFitOutcome.SUITABLE_WITH_DIVERSIFICATION,
)


class StepId(StrEnum):
    SUITABILITY = "suitability"
    PORTFOLIO = "portfolio"
    MIGRATION = "migration"
    REPORTS = "reports"


class StepState(StrEnum):
    DONE = "done"
    ATTENTION = "attention"  # a result that needs the advisor's attention
    TO_DO = "to_do"


class PlanProblem(StrEnum):
    """Why there is no migration plan yet."""

    NO_PORTFOLIO = "no_portfolio"
    NO_TARGET = "no_target"  # no target written and no illustrative example
    TAX_YEAR = "tax_year"  # no tax parameters for the year of the moves
    BEFORE_PURCHASE = "before_purchase"  # a lot bought after the date of the moves


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class CaseOverview(_Frozen):
    """Every result of the case, computed from the client's answers and portfolio."""

    unanswered: int
    assessment: SuitabilityAssessment | None
    recorded: bool
    analysis: PortfolioAnalysis | None
    portfolio_fit: PortfolioFit | None
    target: dict[str, Decimal] | None
    target_is_example: bool
    plan: MigrationPlan | None
    plan_problem: PlanProblem | None


class WalkthroughStep(_Frozen):
    id: StepId
    state: StepState
    lines: tuple[str, ...]  # what the step shows, in the chosen language


def case_overview(
    *,
    choices: Mapping[str, str],
    portfolio: Portfolio | None,
    target: Mapping[str, Decimal] | None,
    recorded: bool,
    questionnaire: Questionnaire,
    provider: FundHistoryProvider,
    portfolio_rules: PortfolioRules,
    fit_rules: FitRules,
    tax_rules: TaxRules,
) -> CaseOverview:
    """The results of every step for the client's answers, portfolio and target weights.

    `target` is the target the advisor applied in the migration plan, if any; otherwise the
    plan uses the illustrative example. `recorded` says whether the assessment of these
    answers is in the audit log.
    """
    choices = dict(choices)
    unanswered = sum(len(block.unanswered(choices)) for block in questionnaire.blocks)
    assessment = None
    if not unanswered:
        answers = Answers(questionnaire_version=questionnaire.version, choices=choices)
        try:
            assessment = assess_suitability(answers, questionnaire)
        except AnswersError:  # an option that does not exist: the test must be answered again
            assessment = None

    analysis = None
    if portfolio is not None:
        analysis = analyse_portfolio(portfolio, provider, portfolio_rules)
    portfolio_fit = None
    if analysis is not None and assessment is not None:
        portfolio_fit = assess_portfolio_fit(
            assessment, analysis.weights, provider, fit_rules, portfolio_rules
        )

    plan, problem, weights, is_example = None, None, None, False
    if portfolio is None:
        problem = PlanProblem.NO_PORTFOLIO
    else:
        on = moves_date(portfolio, provider)
        if on.year not in tax_rules.tax_years:
            problem = PlanProblem.TAX_YEAR
        else:
            try:
                check_moves_date(portfolio, on, on.year)
            except MoveDateError:
                problem = PlanProblem.BEFORE_PURCHASE
        if problem is None:
            if target is not None:
                weights = dict(target)
            elif assessment is not None:
                weights = illustrative_target(
                    assessment, provider, fit_rules, on.year, rules=tax_rules
                )
                is_example = True
            if weights:
                plan = plan_migration(portfolio, weights, provider, on.year, on=on, rules=tax_rules)
            else:
                weights, is_example, problem = None, False, PlanProblem.NO_TARGET

    return CaseOverview(
        unanswered=unanswered,
        assessment=assessment,
        recorded=recorded and assessment is not None,
        analysis=analysis,
        portfolio_fit=portfolio_fit,
        target=weights,
        target_is_example=is_example,
        plan=plan,
        plan_problem=problem,
    )


def walkthrough_steps(overview: CaseOverview, lang: Language) -> tuple[WalkthroughStep, ...]:
    """The four steps of the walkthrough with their state and what each one shows."""
    return (
        _suitability_step(overview, lang),
        _portfolio_step(overview, lang),
        _migration_step(overview, lang),
        _reports_step(overview, lang),
    )


def _text(key: str, lang: Language, **params: object) -> str:
    return translate(f"app.walkthrough.{key}", lang, **params)


def _suitability_step(overview: CaseOverview, lang: Language) -> WalkthroughStep:
    assessment = overview.assessment
    if assessment is None:
        if overview.unanswered:
            line = _text("suitability_to_do", lang, count=overview.unanswered)
        else:
            line = _text("suitability_invalid", lang)
        return WalkthroughStep(id=StepId.SUITABILITY, state=StepState.TO_DO, lines=(line,))
    profile = profile_label(assessment.profile, lang)
    if assessment.status is AssessmentStatus.PENDING_CLARIFICATION:
        state = StepState.ATTENTION
        count = len(assessment.inconsistencies)
        first = _text("suitability_pending", lang, profile=profile, count=count)
    else:
        state = StepState.DONE
        first = _text("suitability_done", lang, profile=profile)
    second = _text("recorded" if overview.recorded else "not_recorded", lang)
    return WalkthroughStep(id=StepId.SUITABILITY, state=state, lines=(first, second))


def _portfolio_step(overview: CaseOverview, lang: Language) -> WalkthroughStep:
    analysis = overview.analysis
    if analysis is None:
        line = _text("portfolio_to_do", lang)
        return WalkthroughStep(id=StepId.PORTFOLIO, state=StepState.TO_DO, lines=(line,))
    summary = _text(
        "portfolio_done",
        lang,
        value=format_amount(analysis.total_value, lang),
        risk_class=analysis.risk.risk_class,
        ter=format_percent(analysis.ter_pct, lang, decimals=2),
        alerts=len(analysis.alerts),
    )
    fit = overview.portfolio_fit
    if fit is None:
        return WalkthroughStep(
            id=StepId.PORTFOLIO,
            state=StepState.DONE,
            lines=(summary, _text("portfolio_fit_needs_test", lang)),
        )
    outcome = _text("portfolio_fit", lang, outcome=portfolio_outcome_text(fit.outcome, lang))
    state = StepState.DONE if fit.outcome in _SUITABLE_PORTFOLIO else StepState.ATTENTION
    return WalkthroughStep(id=StepId.PORTFOLIO, state=state, lines=(summary, outcome))


def _migration_step(overview: CaseOverview, lang: Language) -> WalkthroughStep:
    plan, target = overview.plan, overview.target
    if plan is None or target is None:
        problem = overview.plan_problem or PlanProblem.NO_TARGET
        line = _text(f"migration_{problem.value}", lang)
        return WalkthroughStep(id=StepId.MIGRATION, state=StepState.TO_DO, lines=(line,))
    first = _text(
        "migration_example" if overview.target_is_example else "migration_target",
        lang,
        funds=len(target),
        date=format_date(plan.on, lang),
    )
    second = _text(
        "migration_done",
        lang,
        transfers=len(plan.moves_of(MoveKind.TRANSFER)),
        sales=len(plan.moves_of(MoveKind.SALE)),
        tax=format_amount(plan.tax, lang),
        avoided=format_amount(plan.tax_avoided, lang),
    )
    return WalkthroughStep(id=StepId.MIGRATION, state=StepState.DONE, lines=(first, second))


def _reports_step(overview: CaseOverview, lang: Language) -> WalkthroughStep:
    ready = sum(
        result is not None for result in (overview.assessment, overview.analysis, overview.plan)
    )
    if not ready:
        line = _text("reports_none", lang)
        return WalkthroughStep(id=StepId.REPORTS, state=StepState.TO_DO, lines=(line,))
    state = StepState.DONE if ready == 3 else StepState.ATTENTION
    line = _text("reports_ready", lang, count=ready)
    return WalkthroughStep(id=StepId.REPORTS, state=state, lines=(line,))
