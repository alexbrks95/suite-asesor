"""Risk profile, inconsistency detection and the overall suitability assessment.

All functions are pure: they take the client's answers and the questionnaire and return
models. They never produce user-facing sentences; they return rule ids, which the
presentation layer turns into text through the questionnaire (`LocalizedText`).
"""

from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field

from asesor_core.suitability.questionnaire import (
    Dimension,
    Questionnaire,
    SustainabilityField,
)

# Dimensions that cap the final profile (rule PRF-01), in a fixed order for explanations.
CAPPING_DIMENSIONS = (Dimension.TOLERANCE, Dimension.CAPACITY, Dimension.HORIZON)


class AnswersError(ValueError):
    """The answers do not match the questionnaire (missing, unknown or invalid choices)."""


class QuestionnaireVersionError(AnswersError):
    """The answers are for a questionnaire version that is not the one in force."""


class Answers(BaseModel):
    """The client's choices: question id -> option id."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    questionnaire_version: str
    choices: dict[str, str]


class SustainabilityPreferences(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    has_preferences: bool = False
    min_taxonomy_pct: int = Field(default=0, ge=0, le=100)
    min_sustainable_pct: int = Field(default=0, ge=0, le=100)
    pai_environment: bool = Field(default=False, description="Climate and environment PAI")
    pai_social: bool = Field(
        default=False, description="Social, employee, human rights and anti-corruption PAI"
    )

    @property
    def considers_pai(self) -> bool:
        """Whether the client wants any principal adverse impact considered."""
        return self.pai_environment or self.pai_social


class RiskProfile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    questionnaire_version: str
    level: int = Field(ge=1, le=5, description="1 conservative … 5 aggressive")
    tolerance_level: int = Field(ge=1, le=5)
    capacity_level: int = Field(ge=1, le=5)
    horizon_level: int = Field(ge=1, le=5)
    knowledge_level: int = Field(ge=1, le=3, description="1 basic … 3 advanced")
    objective: str = Field(description="Option chosen in the objective question")
    complex_products_allowed: bool
    limiting_dimensions: tuple[Dimension, ...] = Field(
        description="Dimensions whose level equals the final profile (why it is not higher)"
    )
    points: dict[Dimension, int]
    sustainability: SustainabilityPreferences
    applied_rules: tuple[str, ...]


class Inconsistency(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    rule_id: str
    questions: tuple[str, ...]


class AssessmentStatus(StrEnum):
    COMPLETE = "complete"
    PENDING_CLARIFICATION = "pending_clarification"


class SuitabilityAssessment(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    profile: RiskProfile
    inconsistencies: tuple[Inconsistency, ...]
    status: AssessmentStatus


def validate_answers(answers: Answers, questionnaire: Questionnaire) -> None:
    """Raise `AnswersError` unless every applicable question has a valid choice.

    Questions whose `only_if` condition does not hold may be left unanswered; if they are
    answered anyway, the answer is ignored by the scoring.
    """
    if answers.questionnaire_version != questionnaire.version:
        raise QuestionnaireVersionError(
            f"Answers are for questionnaire version {answers.questionnaire_version!r}, "
            f"not {questionnaire.version!r}"
        )
    known = {question.id for question in questionnaire.questions}
    unknown = set(answers.choices) - known
    if unknown:
        raise AnswersError(f"Unknown questions: {sorted(unknown)}")

    for question in questionnaire.questions:
        choice = answers.choices.get(question.id)
        if choice is None:
            if question.is_applicable(answers.choices):
                raise AnswersError(f"Question {question.id!r} is not answered")
            continue
        if choice not in {option.id for option in question.options}:
            raise AnswersError(f"Invalid option {choice!r} for question {question.id!r}")


def _applicable_choices(answers: Answers, questionnaire: Questionnaire) -> dict[str, str]:
    return {
        question.id: answers.choices[question.id]
        for question in questionnaire.questions
        if question.id in answers.choices and question.is_applicable(answers.choices)
    }


def _points_by_dimension(
    choices: dict[str, str], questionnaire: Questionnaire
) -> dict[Dimension, int]:
    points = {rule.dimension: 0 for rule in questionnaire.scoring}
    for question in questionnaire.questions:
        if question.dimension in points and question.id in choices:
            points[question.dimension] += question.option(choices[question.id]).points
    return points


def _sustainability(
    choices: dict[str, str], questionnaire: Questionnaire
) -> SustainabilityPreferences:
    values: dict[str, bool | int] = {}
    for question in questionnaire.questions:
        if question.field is not None and question.id in choices:
            value = question.option(choices[question.id]).value
            if value is not None:
                values[question.field.value] = value
    if not values.get(SustainabilityField.HAS_PREFERENCES.value, False):
        return SustainabilityPreferences()
    return SustainabilityPreferences.model_validate(values)


def compute_risk_profile(answers: Answers, questionnaire: Questionnaire) -> RiskProfile:
    """Risk profile from the answers (rules SCO-*, PRF-01 and KNW-01).

    The final level is the lowest of risk tolerance, ability to bear losses and time
    horizon, so it can never exceed what the client can bear.
    """
    validate_answers(answers, questionnaire)
    choices = _applicable_choices(answers, questionnaire)
    points = _points_by_dimension(choices, questionnaire)
    levels = {
        dimension: questionnaire.scoring_rule(dimension).level_for(points[dimension])
        for dimension in points
    }

    final_level = min(levels[dimension] for dimension in CAPPING_DIMENSIONS)
    limiting = tuple(d for d in CAPPING_DIMENSIONS if levels[d] == final_level)

    complex_rule = questionnaire.profile_rules.complex_products
    complex_allowed = levels[Dimension.KNOWLEDGE] >= complex_rule.min_knowledge_level and all(
        condition.holds(choices) for condition in complex_rule.requires
    )

    return RiskProfile(
        questionnaire_version=questionnaire.version,
        level=final_level,
        tolerance_level=levels[Dimension.TOLERANCE],
        capacity_level=levels[Dimension.CAPACITY],
        horizon_level=levels[Dimension.HORIZON],
        knowledge_level=levels[Dimension.KNOWLEDGE],
        objective=choices[questionnaire.objective_question.id],
        complex_products_allowed=complex_allowed,
        limiting_dimensions=limiting,
        points=points,
        sustainability=_sustainability(choices, questionnaire),
        applied_rules=(
            *(rule.id for rule in questionnaire.scoring),
            questionnaire.profile_rules.final_profile.id,
            complex_rule.id,
        ),
    )


def detect_inconsistencies(
    answers: Answers, questionnaire: Questionnaire
) -> tuple[Inconsistency, ...]:
    """Inconsistency rules whose conditions all hold for these answers."""
    validate_answers(answers, questionnaire)
    choices = _applicable_choices(answers, questionnaire)
    return tuple(
        Inconsistency(rule_id=rule.id, questions=tuple(c.question for c in rule.when))
        for rule in questionnaire.inconsistency_rules
        if all(condition.holds(choices) for condition in rule.when)
    )


def assess_suitability(answers: Answers, questionnaire: Questionnaire) -> SuitabilityAssessment:
    """Profile plus inconsistencies. Any inconsistency leaves the assessment pending."""
    profile = compute_risk_profile(answers, questionnaire)
    inconsistencies = detect_inconsistencies(answers, questionnaire)
    status = (
        AssessmentStatus.PENDING_CLARIFICATION if inconsistencies else AssessmentStatus.COMPLETE
    )
    return SuitabilityAssessment(profile=profile, inconsistencies=inconsistencies, status=status)
