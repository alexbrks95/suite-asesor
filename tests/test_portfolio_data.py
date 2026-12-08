"""Tests for the fund dataset and the local fund data provider."""

from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from asesor_core.common.i18n import Language, translate
from asesor_core.common.isin import is_fictitious_isin
from asesor_core.portfolio.data import (
    FUNDS_PATH,
    Fund,
    FundDataProvider,
    FundLegalForm,
    FundsError,
    LocalFundDataProvider,
    Region,
    Sector,
    UnknownFundError,
    load_funds,
)
from asesor_core.suitability.fit import FitOutcome, assess_fit, load_fit_rules
from asesor_core.suitability.products import load_products
from asesor_core.suitability.profile import Answers, assess_suitability
from asesor_core.suitability.questionnaire import load_questionnaire

PROVIDER = LocalFundDataProvider()


def _raw_funds() -> list[dict[str, Any]]:
    return yaml.safe_load(FUNDS_PATH.read_text(encoding="utf-8"))["funds"]


def _fund(**changes: Any) -> Fund:
    return Fund.model_validate(_raw_funds()[0] | changes)


def _write(tmp_path: Path, funds: object) -> Path:
    path = tmp_path / "funds.yaml"
    path.write_text(yaml.safe_dump({"funds": funds}, allow_unicode=True), encoding="utf-8")
    return path


def test_example_funds_load() -> None:
    funds = PROVIDER.list_funds()

    assert len(funds) == 13
    assert all(is_fictitious_isin(fund.isin) for fund in funds)
    assert all(len(fund.top_holdings) == 10 for fund in funds)
    assert len({fund.nav_date for fund in funds}) == 1


def test_dataset_covers_the_transfer_cases() -> None:
    """Module 3 needs an ETF and foreign funds that do and do not meet the requirements."""
    funds = PROVIDER.list_funds()
    foreign = [fund for fund in funds if not fund.is_spanish]

    assert any(fund.is_etf for fund in funds)
    assert any(fund.is_spanish for fund in funds)
    assert any(f.cnmv_registered and not f.is_etf and (f.unitholders or 0) >= 500 for f in foreign)
    assert any(not f.cnmv_registered for f in foreign)
    assert any(f.cnmv_registered and (f.unitholders or 0) < 500 for f in foreign)
    assert {fund.legal_form for fund in foreign} == set(FundLegalForm)


def test_fund_isins_do_not_clash_with_products() -> None:
    products = {product.isin for product in load_products()}

    assert not products & {fund.isin for fund in PROVIDER.list_funds()}


def test_provider_follows_the_protocol() -> None:
    assert isinstance(PROVIDER, FundDataProvider)
    assert PROVIDER.get_fund("ZZFND0000062").is_etf


def test_unknown_fund() -> None:
    with pytest.raises(UnknownFundError):
        PROVIDER.get_fund("ZZPRD0000013")


def test_a_fund_is_a_product_for_the_fit_rules() -> None:
    questionnaire = load_questionnaire()
    choices = yaml.safe_load((FUNDS_PATH.parent / "clients.yaml").read_text(encoding="utf-8"))[
        "clients"
    ][0]["suitability_answers"]
    client = assess_suitability(Answers(questionnaire_version="1", choices=choices), questionnaire)
    rules = load_fit_rules()

    money_market = assess_fit(client, PROVIDER.get_fund("ZZFND0000096"), rules)
    equity = assess_fit(client, PROVIDER.get_fund("ZZFND0000039"), rules)

    assert money_market.outcome is FitOutcome.SUITABLE
    assert equity.outcome is FitOutcome.NOT_SUITABLE


def test_every_region_and_sector_has_a_label() -> None:
    for lang in Language:
        for region in Region:
            assert translate(f"portfolio.region.{region.value}", lang)
        for sector in Sector:
            assert translate(f"portfolio.sector.{sector.value}", lang)


@pytest.mark.parametrize("field", ["regions", "sectors"])
def test_breakdown_must_add_up_to_100(field: str) -> None:
    breakdown = dict(_raw_funds()[0][field])
    first = next(iter(breakdown))
    breakdown[first] = "0.5"

    with pytest.raises(ValidationError, match="add up to 100"):
        _fund(**{field: breakdown})


def test_breakdown_weights_must_be_positive() -> None:
    with pytest.raises(ValidationError, match="positive"):
        _fund(regions={"europe": "110", "japan": "-10"})


def test_holdings_must_not_repeat() -> None:
    holding = {"name": "Microsoft", "weight_pct": "3"}

    with pytest.raises(ValidationError, match="repeat"):
        _fund(top_holdings=[holding, holding])


def test_holdings_cannot_exceed_100() -> None:
    holdings = [{"name": "A", "weight_pct": "60"}, {"name": "B", "weight_pct": "50"}]

    with pytest.raises(ValidationError, match="more than 100"):
        _fund(top_holdings=holdings)


def test_more_than_ten_holdings_are_rejected() -> None:
    holdings = [{"name": f"H{n}", "weight_pct": "1"} for n in range(11)]

    with pytest.raises(ValidationError):
        _fund(top_holdings=holdings)


def test_real_isin_is_rejected() -> None:
    with pytest.raises(ValidationError, match="fictitious"):
        _fund(isin="US0378331005")


def test_duplicate_isins(tmp_path: Path) -> None:
    raw = _raw_funds()

    with pytest.raises(FundsError, match="Duplicate ISINs"):
        load_funds(_write(tmp_path, [raw[0], raw[0]]))


def test_invalid_fund(tmp_path: Path) -> None:
    with pytest.raises(FundsError, match="Invalid fund"):
        load_funds(_write(tmp_path, [_raw_funds()[0] | {"ter_pct": "-1"}]))


def test_missing_funds_list(tmp_path: Path) -> None:
    with pytest.raises(FundsError, match="'funds' list"):
        load_funds(_write(tmp_path, {"not": "a list"}))


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(FundsError, match="Cannot read"):
        LocalFundDataProvider(tmp_path / "nope.yaml")
