"""Tests for the portfolio analysis endpoint and the problem details of the API."""

from decimal import Decimal
from typing import Any

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from api.deps import fund_provider, portfolio_rules
from api.problems import install_problem_handlers
from asesor_core.common.i18n import Language
from asesor_core.common.isin import generate_fictitious_isin
from asesor_core.portfolio.analysis import analyse_portfolio, analyse_weights
from asesor_core.portfolio.fit import assess_portfolio_fit
from asesor_core.portfolio.metrics import WeightsError
from asesor_core.portfolio.rules import portfolio_message
from asesor_core.suitability.fit import load_fit_rules
from asesor_core.suitability.profile import Answers, assess_suitability
from tests.api_helpers import (
    CLIENTS,
    DISCLAIMER_EN,
    QUESTIONNAIRE,
    answers,
    assert_problem,
    client,
)

PROVIDER = fund_provider()
RULES = portfolio_rules()
WEIGHTS = {"AAFND0000043": "40", "AAFND0000084": "35", "AAFND0000100": "25"}


def lots(index: int) -> dict[str, Any]:
    portfolio = CLIENTS[index].portfolio
    assert portfolio is not None
    return portfolio.model_dump(mode="json")


def analysis(body: dict[str, Any], **params: str):
    return client.post("/v1/portfolio/analysis", json=body, params=params)


@pytest.mark.parametrize("index", [0, 1, 2])
def test_analysis_of_lots_is_exactly_the_engine_result(index: int) -> None:
    response = analysis({"portfolio": lots(index)})

    assert response.status_code == 200
    body = response.json()
    portfolio = CLIENTS[index].portfolio
    assert portfolio is not None
    expected = analyse_portfolio(portfolio, PROVIDER, RULES)
    assert body["analysis"] == expected.model_dump(mode="json")
    assert body["versions"] == {"portfolio": RULES.version}
    assert [a["rule_id"] for a in body["alerts"]] == [a.rule_id for a in expected.alerts]
    assert body["fit"] is None and body["fit_reasons"] == []


def test_amounts_are_decimal_strings() -> None:
    body = analysis({"portfolio": lots(0)}).json()["analysis"]

    assert isinstance(body["total_value"], str)
    assert all(isinstance(value, str) for value in body["values"].values())
    portfolio = CLIENTS[0].portfolio
    assert portfolio is not None
    exact = analyse_portfolio(portfolio, PROVIDER, RULES).total_value
    assert Decimal(body["total_value"]) == exact  # nothing lost on the way


def test_alert_messages_in_the_requested_language() -> None:
    body = analysis({"portfolio": lots(2)}, lang="en").json()

    portfolio = CLIENTS[2].portfolio
    assert portfolio is not None
    expected = analyse_portfolio(portfolio, PROVIDER, RULES)
    assert [a["message"] for a in body["alerts"]] == [
        portfolio_message(alert, RULES, PROVIDER, Language.EN) for alert in expected.alerts
    ]
    assert body["disclaimer"] == DISCLAIMER_EN
    assert body["risk_summary"].startswith("Indicative risk class")


def test_analysis_with_the_client_fit() -> None:
    body = analysis({"portfolio": lots(0), "answers": answers(0)}).json()

    portfolio = CLIENTS[0].portfolio
    assert portfolio is not None
    assessment = assess_suitability(Answers.model_validate(answers(0)), QUESTIONNAIRE)
    weights = analyse_portfolio(portfolio, PROVIDER, RULES).weights
    expected = assess_portfolio_fit(assessment, weights, PROVIDER, load_fit_rules(), RULES)
    assert body["fit"] == expected.model_dump(mode="json")
    assert body["fit"]["outcome"] == "not_suitable"
    assert [r["rule_id"] for r in body["fit_reasons"]] == [
        c.rule_id for c in expected.failed_checks
    ]
    assert body["fit_outcome_text"]
    assert set(body["versions"]) == {"portfolio", "questionnaire", "product_fit"}


def test_analysis_of_weights() -> None:
    body = analysis({"weights": WEIGHTS, "total_value": "50000"}).json()

    expected = analyse_weights(
        {isin: Decimal(w) for isin, w in WEIGHTS.items()}, Decimal(50000), PROVIDER, RULES
    )
    assert body["analysis"] == expected.model_dump(mode="json")
    assert Decimal(body["analysis"]["values"]["AAFND0000043"]) == 20000
    assert body["alerts"] == []


def test_weights_default_to_one_hundred_thousand_euros() -> None:
    body = analysis({"weights": WEIGHTS}).json()

    assert Decimal(body["analysis"]["total_value"]) == 100_000


def test_weights_that_do_not_add_up() -> None:
    response = analysis({"weights": {"AAFND0000043": "60", "AAFND0000084": "30"}})

    body = assert_problem(response, 422, "invalid-weights")
    assert "not 90" in body["errors"][0]["msg"]


def test_the_engine_checks_weights_and_total_too() -> None:
    with pytest.raises(WeightsError):
        analyse_weights({"AAFND0000043": Decimal(90)}, Decimal(1000), PROVIDER, RULES)
    with pytest.raises(ValueError, match="total value"):
        analyse_weights({"AAFND0000043": Decimal(100)}, Decimal(0), PROVIDER, RULES)


def test_invalid_isin_in_the_lots() -> None:
    portfolio = lots(0)
    portfolio["positions"][0]["isin"] = "AAFND0000010"
    response = analysis({"portfolio": portfolio})

    body = assert_problem(response, 422, "invalid-isin")
    assert body["errors"][0]["loc"][-1] == "isin"


def test_invalid_isin_in_the_weights() -> None:
    assert_problem(analysis({"weights": {"ES123": "100"}}), 422, "invalid-isin")


def test_unknown_fund() -> None:
    unknown = generate_fictitious_isin("FND999999")
    response = analysis({"weights": {unknown: "100"}})

    body = assert_problem(response, 422, "unknown-fund")
    assert unknown in body["detail"]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({}, "either `portfolio` or `weights`"),
        ({"portfolio": lots(0), "weights": WEIGHTS}, "either `portfolio` or `weights`"),
        ({"portfolio": lots(0), "total_value": "1000"}, "only with `weights`"),
    ],
)
def test_one_portfolio_per_request(body: dict[str, Any], message: str) -> None:
    problem = assert_problem(analysis(body), 422, "validation")
    assert message in problem["errors"][0]["msg"]


def test_answers_for_another_version() -> None:
    sent = {"weights": WEIGHTS, "answers": answers(0) | {"questionnaire_version": "0"}}

    assert_problem(analysis(sent), 409, "questionnaire-version")


# --- Problem details for anything else -------------------------------------------------------


def test_unknown_route_is_a_problem() -> None:
    body = assert_problem(client.get("/v1/nothing", params={"lang": "en"}), 404, "not-found")
    assert body["instance"] == "/v1/nothing"
    assert body["disclaimer"] == DISCLAIMER_EN


def test_wrong_method_is_a_problem() -> None:
    assert_problem(client.get("/v1/portfolio/analysis"), 405, "method-not-allowed")


@pytest.mark.parametrize("status", [400, 401, 413])
def test_other_http_errors_keep_their_status(status: int) -> None:
    app = FastAPI()
    install_problem_handlers(app)

    @app.get("/fails")
    def fails() -> None:
        raise HTTPException(status_code=status)

    response = TestClient(app).get("/fails", params={"lang": "en"})

    body = assert_problem(response, status, "http-error")
    assert f"HTTP {status}" in body["detail"]


def test_problems_are_documented() -> None:
    paths = client.get("/openapi.json").json()["paths"]

    for path, method in [
        ("/v1/suitability/questionnaire", "get"),
        ("/v1/suitability/profile", "post"),
        ("/v1/suitability/fit", "post"),
        ("/v1/suitability/assessments", "post"),
        ("/v1/audit/verification", "get"),
        ("/v1/portfolio/analysis", "post"),
    ]:
        assert method in paths[path], path
    profile = paths["/v1/suitability/profile"]["post"]["responses"]
    assert "application/problem+json" in profile["409"]["content"]
