"""Tests for the API health endpoint."""

from fastapi.testclient import TestClient

import asesor_core
from api.main import app

client = TestClient(app)

DISCLAIMER_ES = "Herramienta de demostración. No constituye asesoramiento financiero ni fiscal."
DISCLAIMER_EN = "Demonstration tool. It does not constitute financial or tax advice."


def test_health_defaults_to_spanish() -> None:
    response = client.get("/v1/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "version": asesor_core.__version__,
        "disclaimer": DISCLAIMER_ES,
    }


def test_health_in_english() -> None:
    response = client.get("/v1/health", params={"lang": "en"})

    assert response.status_code == 200
    assert response.json()["disclaimer"] == DISCLAIMER_EN


def test_health_rejects_unknown_language() -> None:
    response = client.get("/v1/health", params={"lang": "fr"})

    assert response.status_code == 422


def test_openapi_documents_health_endpoint() -> None:
    response = client.get("/openapi.json")

    assert response.status_code == 200
    assert "/v1/health" in response.json()["paths"]
