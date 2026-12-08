"""Investment products and their MiFID II target market (fictitious example data).

The target market follows the five categories of the ESMA Guidelines on MiFID II product
governance requirements (ESMA35-43-3448, paras. 19 and 20): type of client, knowledge and
experience, ability to bear losses, risk tolerance, and objectives and needs (including
the recommended holding period and sustainability-related features).

The thresholds are expressed in the scales of this tool (knowledge 1-3, the other
dimensions 1-5), so they can be compared directly with a `RiskProfile`. Objectives are
return profiles (`ReturnProfile`); the fit rules map each client objective onto them.
"""

from collections.abc import Iterable
from enum import IntEnum, StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator
from pydantic_core import PydanticCustomError

from asesor_core.common.i18n import LocalizedText
from asesor_core.common.isin import INVALID_ISIN_ERROR, is_fictitious_isin
from asesor_core.common.paths import EXAMPLES_DIR

PRODUCTS_PATH = EXAMPLES_DIR / "products.yaml"


class ProductsError(Exception):
    """The example products file is missing or invalid."""


class ClientType(StrEnum):
    """MiFID II client categories (Directive 2014/65/EU, Annex II and art. 30)."""

    RETAIL = "retail"
    PROFESSIONAL = "professional"
    ELIGIBLE_COUNTERPARTY = "eligible_counterparty"


class ProductType(StrEnum):
    MONEY_MARKET_FUND = "money_market_fund"
    BOND_FUND = "bond_fund"
    MIXED_FUND = "mixed_fund"
    EQUITY_FUND = "equity_fund"
    ETF = "etf"
    STRUCTURED_PRODUCT = "structured_product"
    LEVERAGED_ETP = "leveraged_etp"


class SfdrArticle(IntEnum):
    """Disclosure category under Regulation (EU) 2019/2088 (SFDR)."""

    ARTICLE_6 = 6
    ARTICLE_8 = 8
    ARTICLE_9 = 9


class ReturnProfile(StrEnum):
    """What the product is designed to deliver: the "objectives" of its target market.

    Modelled on the return profile of the European MiFID Template (EMT); hedging and
    "other" are left out because no example product needs them. # TODO-VERIFY field
    names and values against the EMT if a real data source is ever connected.
    """

    PRESERVATION = "preservation"
    INCOME = "income"
    GROWTH = "growth"
    SPECULATION = "speculation"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class TargetMarket(_Frozen):
    """Positive target market defined by the manufacturer (ESMA35-43-3448, para. 19)."""

    client_types: tuple[ClientType, ...] = Field(min_length=1)
    min_knowledge_level: int = Field(ge=1, le=3)
    min_capacity_level: int = Field(ge=1, le=5, description="Ability to bear losses")
    min_risk_tolerance_level: int = Field(ge=1, le=5)
    return_profiles: tuple[ReturnProfile, ...] = Field(
        min_length=1, description="Objectives the product is designed for"
    )


class Product(_Frozen):
    isin: str
    name: LocalizedText
    product_type: ProductType
    sri: int = Field(ge=1, le=7, description="PRIIPs summary risk indicator")
    complex: bool
    recommended_holding_years: int = Field(ge=0, le=30)
    sfdr_article: SfdrArticle
    taxonomy_pct: int = Field(
        ge=0, le=100, description="Minimum proportion of taxonomy-aligned investments"
    )
    sustainable_pct: int = Field(
        ge=0, le=100, description="Minimum proportion of SFDR sustainable investments"
    )
    pai_environment: bool = Field(description="Considers climate and environment PAI")
    pai_social: bool = Field(
        description="Considers social, employee, human rights and anti-corruption PAI"
    )
    target_market: TargetMarket

    @field_validator("isin")
    @classmethod
    def _fictitious_isin(cls, isin: str) -> str:
        if not is_fictitious_isin(isin):
            # The same error type as `Isin`, so adapters report it as an invalid ISIN.
            raise PydanticCustomError(
                INVALID_ISIN_ERROR, "'{isin}' is not a valid fictitious ISIN", {"isin": isin}
            )
        return isin


class UnknownProductError(KeyError):
    """No example product or fund has this ISIN."""


def find_product(isin: str, *catalogues: Iterable[Product]) -> Product:
    """The product with this ISIN, from the first catalogue that has it.

    Funds are products too, so the example funds can be searched as one more catalogue.
    """
    for catalogue in catalogues:
        for product in catalogue:
            if product.isin == isin:
                return product
    raise UnknownProductError(isin)


def load_products(path: Path = PRODUCTS_PATH) -> tuple[Product, ...]:
    """Read and validate the example products. ISINs must be unique."""
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, yaml.YAMLError) as error:
        raise ProductsError(f"Cannot read products from {path}: {error}") from error

    if not isinstance(data, dict) or not isinstance(data.get("products"), list):
        raise ProductsError(f"{path} must have a 'products' list at the top level")

    try:
        products = tuple(Product.model_validate(item) for item in data["products"])
    except ValidationError as error:
        raise ProductsError(f"Invalid product in {path}:\n{error}") from error

    isins = [product.isin for product in products]
    if len(isins) != len(set(isins)):
        raise ProductsError(f"Duplicate ISINs in {path}")
    return products
