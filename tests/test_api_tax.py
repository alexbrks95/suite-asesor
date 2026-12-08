"""Tests for the tax and fund endpoints."""

from decimal import Decimal
from typing import Any

import pytest

from api.deps import fund_provider, tax_rules
from asesor_core.common.i18n import Language
from asesor_core.common.isin import generate_fictitious_isin
from asesor_core.tax.migration import migration_alert_text, plan_migration
from asesor_core.tax.savings_tax import savings_tax
from asesor_core.tax.simulator import SimulationInput, simulate_transfer_vs_redemption
from asesor_core.tax.transfers import is_transferable
from tests.api_helpers import CLIENTS, DISCLAIMER_EN, assert_problem, client

PROVIDER = fund_provider()
RULES = tax_rules()
TARGET = {"ZZFND0000047": "50", "ZZFND0000104": "30", "ZZFND0000138": "20"}
SIMULATION: dict[str, Any] = {
    "initial_capital": "10000",
    "gross_return_pct": "7",
    "ter_pcts": ["0.5", "0.5", "0.5"],
    "years": 15,
    "switches": 2,
    "tax_year": 2026,
    "other_savings_income": "3000",
}


def migration_body(**changes: Any) -> dict[str, Any]:
    portfolio = CLIENTS[1].portfolio
    assert portfolio is not None
    return {
        "portfolio": portfolio.model_dump(mode="json"),
        "target_weights": TARGET,
        "tax_year": 2026,
    } | changes


# --- Savings tax ------------------------------------------------------------------------------


def test_savings_tax_is_the_engine_result() -> None:
    body = {"base": "10000", "tax_year": 2026, "other_savings_income": "3000"}
    response = client.post("/v1/tax/savings-tax", json=body)

    assert response.status_code == 200
    result = response.json()
    expected = savings_tax(Decimal(10000), 2026, Decimal(3000), rules=RULES)
    assert Decimal(result["tax"]) == expected
    # 3,000 € at 19 %, then 7,000 € at 21 %, minus the tax on the other 3,000 € alone.
    assert expected == Decimal(3000) * Decimal("0.19") + Decimal(7000) * Decimal("0.21")
    assert result["tax_text"] == "2.040,00 €"
    assert result["versions"] == {"tax": RULES.version}
    assert [b["lower"] for b in result["scale"]] == ["0", "6000", "50000", "200000", "300000"]


def test_savings_tax_accepts_numbers_too() -> None:
    response = client.post("/v1/tax/savings-tax", json={"base": 1000.5, "tax_year": 2026})

    assert Decimal(response.json()["tax"]) == savings_tax(Decimal("1000.5"), 2026, rules=RULES)


def test_savings_tax_of_a_year_without_parameters() -> None:
    response = client.post(
        "/v1/tax/savings-tax", json={"base": "1000", "tax_year": 1999}, params={"lang": "en"}
    )

    body = assert_problem(response, 422, "unknown-tax-year")
    assert "1999" in body["detail"] and "2026" in body["detail"]


def test_savings_tax_rejects_negative_other_income() -> None:
    response = client.post(
        "/v1/tax/savings-tax",
        json={"base": "1000", "tax_year": 2026, "other_savings_income": "-1"},
    )

    body = assert_problem(response, 422, "validation")
    assert body["errors"][0]["loc"] == ["body", "other_savings_income"]


# --- Transfer simulation ----------------------------------------------------------------------


def test_simulation_is_the_engine_result() -> None:
    response = client.post("/v1/tax/transfer-simulation", json=SIMULATION, params={"lang": "en"})

    assert response.status_code == 200
    body = response.json()
    expected = simulate_transfer_vs_redemption(SimulationInput.model_validate(SIMULATION), RULES)
    assert body["result"] == expected.model_dump(mode="json")
    # The derived figures are part of the result.
    assert Decimal(body["result"]["difference"]) == expected.difference
    assert Decimal(body["result"]["deferred_tax"]) == expected.deferred_tax
    assert body["conclusion"].startswith("With these parameters, switching leaves €654.44")
    assert body["disclaimer"] == DISCLAIMER_EN


def test_simulation_needs_one_ongoing_charge_per_fund() -> None:
    response = client.post("/v1/tax/transfer-simulation", json=SIMULATION | {"ter_pcts": ["0.5"]})

    body = assert_problem(response, 422, "validation")
    assert "switches + 1" in body["errors"][0]["msg"]


def test_simulation_of_a_year_without_parameters() -> None:
    response = client.post("/v1/tax/transfer-simulation", json=SIMULATION | {"tax_year": 2030})

    assert_problem(response, 422, "unknown-tax-year")


# --- Migration plan ---------------------------------------------------------------------------


def test_migration_plan_is_the_engine_result() -> None:
    response = client.post("/v1/tax/migration-plan", json=migration_body())

    assert response.status_code == 200
    body = response.json()
    portfolio = CLIENTS[1].portfolio
    assert portfolio is not None
    expected = plan_migration(
        portfolio, {k: Decimal(v) for k, v in TARGET.items()}, PROVIDER, 2026, rules=RULES
    )
    assert body["plan"] == expected.model_dump(mode="json")
    assert Decimal(body["plan"]["tax_avoided"]) == expected.tax_avoided
    assert body["illustrative"].startswith("La cartera objetivo es un ejemplo ilustrativo")
    assert [a["message"] for a in body["alerts"]] == [
        migration_alert_text(alert, PROVIDER, Language.ES) for alert in expected.alerts
    ]
    assert body["alerts"][0]["rule_id"] == "TAX-TRF-ETF"
    assert body["summary"][0]["value"] == "93.870,44 €"


def test_migration_plan_with_other_income_and_pending_losses() -> None:
    pending = [{"tax_year": 2024, "part": "capital_gains", "amount": "1000"}]
    with_losses = client.post(
        "/v1/tax/migration-plan",
        json=migration_body(other_savings_income="5000", pending_losses=pending),
    ).json()
    without = client.post(
        "/v1/tax/migration-plan", json=migration_body(other_savings_income="5000")
    ).json()

    assert Decimal(with_losses["plan"]["tax"]) < Decimal(without["plan"]["tax"])


def test_migration_target_that_does_not_add_up() -> None:
    response = client.post(
        "/v1/tax/migration-plan", json=migration_body(target_weights={"ZZFND0000047": "90"})
    )

    body = assert_problem(response, 422, "invalid-weights")
    assert body["errors"][0]["loc"] == ["body", "target_weights"]


def test_migration_to_an_unknown_fund() -> None:
    unknown = generate_fictitious_isin("FND999999")
    response = client.post(
        "/v1/tax/migration-plan", json=migration_body(target_weights={unknown: "100"})
    )

    assert_problem(response, 422, "unknown-fund")


@pytest.mark.parametrize("year", [2026, 2027])
def test_migration_pending_losses_must_be_from_earlier_years(year: int) -> None:
    pending = [{"tax_year": year, "part": "capital_gains", "amount": "100"}]
    for path in ("/v1/tax/migration-plan", "/v1/reports/migration-plan"):
        body = migration_body(pending_losses=pending)
        if "reports" in path:
            body["client_id"] = "6f1c2a52-1d4e-4c43-9b8e-3d1d8a9f2b10"
        response = client.post(path, json=body)

        body = assert_problem(response, 422, "validation")
        assert "pending_losses" in body["errors"][0]["msg"]


@pytest.mark.parametrize(
    ("changes", "field", "error_type"),
    [
        ({"on": "2025-12-15"}, "on", "moves_date_tax_year"),
        ({"tax_year": 2025}, "tax_year", "moves_date_tax_year"),
        ({"on": "2026-01-05", "recent_lot": "2026-02-02"}, "on", "moves_date_before_purchase"),
        ({"recent_lot": "2026-12-01"}, "portfolio", "moves_date_before_purchase"),
    ],
)
def test_migration_moves_date_must_fit_the_tax_year_and_the_lots(
    changes: dict[str, Any], field: str, error_type: str
) -> None:
    body = migration_body(**changes)
    recent_lot = body.pop("recent_lot", None)
    if recent_lot is not None:
        lot = {"purchase_date": recent_lot, "units": "10", "unit_price": "20"}
        body["portfolio"]["positions"][0]["lots"].append(lot)
    response = client.post("/v1/tax/migration-plan", json=body)

    body = assert_problem(response, 422, "validation")
    assert body["errors"][0]["loc"] == ["body", field]
    assert body["errors"][0]["type"] == error_type
    assert body["detail"] == "La petición tiene errores de validación: revisa `errors`."


def test_migration_to_an_invalid_isin() -> None:
    response = client.post(
        "/v1/tax/migration-plan", json=migration_body(target_weights={"ZZFND0000048": "100"})
    )

    assert_problem(response, 422, "invalid-isin")


# --- Fund transferability ---------------------------------------------------------------------


@pytest.mark.parametrize(
    ("isin", "transferable"), [("ZZFND0000047", True), ("ZZFND0000062", False)]
)
def test_transferability_is_the_engine_result(isin: str, transferable: bool) -> None:
    response = client.get(f"/v1/funds/{isin}/transferability", params={"tax_year": 2026})

    assert response.status_code == 200
    body = response.json()
    expected = is_transferable(PROVIDER.get_fund(isin), 2026, RULES)
    assert body["transferability"] == expected.model_dump(mode="json")
    assert body["transferability"]["transferable"] is transferable
    assert body["fund_name"] == PROVIDER.get_fund(isin).name.es


def test_an_etf_cannot_be_switched() -> None:
    body = client.get("/v1/funds/ZZFND0000062/transferability", params={"lang": "en"}).json()

    assert body["tax_year"] == max(RULES.tax_years)
    assert body["reasons"] == [
        {
            "code": "etf",
            "rule_id": "TAX-TRF-ETF",
            "message": "It is an exchange-traded fund (ETF): it cannot be switched (TAX-TRF-ETF).",
        }
    ]


def test_transferability_of_an_unknown_fund_is_not_found() -> None:
    unknown = generate_fictitious_isin("FND999999")

    body = assert_problem(client.get(f"/v1/funds/{unknown}/transferability"), 404, "unknown-fund")
    assert unknown in body["detail"]


def test_transferability_of_an_invalid_isin() -> None:
    body = assert_problem(client.get("/v1/funds/NOT-AN-ISIN/transferability"), 422, "invalid-isin")
    assert body["errors"][0]["loc"] == ["path", "isin"]


def test_transferability_of_a_year_without_parameters() -> None:
    response = client.get("/v1/funds/ZZFND0000047/transferability", params={"tax_year": 2000})

    assert_problem(response, 422, "unknown-tax-year")
