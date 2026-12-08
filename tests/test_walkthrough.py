"""Tests for the guided walkthrough of a full client case."""

from datetime import date
from decimal import Decimal

import pytest

from asesor_core.common.clients import load_clients
from asesor_core.common.i18n import Language
from asesor_core.portfolio.data import LocalFundDataProvider
from asesor_core.portfolio.model import Lot, Portfolio, Position
from asesor_core.portfolio.rules import load_portfolio_rules
from asesor_core.suitability.fit import load_fit_rules
from asesor_core.suitability.questionnaire import load_questionnaire
from asesor_core.tax.migration import plan_migration
from asesor_core.tax.savings_tax import load_tax_rules
from asesor_core.walkthrough import (
    CaseOverview,
    PlanProblem,
    StepId,
    StepState,
    case_overview,
    walkthrough_steps,
)

CLIENTS = load_clients()
QUESTIONNAIRE = load_questionnaire()
PROVIDER = LocalFundDataProvider()
PORTFOLIO_RULES = load_portfolio_rules()
FIT_RULES = load_fit_rules()
TAX_RULES = load_tax_rules()


def overview(
    index: int | None = None,
    *,
    choices: dict[str, str] | None = None,
    portfolio: Portfolio | None = None,
    target: dict[str, Decimal] | None = None,
    recorded: bool = False,
    tax_rules=TAX_RULES,
) -> CaseOverview:
    if index is not None:
        client = CLIENTS[index]
        choices = client.suitability_answers or {}
        portfolio = client.portfolio
    return case_overview(
        choices=choices or {},
        portfolio=portfolio,
        target=target,
        recorded=recorded,
        questionnaire=QUESTIONNAIRE,
        provider=PROVIDER,
        portfolio_rules=PORTFOLIO_RULES,
        fit_rules=FIT_RULES,
        tax_rules=tax_rules,
    )


def states(case: CaseOverview) -> dict[StepId, StepState]:
    return {step.id: step.state for step in walkthrough_steps(case, Language.ES)}


def test_a_blank_client_has_every_step_to_do() -> None:
    case = overview()

    assert case.unanswered > 0
    assert case.assessment is None and case.analysis is None and case.plan is None
    assert case.plan_problem is PlanProblem.NO_PORTFOLIO
    assert set(states(case).values()) == {StepState.TO_DO}
    first = walkthrough_steps(case, Language.EN)[0]
    assert first.lines == (f"Unanswered questions in the test: {case.unanswered}.",)


def test_the_conservative_client_goes_through_every_step() -> None:
    case = overview(0, recorded=True)

    assert case.assessment is not None and case.analysis is not None
    assert case.portfolio_fit is not None
    assert case.target_is_example and case.target
    assert sum(case.target.values(), Decimal(0)) == 100
    assert case.plan is not None
    portfolio = CLIENTS[0].portfolio
    assert portfolio is not None
    expected = plan_migration(portfolio, case.target, PROVIDER, 2026, rules=TAX_RULES)
    assert case.plan == expected
    steps = walkthrough_steps(case, Language.ES)
    assert [step.id for step in steps] == list(StepId)
    assert steps[0].lines[1] == "La evaluación está en el registro de auditoría."
    assert states(case)[StepId.REPORTS] is StepState.DONE


def test_a_pending_assessment_needs_attention_and_has_no_example() -> None:
    case = overview(2)

    assert case.assessment is not None
    assert states(case)[StepId.SUITABILITY] is StepState.ATTENTION
    # No fund fits while the inconsistencies are not clarified: no illustrative example.
    assert case.plan is None and case.plan_problem is PlanProblem.NO_TARGET
    assert states(case)[StepId.MIGRATION] is StepState.TO_DO
    assert states(case)[StepId.REPORTS] is StepState.ATTENTION


def test_the_target_applied_by_the_advisor_wins_over_the_example() -> None:
    target = {"ZZFND0000047": Decimal(50), "ZZFND0000104": Decimal(30), "ZZFND0000138": Decimal(20)}
    case = overview(1, target=target)

    assert not case.target_is_example
    assert case.target == target
    migration = walkthrough_steps(case, Language.EN)[2]
    assert migration.lines[0].startswith("Towards the target portfolio applied")


def test_answers_with_an_unknown_option_have_no_assessment() -> None:
    choices = dict(CLIENTS[0].suitability_answers or {}) | {"k_education": "Ninguna"}

    case = overview(choices=choices)

    assert case.unanswered == 0 and case.assessment is None
    first = walkthrough_steps(case, Language.EN)[0]
    assert first.lines == (
        "Some answers no longer match the questionnaire: go through the test again.",
    )


def test_recorded_only_counts_with_an_assessment() -> None:
    assert not overview(recorded=True).recorded


def test_a_portfolio_without_the_test_has_no_plan() -> None:
    case = overview(portfolio=CLIENTS[0].portfolio)

    assert case.analysis is not None and case.portfolio_fit is None
    assert case.plan_problem is PlanProblem.NO_TARGET
    portfolio_step = walkthrough_steps(case, Language.ES)[1]
    assert portfolio_step.state is StepState.DONE
    assert "test de idoneidad completo" in portfolio_step.lines[1]


def test_purchases_after_the_moves_block_the_plan() -> None:
    late = Lot(purchase_date=date(2026, 12, 15), units=Decimal(10), unit_price=Decimal(10))
    portfolio = Portfolio(positions=(Position(isin="ZZFND0000088", lots=(late,)),))
    client = CLIENTS[0]

    case = overview(choices=client.suitability_answers, portfolio=portfolio)

    assert case.plan_problem is PlanProblem.BEFORE_PURCHASE


def test_no_tax_parameters_for_the_year_of_the_moves() -> None:
    rules = TAX_RULES.model_copy(update={"tax_years": {2025: TAX_RULES.tax_years[2025]}})

    case = overview(0, tax_rules=rules)

    assert case.plan_problem is PlanProblem.TAX_YEAR


@pytest.mark.parametrize("lang", list(Language))
@pytest.mark.parametrize("index", range(len(CLIENTS)))
def test_every_line_is_translated(lang: Language, index: int) -> None:
    for step in walkthrough_steps(overview(index), lang):
        assert step.lines
        for line in step.lines:
            assert "{" not in line and "app.walkthrough" not in line
