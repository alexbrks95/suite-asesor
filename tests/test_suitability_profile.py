"""Tests for the risk profile, inconsistency detection and suitability assessment."""

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from asesor_core.common.clients import load_clients
from asesor_core.suitability.profile import (
    Answers,
    AnswersError,
    AssessmentStatus,
    SustainabilityPreferences,
    assess_suitability,
    compute_risk_profile,
    detect_inconsistencies,
    validate_answers,
)
from asesor_core.suitability.questionnaire import Dimension, load_questionnaire

QUESTIONNAIRE = load_questionnaire()

# A consistent, mid-range set of answers that each test tweaks.
# Points: knowledge 5 (level 2), capacity 7 (4), tolerance 5 (3), horizon 4 (5).
BASE = {
    "k_education": "none",
    "k_quiz_diversification": "lower_concentration_risk",
    "k_quiz_bonds": "falls",
    "k_quiz_leverage": "lose_500",
    "k_experience": "frequent",
    "k_derivatives": "never",
    "c_income_stability": "stable",
    "c_emergency_fund": "six_months_or_more",
    "c_share_invested": "from_25_to_75",
    "c_debt": "moderate",
    "c_loss_impact": "noticeable",
    "o_purpose": "wealth_growth",
    "h_horizon": "over_10",
    "t_drop_reaction": "hold",
    "t_max_loss": "up_to_10",
    "t_portfolio_choice": "portfolio_b",
    "s_has_preferences": "no",
}


def answers(**changes: str) -> Answers:
    return Answers(questionnaire_version="1", choices={**BASE, **changes})


# --- Scoring rules (SCO-*) ---------------------------------------------------


def test_base_answers() -> None:
    profile = compute_risk_profile(answers(), QUESTIONNAIRE)

    assert profile.points == {
        Dimension.KNOWLEDGE: 5,
        Dimension.CAPACITY: 7,
        Dimension.TOLERANCE: 5,
        Dimension.HORIZON: 4,
    }
    assert (profile.knowledge_level, profile.capacity_level) == (2, 4)
    assert (profile.tolerance_level, profile.horizon_level) == (3, 5)
    assert profile.level == 3
    assert profile.objective == "wealth_growth"
    assert profile.questionnaire_version == "1"


@pytest.mark.parametrize(
    ("changes", "expected_level"),
    [
        (
            {"k_quiz_bonds": "dont_know", "k_quiz_leverage": "lose_100", "k_experience": "few"},
            1,
        ),  # 2 points
        ({"k_quiz_leverage": "nothing", "k_experience": "few"}, 2),  # 3: lower edge of level 2
        ({}, 2),  # 5 points: upper edge of level 2
        ({"k_education": "finance_studies"}, 3),  # 6 points: lower edge of level 3
        ({"k_education": "finance_profession", "k_derivatives": "often"}, 3),  # 9: maximum
    ],
)
def test_sco_knw_bands(changes: dict[str, str], expected_level: int) -> None:
    assert compute_risk_profile(answers(**changes), QUESTIONNAIRE).knowledge_level == expected_level


@pytest.mark.parametrize(
    ("changes", "expected_level"),
    [
        (
            {
                "c_income_stability": "unstable",
                "c_emergency_fund": "none",
                "c_share_invested": "over_75",
                "c_debt": "high",
                "c_loss_impact": "serious",
            },
            1,
        ),  # 0 points
        ({"c_emergency_fund": "none", "c_debt": "high", "c_loss_impact": "serious"}, 2),  # 3
        ({"c_emergency_fund": "none", "c_debt": "high"}, 2),  # 4
        ({"c_emergency_fund": "none"}, 3),  # 5
        ({}, 4),  # 7
        ({"c_share_invested": "under_25", "c_debt": "low_or_none"}, 5),  # 9
    ],
)
def test_sco_cap_bands(changes: dict[str, str], expected_level: int) -> None:
    assert compute_risk_profile(answers(**changes), QUESTIONNAIRE).capacity_level == expected_level


@pytest.mark.parametrize(
    ("changes", "expected_level"),
    [
        (
            {
                "t_drop_reaction": "sell_all",
                "t_max_loss": "up_to_2",
                "t_portfolio_choice": "portfolio_a",
            },
            1,
        ),
        (
            {
                "t_drop_reaction": "sell_part",
                "t_max_loss": "up_to_5",
                "t_portfolio_choice": "portfolio_a",
            },
            2,
        ),
        ({}, 3),
        ({"t_max_loss": "up_to_20"}, 4),
        (
            {
                "t_drop_reaction": "buy_more",
                "t_max_loss": "over_20",
                "t_portfolio_choice": "portfolio_c",
            },
            5,
        ),
    ],
)
def test_sco_tol_bands(changes: dict[str, str], expected_level: int) -> None:
    assert compute_risk_profile(answers(**changes), QUESTIONNAIRE).tolerance_level == expected_level


@pytest.mark.parametrize(
    ("horizon", "expected_level"),
    [("under_1", 1), ("from_1_to_3", 2), ("from_3_to_5", 3), ("from_5_to_10", 4), ("over_10", 5)],
)
def test_sco_hor_bands(horizon: str, expected_level: int) -> None:
    profile = compute_risk_profile(answers(h_horizon=horizon), QUESTIONNAIRE)

    assert profile.horizon_level == expected_level


# --- PRF-01: the final profile is the minimum ----------------------------------


def test_prf01_high_tolerance_low_capacity_is_capped_by_capacity() -> None:
    profile = compute_risk_profile(
        answers(
            t_drop_reaction="buy_more",
            t_max_loss="over_20",
            t_portfolio_choice="portfolio_c",
            c_income_stability="unstable",
            c_emergency_fund="none",
            c_share_invested="over_75",
            c_loss_impact="serious",
        ),
        QUESTIONNAIRE,
    )

    assert profile.tolerance_level == 5
    assert profile.capacity_level == 1
    assert profile.level == 1
    assert profile.limiting_dimensions == (Dimension.CAPACITY,)


def test_prf01_short_horizon_caps_the_profile() -> None:
    profile = compute_risk_profile(answers(h_horizon="under_1"), QUESTIONNAIRE)

    assert profile.level == 1
    assert profile.limiting_dimensions == (Dimension.HORIZON,)


def test_prf01_tolerance_limits_by_default() -> None:
    profile = compute_risk_profile(answers(), QUESTIONNAIRE)

    assert profile.limiting_dimensions == (Dimension.TOLERANCE,)


def test_prf01_reports_every_limiting_dimension_on_a_tie() -> None:
    profile = compute_risk_profile(answers(h_horizon="from_3_to_5"), QUESTIONNAIRE)

    assert profile.level == 3
    assert profile.limiting_dimensions == (Dimension.TOLERANCE, Dimension.HORIZON)


def test_applied_rules_are_traceable() -> None:
    profile = compute_risk_profile(answers(), QUESTIONNAIRE)

    assert profile.applied_rules == ("SCO-KNW", "SCO-CAP", "SCO-TOL", "SCO-HOR", "PRF-01", "KNW-01")


# --- KNW-01: complex products ---------------------------------------------------


def test_knw01_advanced_knowledge_and_leverage_answer_allows_complex() -> None:
    profile = compute_risk_profile(answers(k_education="finance_studies"), QUESTIONNAIRE)

    assert profile.knowledge_level == 3
    assert profile.complex_products_allowed


@pytest.mark.parametrize("wrong_answer", ["lose_100", "nothing", "dont_know"])
def test_knw01_advanced_level_with_a_wrong_leverage_answer(wrong_answer: str) -> None:
    profile = compute_risk_profile(
        answers(k_education="finance_profession", k_quiz_leverage=wrong_answer), QUESTIONNAIRE
    )

    assert profile.knowledge_level == 3
    assert not profile.complex_products_allowed


def test_knw01_right_leverage_answer_with_intermediate_level() -> None:
    profile = compute_risk_profile(answers(), QUESTIONNAIRE)

    assert profile.knowledge_level == 2
    assert not profile.complex_products_allowed


# --- Sustainability preferences ---------------------------------------------------


def test_no_sustainability_preferences() -> None:
    profile = compute_risk_profile(answers(), QUESTIONNAIRE)

    assert profile.sustainability == SustainabilityPreferences()


def test_detail_answers_are_ignored_without_preferences() -> None:
    profile = compute_risk_profile(
        answers(
            s_min_taxonomy="pct_30",
            s_min_sustainable="pct_50",
            s_pai_environment="yes",
            s_pai_social="yes",
        ),
        QUESTIONNAIRE,
    )

    assert profile.sustainability == SustainabilityPreferences()
    assert not profile.sustainability.considers_pai


def test_sustainability_preferences() -> None:
    profile = compute_risk_profile(
        answers(
            s_has_preferences="yes",
            s_min_taxonomy="pct_15",
            s_min_sustainable="pct_25",
            s_pai_environment="no",
            s_pai_social="yes",
        ),
        QUESTIONNAIRE,
    )

    assert profile.sustainability == SustainabilityPreferences(
        has_preferences=True,
        min_taxonomy_pct=15,
        min_sustainable_pct=25,
        pai_environment=False,
        pai_social=True,
    )
    assert profile.sustainability.considers_pai


def test_preferences_without_pai() -> None:
    profile = compute_risk_profile(
        answers(
            s_has_preferences="yes",
            s_min_taxonomy="pct_0",
            s_min_sustainable="pct_10",
            s_pai_environment="no",
            s_pai_social="no",
        ),
        QUESTIONNAIRE,
    )

    assert profile.sustainability.has_preferences
    assert not profile.sustainability.considers_pai


# --- Answer validation -------------------------------------------------------------


def test_missing_applicable_answer() -> None:
    choices = {key: value for key, value in BASE.items() if key != "c_debt"}

    with pytest.raises(AnswersError, match="c_debt"):
        validate_answers(Answers(questionnaire_version="1", choices=choices), QUESTIONNAIRE)


def test_conditional_questions_are_required_when_applicable() -> None:
    with pytest.raises(AnswersError, match="s_min_taxonomy"):
        validate_answers(answers(s_has_preferences="yes"), QUESTIONNAIRE)


def test_unknown_question() -> None:
    with pytest.raises(AnswersError, match="Unknown questions"):
        validate_answers(answers(not_a_question="x"), QUESTIONNAIRE)


def test_invalid_option() -> None:
    with pytest.raises(AnswersError, match="Invalid option"):
        validate_answers(answers(c_debt="enormous"), QUESTIONNAIRE)


def test_wrong_questionnaire_version() -> None:
    with pytest.raises(AnswersError, match="version"):
        validate_answers(Answers(questionnaire_version="0", choices=BASE), QUESTIONNAIRE)


# --- Inconsistency rules (INC-*) ---------------------------------------------------


def test_consistent_answers_have_no_inconsistencies() -> None:
    assert detect_inconsistencies(answers(), QUESTIONNAIRE) == ()


@pytest.mark.parametrize(
    ("rule_id", "changes"),
    [
        ("INC-01", {"k_quiz_leverage": "lose_100", "k_derivatives": "often"}),
        ("INC-02", {"k_experience": "none", "k_derivatives": "often"}),
        ("INC-03", {"o_purpose": "retirement", "h_horizon": "under_1"}),
        ("INC-04", {"o_purpose": "preserve_capital", "t_max_loss": "over_20"}),
        ("INC-05", {"c_emergency_fund": "none", "c_loss_impact": "none"}),
        ("INC-06", {"o_purpose": "short_term_speculation", "t_drop_reaction": "sell_all"}),
        ("INC-07", {"k_experience": "none", "k_derivatives": "never", "t_max_loss": "over_20"}),
    ],
)
def test_each_inconsistency_rule(rule_id: str, changes: dict[str, str]) -> None:
    found = detect_inconsistencies(answers(**changes), QUESTIONNAIRE)

    assert [inconsistency.rule_id for inconsistency in found] == [rule_id]
    assert set(found[0].questions) == set(changes)


def test_inconsistency_needs_all_conditions() -> None:
    assert detect_inconsistencies(answers(o_purpose="retirement"), QUESTIONNAIRE) == ()
    assert detect_inconsistencies(answers(h_horizon="under_1"), QUESTIONNAIRE) == ()


def test_several_inconsistencies_at_once() -> None:
    found = detect_inconsistencies(
        answers(k_quiz_leverage="dont_know", k_experience="none", k_derivatives="often"),
        QUESTIONNAIRE,
    )

    assert [inconsistency.rule_id for inconsistency in found] == ["INC-01", "INC-02"]


# --- Overall assessment ---------------------------------------------------------------


def test_assessment_without_inconsistencies_is_complete() -> None:
    assessment = assess_suitability(answers(), QUESTIONNAIRE)

    assert assessment.status is AssessmentStatus.COMPLETE
    assert assessment.profile.level == 3


def test_assessment_with_inconsistencies_is_pending() -> None:
    assessment = assess_suitability(
        answers(c_emergency_fund="none", c_loss_impact="none"), QUESTIONNAIRE
    )

    assert assessment.status is AssessmentStatus.PENDING_CLARIFICATION
    assert [i.rule_id for i in assessment.inconsistencies] == ["INC-05"]


# --- Example clients ----------------------------------------------------------------


def _assess_client(index: int):
    client = load_clients()[index]
    assert client.suitability_answers is not None
    return assess_suitability(
        Answers(questionnaire_version="1", choices=client.suitability_answers), QUESTIONNAIRE
    )


def test_client_1_conservative() -> None:
    assessment = _assess_client(0)

    assert assessment.profile.level == 1
    assert assessment.profile.limiting_dimensions == (Dimension.TOLERANCE,)
    assert assessment.profile.knowledge_level == 1
    assert assessment.status is AssessmentStatus.COMPLETE


def test_client_2_balanced_with_sustainability_preferences() -> None:
    assessment = _assess_client(1)

    assert assessment.profile.level == 3
    assert assessment.profile.knowledge_level == 2
    assert assessment.profile.sustainability == SustainabilityPreferences(
        has_preferences=True, min_taxonomy_pct=0, min_sustainable_pct=10, pai_environment=True
    )
    assert assessment.status is AssessmentStatus.COMPLETE


def test_client_3_high_tolerance_low_capacity_and_inconsistent() -> None:
    assessment = _assess_client(2)

    assert assessment.profile.tolerance_level == 5
    assert assessment.profile.capacity_level == 1
    assert assessment.profile.level == 1
    assert assessment.profile.limiting_dimensions == (Dimension.CAPACITY,)
    assert not assessment.profile.complex_products_allowed
    assert [i.rule_id for i in assessment.inconsistencies] == ["INC-01", "INC-02"]
    assert assessment.status is AssessmentStatus.PENDING_CLARIFICATION


# --- Properties ----------------------------------------------------------------------

ANY_ANSWERS = st.fixed_dictionaries(
    {
        question.id: st.sampled_from([option.id for option in question.options])
        for question in QUESTIONNAIRE.questions
    }
)


@settings(max_examples=300)
@given(ANY_ANSWERS)
def test_property_profile_never_exceeds_capacity_or_tolerance(choices: dict[str, str]) -> None:
    profile = compute_risk_profile(
        Answers(questionnaire_version="1", choices=choices), QUESTIONNAIRE
    )

    assert profile.level <= profile.capacity_level
    assert profile.level <= profile.tolerance_level
    assert profile.level <= profile.horizon_level
    assert profile.level == min(
        profile.capacity_level, profile.tolerance_level, profile.horizon_level
    )
    assert profile.limiting_dimensions


@settings(max_examples=200)
@given(
    ANY_ANSWERS,
    st.sampled_from([q for q in QUESTIONNAIRE.questions if q.dimension is Dimension.CAPACITY]),
)
def test_property_better_capacity_never_lowers_the_profile(
    choices: dict[str, str], question
) -> None:
    best_option = max(question.options, key=lambda option: option.points)
    before = compute_risk_profile(
        Answers(questionnaire_version="1", choices=choices), QUESTIONNAIRE
    )
    after = compute_risk_profile(
        Answers(questionnaire_version="1", choices={**choices, question.id: best_option.id}),
        QUESTIONNAIRE,
    )

    assert after.level >= before.level
