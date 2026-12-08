"""Tests for the PDF report endpoints."""

from io import BytesIO
from typing import Any

import pytest
from pypdf import PdfReader

from asesor_core.common.i18n import Language, translate
from tests.api_helpers import CLIENTS, answers, assert_problem, client


def pdf_text(data: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(BytesIO(data)).pages)


def cover(index: int) -> dict[str, Any]:
    return {"client_id": str(CLIENTS[index].id), "client_label": "Caso de prueba"}


def lots(index: int) -> dict[str, Any]:
    portfolio = CLIENTS[index].portfolio
    assert portfolio is not None
    return portfolio.model_dump(mode="json")


SIMULATION = {
    "initial_capital": "10000",
    "gross_return_pct": "7",
    "ter_pcts": ["0.5", "0.5", "0.5"],
    "years": 15,
    "switches": 2,
    "tax_year": 2026,
}


REPORTS = [
    ("suitability", lambda: cover(0) | {"answers": answers(0)}, "report.title"),
    ("portfolio", lambda: cover(0) | {"portfolio": lots(0), "answers": answers(0)}, None),
    ("transfer-simulation", lambda: SIMULATION, "tax.simulator.report_title"),
    (
        "migration-plan",
        lambda: (
            cover(1)
            | {
                "portfolio": lots(1),
                "target_weights": {"AAFND0000043": "60", "AAFND0000100": "40"},
                "tax_year": 2026,
            }
        ),
        "tax.migration.report_title",
    ),
]


@pytest.mark.parametrize(("kind", "body", "title_key"), REPORTS)
@pytest.mark.parametrize("lang", ["es", "en"])
def test_report_is_a_pdf_in_the_requested_language(
    kind: str, body: Any, title_key: str | None, lang: str
) -> None:
    response = client.post(f"/v1/reports/{kind}", json=body(), params={"lang": lang})

    assert response.status_code == 200, response.text
    assert response.headers["content-type"] == "application/pdf"
    disposition = response.headers["content-disposition"]
    assert disposition.startswith("attachment; filename=") and f"-{lang}.pdf" in disposition
    assert response.content.startswith(b"%PDF")
    text = pdf_text(response.content)
    language = Language(lang)
    assert translate("disclaimer", language) in text
    if title_key:
        assert translate(title_key, language) in text


def test_portfolio_report_without_answers() -> None:
    response = client.post("/v1/reports/portfolio", json=cover(2) | {"portfolio": lots(2)})

    assert response.status_code == 200
    assert "Caso de prueba" in pdf_text(response.content)


def test_report_errors_are_problems() -> None:
    sent = cover(0) | {"answers": answers(0) | {"questionnaire_version": "0"}}

    assert_problem(client.post("/v1/reports/suitability", json=sent), 409, "questionnaire-version")
    assert_problem(
        client.post("/v1/reports/transfer-simulation", json=SIMULATION | {"tax_year": 1990}),
        422,
        "unknown-tax-year",
    )
    assert_problem(
        client.post(
            "/v1/reports/migration-plan",
            json=cover(1)
            | {"portfolio": lots(1), "target_weights": {"AAFND0000043": "10"}, "tax_year": 2026},
        ),
        422,
        "invalid-weights",
    )


def test_a_report_needs_a_pseudonym() -> None:
    response = client.post("/v1/reports/suitability", json={"answers": answers(0)})

    body = assert_problem(response, 422, "validation")
    assert body["errors"][0]["loc"] == ["body", "client_id"]
