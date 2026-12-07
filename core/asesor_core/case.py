"""Client case file: what the app exports and imports as JSON.

A case holds the client's pseudonym, their questionnaire answers, possibly incomplete (so
work in progress can be saved), and their current portfolio as tax lots, if any. Results
are never imported: they are computed again from the answers and the portfolio, so a
hand-edited file cannot inject a profile or a valuation.
"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError

from asesor_core.portfolio.data import FundDataProvider, UnknownFundError
from asesor_core.portfolio.model import Portfolio
from asesor_core.suitability.questionnaire import Questionnaire

CASE_FORMAT_VERSION = 1


class CaseError(ValueError):
    """The case file is not valid JSON, not a case, or does not fit the questionnaire."""


class CaseFile(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    format_version: Literal[1] = CASE_FORMAT_VERSION
    client_id: UUID
    questionnaire_version: str
    choices: dict[str, str]
    portfolio: Portfolio | None = None


def check_choices(choices: dict[str, str], questionnaire: Questionnaire) -> None:
    """Raise `CaseError` if any choice names an unknown question or option.

    Unlike `validate_answers`, unanswered questions are allowed.
    """
    for question_id, option_id in choices.items():
        try:
            questionnaire.question(question_id).option(option_id)
        except KeyError as error:
            raise CaseError(f"Invalid choice {question_id}={option_id!r}") from error


def export_case(case: CaseFile) -> bytes:
    """The case as indented UTF-8 JSON, ready to download."""
    return case.model_dump_json(indent=2).encode("utf-8")


def import_case(
    data: bytes, questionnaire: Questionnaire, provider: FundDataProvider | None = None
) -> CaseFile:
    """Parse and check a case file against the current questionnaire and fund data."""
    try:
        case = CaseFile.model_validate_json(data)
    except ValidationError as error:
        raise CaseError(f"Not a valid case file: {error}") from error
    if case.questionnaire_version != questionnaire.version:
        raise CaseError(
            f"The case is for questionnaire version {case.questionnaire_version!r}, "
            f"not {questionnaire.version!r}"
        )
    check_choices(case.choices, questionnaire)
    if case.portfolio is not None and provider is not None:
        for isin in case.portfolio.isins:
            try:
                provider.get_fund(isin)
            except UnknownFundError as error:
                raise CaseError(f"The portfolio holds an unknown fund {isin!r}") from error
    return case
