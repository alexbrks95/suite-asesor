"""Pieces shared by the routes: the language parameter and the engine errors they map."""

from typing import Annotated

from fastapi import Query

from api.problems import ProblemError, ProblemType, ValidationIssue
from asesor_core.common.i18n import DEFAULT_LANGUAGE, Language, translate
from asesor_core.suitability.profile import (
    Answers,
    AnswersError,
    QuestionnaireVersionError,
    SuitabilityAssessment,
    assess_suitability,
)
from asesor_core.suitability.questionnaire import Questionnaire

Lang = Annotated[
    Language,
    Query(description="Language of the texts in the response (Spanish by default)"),
]
DEFAULT_LANG = DEFAULT_LANGUAGE


def disclaimer(lang: Language) -> str:
    return translate("disclaimer", lang)


def assess(
    answers: Answers, questionnaire: Questionnaire, loc: tuple[str, ...] = ("body", "answers")
) -> SuitabilityAssessment:
    """The suitability assessment of these answers, or the problem that prevents it.

    `loc` is where the answers are in the request body, to point at them in the error.
    """
    try:
        return assess_suitability(answers, questionnaire)
    except QuestionnaireVersionError:
        raise ProblemError(
            ProblemType.QUESTIONNAIRE_VERSION,
            sent=answers.questionnaire_version,
            current=questionnaire.version,
        ) from None
    except AnswersError as error:
        issue = ValidationIssue(loc=loc, msg=str(error), type="invalid_answers")
        raise ProblemError(ProblemType.INVALID_ANSWERS, errors=[issue]) from None
