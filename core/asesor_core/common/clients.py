"""Fictitious example clients, shared by every page of the app and by the API.

Real data is never used: each client is identified by a pseudonym (UUID). Text shown to
the user is stored in both languages (`LocalizedText`).
"""

from pathlib import Path
from uuid import UUID

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from asesor_core.common.i18n import LocalizedText
from asesor_core.common.paths import EXAMPLES_DIR
from asesor_core.portfolio.model import Portfolio

CLIENTS_PATH = EXAMPLES_DIR / "clients.yaml"


class ClientsError(Exception):
    """The example clients file is missing or invalid."""


class ExampleClient(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID
    label: LocalizedText
    age: int = Field(ge=18, le=120)
    employment: LocalizedText
    annual_income: int = Field(ge=0, description="Gross euros per year")
    financial_assets: int = Field(ge=0, description="Euros")
    other_savings_income: int = Field(
        ge=0, description="Euros per year already taxed in the savings income base"
    )
    goal: LocalizedText
    horizon_years: int = Field(ge=1, le=60)
    story: LocalizedText
    showcases: tuple[LocalizedText, ...] = Field(min_length=1)
    suitability_answers: dict[str, str] | None = Field(
        default=None,
        description="Answers to the suitability questionnaire: question id -> option id",
    )
    portfolio: Portfolio | None = Field(default=None, description="Current portfolio")


def load_clients(path: Path = CLIENTS_PATH) -> tuple[ExampleClient, ...]:
    """Read and validate the example clients. Pseudonyms must be unique."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, yaml.YAMLError) as error:
        raise ClientsError(f"Cannot read clients from {path}: {error}") from error

    if not isinstance(data, dict) or not isinstance(data.get("clients"), list):
        raise ClientsError(f"{path} must have a 'clients' list at the top level")

    try:
        clients = tuple(ExampleClient.model_validate(item) for item in data["clients"])
    except ValidationError as error:
        raise ClientsError(f"Invalid client in {path}:\n{error}") from error

    ids = [client.id for client in clients]
    if len(ids) != len(set(ids)):
        raise ClientsError(f"Duplicate pseudonyms in {path}")
    return clients
