"""Comprueba que el paquete y sus subpaquetes se importan correctamente."""

import importlib

import pytest

import asesor_core
from asesor_core.comun.aviso import AVISO_LEGAL


@pytest.mark.parametrize("subpaquete", ["comun", "idoneidad", "analizador", "fiscal"])
def test_subpaquetes_importables(subpaquete: str) -> None:
    modulo = importlib.import_module(f"asesor_core.{subpaquete}")
    assert modulo.__doc__


def test_version_definida() -> None:
    assert asesor_core.__version__ == "0.1.0"


def test_aviso_legal() -> None:
    assert AVISO_LEGAL == (
        "Herramienta de demostración. No constituye asesoramiento financiero ni fiscal."
    )
