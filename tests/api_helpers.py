"""Shared helpers for the API tests."""

from typing import Any

from fastapi.testclient import TestClient

from api.main import app
from asesor_core.common.clients import load_clients
from asesor_core.suitability.questionnaire import load_questionnaire

client = TestClient(app)
CLIENTS = load_clients()
QUESTIONNAIRE = load_questionnaire()

DISCLAIMER_ES = "Herramienta de demostración. No constituye asesoramiento financiero ni fiscal."
DISCLAIMER_EN = "Demonstration tool. It does not constitute financial or tax advice."
PROBLEM = "application/problem+json"


def answers(index: int, **changes: str) -> dict[str, Any]:
    """The answers of an example client, as the API receives them."""
    return {
        "questionnaire_version": QUESTIONNAIRE.version,
        "choices": dict(CLIENTS[index].suitability_answers or {}) | changes,
    }


def assert_problem(response: Any, status: int, problem: str) -> dict[str, Any]:
    """Check a problem details response and return its body."""
    assert response.status_code == status, response.text
    assert response.headers["content-type"] == PROBLEM
    body = response.json()
    assert body["type"] == f"urn:suite-asesor:problem:{problem}"
    assert body["status"] == status
    assert body["title"] and body["detail"]
    assert body["disclaimer"] in (DISCLAIMER_ES, DISCLAIMER_EN)
    return body
