"""Tests for exporting and importing a client case file."""

import json
from uuid import uuid4

import pytest

from asesor_core.case import CaseError, CaseFile, check_choices, export_case, import_case
from asesor_core.common.clients import load_clients
from asesor_core.suitability.questionnaire import load_questionnaire

QUESTIONNAIRE = load_questionnaire()


def _case(choices: dict[str, str] | None = None) -> CaseFile:
    client = load_clients()[0]
    return CaseFile(
        client_id=client.id,
        questionnaire_version=QUESTIONNAIRE.version,
        choices=(client.suitability_answers or {}) if choices is None else choices,
    )


def test_round_trip() -> None:
    case = _case()
    assert import_case(export_case(case), QUESTIONNAIRE) == case


def test_incomplete_answers_are_allowed() -> None:
    case = _case({"h_horizon": "over_10"})
    assert import_case(export_case(case), QUESTIONNAIRE).choices == {"h_horizon": "over_10"}


def test_export_is_readable_json() -> None:
    data = json.loads(export_case(_case({})))
    assert data["format_version"] == 1
    assert data["choices"] == {}


@pytest.mark.parametrize(
    "data",
    [
        b"not json",
        b"[]",
        b'{"client_id": "not-a-uuid", "questionnaire_version": "1", "choices": {}}',
    ],
)
def test_invalid_files_are_rejected(data: bytes) -> None:
    with pytest.raises(CaseError):
        import_case(data, QUESTIONNAIRE)


def test_results_cannot_be_injected() -> None:
    data = json.loads(export_case(_case()))
    data["profile"] = {"level": 5}
    with pytest.raises(CaseError):
        import_case(json.dumps(data).encode(), QUESTIONNAIRE)


def test_other_questionnaire_version_is_rejected() -> None:
    case = CaseFile(client_id=uuid4(), questionnaire_version="0.0.0", choices={})
    with pytest.raises(CaseError, match="version"):
        import_case(export_case(case), QUESTIONNAIRE)


@pytest.mark.parametrize("choices", [{"does_not_exist": "x"}, {"h_horizon": "forever"}])
def test_unknown_questions_or_options_are_rejected(choices: dict[str, str]) -> None:
    with pytest.raises(CaseError):
        check_choices(choices, QUESTIONNAIRE)
    with pytest.raises(CaseError):
        import_case(export_case(_case(choices)), QUESTIONNAIRE)
