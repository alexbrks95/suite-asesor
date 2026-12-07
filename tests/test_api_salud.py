"""Tests del endpoint de salud de la API."""

from fastapi.testclient import TestClient

import asesor_core
from api.main import app
from asesor_core.comun.aviso import AVISO_LEGAL

cliente = TestClient(app)


def test_salud_responde_ok() -> None:
    respuesta = cliente.get("/v1/salud")

    assert respuesta.status_code == 200
    assert respuesta.json() == {
        "estado": "ok",
        "version": asesor_core.__version__,
        "aviso": AVISO_LEGAL,
    }


def test_documentacion_openapi_disponible() -> None:
    respuesta = cliente.get("/openapi.json")

    assert respuesta.status_code == 200
    assert "/v1/salud" in respuesta.json()["paths"]
