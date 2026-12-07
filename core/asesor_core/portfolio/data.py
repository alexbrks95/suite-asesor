"""Fund data behind a provider interface (fictitious example data).

`FundDataProvider` is the only way the rest of the package reads fund data. The demo uses
`LocalFundDataProvider`, which reads a hand-maintained YAML file; a real source (a data
vendor or the firm's product database) can be plugged in later by implementing the same
protocol.

A `Fund` is a `Product` (so `assess_fit` works on it unchanged) plus the data needed to
analyse a portfolio and, in module 3, the tax treatment of a fund transfer: the index it
replicates (for index funds and ETFs), ongoing charges, domicile, CNMV registration,
number of unitholders, net asset value, region and sector breakdowns and the top 10
holdings.
"""

from datetime import date
from decimal import Decimal
from enum import StrEnum
from pathlib import Path
from typing import Protocol, runtime_checkable

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from asesor_core.common.paths import EXAMPLES_DIR
from asesor_core.suitability.products import Product, ProductType

FUNDS_PATH = EXAMPLES_DIR / "funds.yaml"

HUNDRED = Decimal(100)
MAX_TOP_HOLDINGS = 10


class FundsError(Exception):
    """The funds file is missing or invalid."""


class UnknownFundError(KeyError):
    """The provider has no fund with that ISIN."""


class Region(StrEnum):
    NORTH_AMERICA = "north_america"
    EUROPE = "europe"
    JAPAN = "japan"
    PACIFIC_EX_JAPAN = "pacific_ex_japan"
    EMERGING_MARKETS = "emerging_markets"


class Sector(StrEnum):
    """GICS sectors, plus government debt and cash for bond and money market funds.

    Corporate bonds are classified by the issuer's sector.
    """

    INFORMATION_TECHNOLOGY = "information_technology"
    FINANCIALS = "financials"
    HEALTH_CARE = "health_care"
    CONSUMER_DISCRETIONARY = "consumer_discretionary"
    COMMUNICATION_SERVICES = "communication_services"
    INDUSTRIALS = "industrials"
    CONSUMER_STAPLES = "consumer_staples"
    ENERGY = "energy"
    MATERIALS = "materials"
    UTILITIES = "utilities"
    REAL_ESTATE = "real_estate"
    GOVERNMENT = "government"
    CASH = "cash"


class Holding(BaseModel):
    """One of a fund's largest positions. Funds sharing a security use the same name."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    name: str = Field(min_length=1)
    weight_pct: Decimal = Field(gt=0, le=100)


def _check_breakdown[K](breakdown: dict[K, Decimal]) -> dict[K, Decimal]:
    if any(weight <= 0 for weight in breakdown.values()):
        raise ValueError("Breakdown weights must be positive")
    total = sum(breakdown.values(), Decimal(0))
    if total != HUNDRED:
        raise ValueError(f"Breakdown weights must add up to 100, not {total}")
    return breakdown


class Fund(Product):
    manager: str = Field(min_length=1, description="Fictitious management company")
    tracked_index: str | None = Field(
        min_length=1, description="Index the fund replicates; None if actively managed"
    )
    ter_pct: Decimal = Field(ge=0, le=10, description="Ongoing charges, % per year")
    domicile: str = Field(pattern=r"^[A-Z]{2}$", description="ISO 3166-1 country code")
    cnmv_registered: bool = Field(description="Registered with the CNMV for marketing in Spain")
    unitholders: int | None = Field(
        ge=0, description="Number of unitholders; unknown (None) for exchange-traded funds"
    )
    nav: Decimal = Field(gt=0, description="Net asset value per unit, in euros")
    nav_date: date
    regions: dict[Region, Decimal]
    sectors: dict[Sector, Decimal]
    top_holdings: tuple[Holding, ...] = Field(max_length=MAX_TOP_HOLDINGS)

    @property
    def is_etf(self) -> bool:
        return self.product_type is ProductType.ETF

    @property
    def is_spanish(self) -> bool:
        return self.domicile == "ES"

    @field_validator("regions", "sectors")
    @classmethod
    def _breakdown_adds_up(cls, breakdown: dict) -> dict:
        return _check_breakdown(breakdown)

    @field_validator("top_holdings")
    @classmethod
    def _holdings_are_consistent(cls, holdings: tuple[Holding, ...]) -> tuple[Holding, ...]:
        names = [holding.name for holding in holdings]
        if len(names) != len(set(names)):
            raise ValueError("Top holdings must not repeat a name")
        if sum((holding.weight_pct for holding in holdings), Decimal(0)) > HUNDRED:
            raise ValueError("Top holdings cannot weigh more than 100% in total")
        return holdings


@runtime_checkable
class FundDataProvider(Protocol):
    """Source of fund data. Implementations raise `UnknownFundError` for unknown ISINs."""

    def get_fund(self, isin: str) -> Fund: ...

    def list_funds(self) -> tuple[Fund, ...]: ...


def load_funds(path: Path = FUNDS_PATH) -> tuple[Fund, ...]:
    """Read and validate the funds file. ISINs must be unique."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, yaml.YAMLError) as error:
        raise FundsError(f"Cannot read funds from {path}: {error}") from error

    if not isinstance(data, dict) or not isinstance(data.get("funds"), list):
        raise FundsError(f"{path} must have a 'funds' list at the top level")

    try:
        funds = tuple(Fund.model_validate(item) for item in data["funds"])
    except ValidationError as error:
        raise FundsError(f"Invalid fund in {path}:\n{error}") from error

    isins = [fund.isin for fund in funds]
    if len(isins) != len(set(isins)):
        raise FundsError(f"Duplicate ISINs in {path}")
    return funds


class LocalFundDataProvider:
    """Fund data read once from a local YAML file (the demo dataset by default)."""

    def __init__(self, path: Path = FUNDS_PATH) -> None:
        self._funds = {fund.isin: fund for fund in load_funds(path)}

    def get_fund(self, isin: str) -> Fund:
        try:
            return self._funds[isin]
        except KeyError:
            raise UnknownFundError(isin) from None

    def list_funds(self) -> tuple[Fund, ...]:
        return tuple(self._funds.values())
