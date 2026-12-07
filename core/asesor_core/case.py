"""Client case file: what the app exports and imports as JSON.

A case holds the client's pseudonym and their questionnaire answers, possibly incomplete
(so work in progress can be saved). Results are never imported: they are computed again
from the answers, so a hand-edited file cannot inject a profile. The portfolio is added
to the case in module 2.
"""

from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, ValidationError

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


def import_case(data: bytes, questionnaire: Questionnaire) -> CaseFile:
    """Parse and check a case file against the current questionnaire."""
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
    return case
