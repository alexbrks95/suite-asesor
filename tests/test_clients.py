"""Tests for the fictitious example clients."""

from pathlib import Path

import pytest

from asesor_core.common.clients import ClientsError, load_clients
from asesor_core.common.i18n import Language

CLIENT = """\
  - id: 00000000-0000-4000-8000-000000000001
    label: {es: Prueba, en: Test}
    age: 40
    employment: {es: Asalariado, en: Employee}
    annual_income: 30000
    financial_assets: 10000
    other_savings_income: 0
    goal: {es: Ahorro, en: Savings}
    horizon_years: 10
    story: {es: Cliente de prueba, en: Test client}
    showcases:
      - {es: algo, en: something}
"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "clients.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_example_dataset_is_valid() -> None:
    clients = load_clients()

    assert len(clients) == 3
    assert all(client.showcases for client in clients)


def test_example_dataset_covers_the_three_planned_cases() -> None:
    ages = sorted(client.age for client in load_clients())

    # One young client, one mid-career and one close to retirement.
    assert ages[0] < 35
    assert 35 <= ages[1] < 55
    assert ages[2] >= 55


def test_loads_a_client_in_both_languages(tmp_path: Path) -> None:
    (client,) = load_clients(_write(tmp_path, "clients:\n" + CLIENT))

    assert client.label.get(Language.ES) == "Prueba"
    assert client.label.get(Language.EN) == "Test"
    assert client.horizon_years == 10


def test_duplicate_pseudonyms(tmp_path: Path) -> None:
    with pytest.raises(ClientsError, match="Duplicate"):
        load_clients(_write(tmp_path, "clients:\n" + CLIENT + CLIENT))


def test_unknown_field_is_rejected(tmp_path: Path) -> None:
    # Keeps personal data (e.g. a national ID number) from slipping into unplanned fields.
    text = "clients:\n" + CLIENT + "    national_id: 12345678Z\n"

    with pytest.raises(ClientsError, match="Invalid client"):
        load_clients(_write(tmp_path, text))


def test_text_missing_a_language_is_rejected(tmp_path: Path) -> None:
    text = "clients:\n" + CLIENT.replace("{es: Prueba, en: Test}", "{es: Prueba}")

    with pytest.raises(ClientsError, match="Invalid client"):
        load_clients(_write(tmp_path, text))


def test_age_out_of_range(tmp_path: Path) -> None:
    text = "clients:\n" + CLIENT.replace("age: 40", "age: 15")

    with pytest.raises(ClientsError, match="Invalid client"):
        load_clients(_write(tmp_path, text))


def test_missing_clients_list(tmp_path: Path) -> None:
    with pytest.raises(ClientsError, match="'clients' list"):
        load_clients(_write(tmp_path, "something_else: 1\n"))


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ClientsError, match="Cannot read"):
        load_clients(tmp_path / "missing.yaml")
