"""Tests for the example products and their target markets."""

from pathlib import Path

import pytest
import yaml

from asesor_core.common.i18n import Language, translate
from asesor_core.suitability.products import (
    PRODUCTS_PATH,
    ClientType,
    Product,
    ProductsError,
    ProductType,
    ReturnProfile,
    load_products,
)


def _raw_products() -> list[dict]:
    return yaml.safe_load(PRODUCTS_PATH.read_text(encoding="utf-8"))["products"]


def _write(tmp_path: Path, products: object) -> Path:
    path = tmp_path / "products.yaml"
    path.write_text(yaml.safe_dump({"products": products}, allow_unicode=True), encoding="utf-8")
    return path


def test_example_products_load() -> None:
    products = load_products()

    assert len(products) == 11
    assert {product.product_type for product in products} == set(ProductType)
    assert any(product.complex for product in products)
    assert {product.sfdr_article for product in products} == {6, 8, 9}


def test_every_return_profile_is_used_and_labelled() -> None:
    used = {p for product in load_products() for p in product.target_market.return_profiles}

    assert used == set(ReturnProfile)
    for lang in Language:
        for profile in ReturnProfile:
            assert translate(f"suitability.return_profile.{profile.value}", lang)


def test_every_enum_value_has_a_label_in_both_languages() -> None:
    for lang in Language:
        for product_type in ProductType:
            assert translate(f"suitability.product_type.{product_type.value}", lang)
        for client_type in ClientType:
            assert translate(f"suitability.client_type.{client_type.value}", lang)
        assert "8" in translate("suitability.sfdr_article", lang, article=8)


def test_real_isin_is_rejected() -> None:
    raw = _raw_products()[0] | {"isin": "US0378331005"}  # a real, valid ISIN

    with pytest.raises(ValueError, match="fictitious"):
        Product.model_validate(raw)


def test_duplicate_isins(tmp_path: Path) -> None:
    raw = _raw_products()

    with pytest.raises(ProductsError, match="Duplicate ISINs"):
        load_products(_write(tmp_path, [raw[0], raw[0]]))


def test_invalid_product(tmp_path: Path) -> None:
    raw = _raw_products()[0] | {"sri": 8}

    with pytest.raises(ProductsError, match="Invalid product"):
        load_products(_write(tmp_path, [raw]))


def test_missing_products_list(tmp_path: Path) -> None:
    with pytest.raises(ProductsError, match="'products' list"):
        load_products(_write(tmp_path, {"not": "a list"}))


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ProductsError, match="Cannot read"):
        load_products(tmp_path / "nope.yaml")
