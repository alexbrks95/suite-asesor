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
from asesor_core.tax.savings_tax import TaxRules, UnknownTaxYearError

Lang = Annotated[
    Language,
    Query(description="Language of the texts in the response (Spanish by default)"),
]
DEFAULT_LANG = DEFAULT_LANGUAGE


def disclaimer(lang: Language) -> str:
    return translate("disclaimer", lang)


def unknown_tax_year(tax_year: int, rules: TaxRules) -> ProblemError:
    """The problem for a tax year without parameters, naming the years there are."""
    known = ", ".join(str(year) for year in sorted(rules.tax_years))
    return ProblemError(ProblemType.UNKNOWN_TAX_YEAR, year=tax_year, known=known)


def check_tax_year(tax_year: int, rules: TaxRules) -> None:
    """Raise the problem for `tax_year` unless the tax parameters cover it."""
    try:
        rules.scale(tax_year)
    except UnknownTaxYearError:
        raise unknown_tax_year(tax_year, rules) from None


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
