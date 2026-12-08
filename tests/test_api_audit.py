"""Tests for recording assessments in the audit log and verifying it through the API."""

from collections.abc import Iterator
from pathlib import Path

import pytest

from api.deps import AuditSettings, audit_settings
from api.main import app
from asesor_core.suitability.audit import (
    KEY_ENV_VAR,
    load_audit_key,
    read_entries,
    verify_chain,
)
from asesor_core.suitability.profile import Answers, assess_suitability
from tests.api_helpers import CLIENTS, QUESTIONNAIRE, answers, assert_problem, client

TEST_KEY = "a-test-key-for-the-api-audit-tests-only"


@pytest.fixture
def audit(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[AuditSettings]:
    """A log in a temporary folder and a test key: the real log is never touched."""
    settings = AuditSettings(
        log_path=tmp_path / "audit.jsonl", anchor_path=tmp_path / "audit.anchor.json"
    )
    monkeypatch.setenv(KEY_ENV_VAR, TEST_KEY)
    app.dependency_overrides[audit_settings] = lambda: settings
    yield settings
    app.dependency_overrides.pop(audit_settings)


def record(index: int, **params: str):
    return client.post(
        "/v1/suitability/assessments",
        json={"client_id": str(CLIENTS[index].id), "answers": answers(index)},
        params=params,
    )


def test_record_an_assessment(audit: AuditSettings) -> None:
    response = record(0)

    assert response.status_code == 201
    body = response.json()
    [entry] = read_entries(audit.log_path)
    assert body["hash"] == entry.hash == body["entry"]["hash"]
    assert body["entry"] == entry.model_dump(mode="json")
    expected = assess_suitability(Answers.model_validate(answers(0)), QUESTIONNAIRE)
    assert body["assessment"] == expected.model_dump(mode="json")
    assert body["status_text"] == "Evaluación completa"
    # The answers are never stored, only their HMAC.
    assert "choices" not in audit.log_path.read_text(encoding="utf-8")


def test_entries_are_chained(audit: AuditSettings) -> None:
    first = record(0).json()
    second = record(2).json()

    assert second["entry"]["seq"] == 2
    assert second["entry"]["prev_hash"] == first["hash"]
    assert second["assessment"]["status"] == "pending_clarification"
    result = verify_chain(audit.log_path, audit.anchor_path, load_audit_key())
    assert result.is_valid and result.entries == 2


def test_invalid_answers_record_nothing(audit: AuditSettings) -> None:
    response = client.post(
        "/v1/suitability/assessments",
        json={"client_id": str(CLIENTS[0].id), "answers": answers(0) | {"choices": {}}},
    )

    assert_problem(response, 422, "invalid-answers")
    assert not audit.log_path.exists()


def test_record_without_the_key(audit: AuditSettings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(KEY_ENV_VAR)

    assert_problem(record(0), 503, "audit-unavailable")
    assert not audit.log_path.exists()


def test_record_refused_when_log_and_anchor_disagree(audit: AuditSettings) -> None:
    record(0)
    audit.anchor_path.unlink()

    body = assert_problem(record(1, lang="en"), 409, "audit-conflict")
    assert "/v1/audit/verification" in body["detail"]
    assert len(read_entries(audit.log_path)) == 1


def test_record_needs_a_pseudonym(audit: AuditSettings) -> None:
    response = client.post(
        "/v1/suitability/assessments", json={"client_id": "Ana", "answers": answers(0)}
    )

    body = assert_problem(response, 422, "validation")
    assert body["errors"][0]["loc"] == ["body", "client_id"]


# --- Verification -----------------------------------------------------------------------------


def test_verify_an_intact_log(audit: AuditSettings) -> None:
    record(0)
    record(1)

    body = client.get("/v1/audit/verification").json()

    assert body["valid"] is True
    assert body["entries"] == 2
    assert body["problems"] == []
    assert body["summary"] == "Registro íntegro: 2 evaluaciones verificadas."


def test_verify_an_empty_log(audit: AuditSettings) -> None:
    body = client.get("/v1/audit/verification").json()

    assert (body["valid"], body["entries"]) == (True, 0)


def test_verify_reports_each_problem_as_the_engine(audit: AuditSettings) -> None:
    for index in range(3):
        record(index)
    lines = audit.log_path.read_text(encoding="utf-8").splitlines()
    audit.log_path.write_text(lines[0] + "\n" + lines[2] + "\n", encoding="utf-8")

    response = client.get("/v1/audit/verification", params={"lang": "en"})

    assert response.status_code == 200
    body = response.json()
    expected = verify_chain(audit.log_path, audit.anchor_path, load_audit_key())
    assert body["valid"] is False
    assert [(p["kind"], p["seq"], p["line"]) for p in body["problems"]] == [
        (p.kind.value, p.seq, p.line) for p in expected.problems
    ]
    assert body["problems"][0] == {
        "kind": "missing",
        "seq": 2,
        "line": None,
        "message": "Assessment no. 2 is missing: it has been deleted from the log.",
    }


def test_verify_without_the_key(audit: AuditSettings, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(KEY_ENV_VAR)

    assert_problem(client.get("/v1/audit/verification"), 503, "audit-unavailable")
