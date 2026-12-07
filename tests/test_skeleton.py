"""The package and its subpackages can be imported."""

import importlib

import pytest

import asesor_core


@pytest.mark.parametrize("subpackage", ["common", "suitability", "portfolio", "tax"])
def test_subpackages_are_importable(subpackage: str) -> None:
    module = importlib.import_module(f"asesor_core.{subpackage}")
    assert module.__doc__


def test_version_is_defined() -> None:
    assert asesor_core.__version__ == "0.1.0"
