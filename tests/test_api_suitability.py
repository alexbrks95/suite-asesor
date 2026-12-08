"""Tests for the suitability endpoints: questionnaire, profile and fit."""

import pytest

from api.deps import fund_provider
from asesor_core.common.i18n import Language
from asesor_core.common.isin import generate_fictitious_isin
from asesor_core.suitability.fit import assess_fit, fit_message, load_fit_rules
from asesor_core.suitability.presentation import profile_label
from asesor_core.suitability.products import load_products
from asesor_core.suitability.profile import Answers, assess_suitability
from tests.api_helpers import (
    DISCLAIMER_EN,
    DISCLAIMER_ES,
    QUESTIONNAIRE,
    answers,
    assert_problem,
    client,
)

FIT_RULES = load_fit_rules()
MONEY_MARKET = "ZZFND0000096"  # a fund: suitable for case 1
TECH = "ZZFND0000120"  # a fund: needs more knowledge than case 1 has


def core_assessment(index: int, **changes: str):
    return assess_suitability(Answers.model_validate(answers(index, **changes)), QUESTIONNAIRE)


# --- Questionnaire ----------------------------------------------------------------------------


def test_questionnaire_in_spanish_by_default() -> None:
    response = client.get("/v1/suitability/questionnaire")

    assert response.status_code == 200
    body = response.json()
    assert body["version"] == QUESTIONNAIRE.version
    assert body["versions"] == {"questionnaire": QUESTIONNAIRE.version}
    assert body["disclaimer"] == DISCLAIMER_ES
    first = QUESTIONNAIRE.blocks[0]
    assert body["blocks"][0]["title"] == first.title.es
    question = body["blocks"][0]["questions"][0]
    assert question["text"] == first.questions[0].text.es
    assert [o["id"] for o in question["options"]] == [o.id for o in first.questions[0].options]
    # Scoring is not exposed: only ids and texts.
    assert set(question["options"][0]) == {"id", "text"}


def test_questionnaire_in_english_keeps_conditions() -> None:
    body = client.get("/v1/suitability/questionnaire", params={"lang": "en"}).json()

    assert body["disclaimer"] == DISCLAIMER_EN
    questions = [q for block in body["blocks"] for q in block["questions"]]
    assert len(questions) == len(QUESTIONNAIRE.questions)
    conditional = next(q for q in QUESTIONNAIRE.questions if q.only_if is not None)
    view = next(q for q in questions if q["id"] == conditional.id)
    assert view["text"] == conditional.text.en
    assert conditional.only_if is not None
    assert view["only_if"] == {
        "question": conditional.only_if.question,
        "in": list(conditional.only_if.options),
    }


def test_unknown_language_is_a_problem() -> None:
    response = client.get("/v1/suitability/questionnaire", params={"lang": "fr"})

    body = assert_problem(response, 422, "validation")
    assert body["errors"][0]["loc"] == ["query", "lang"]


# --- Profile ----------------------------------------------------------------------------------


@pytest.mark.parametrize("index", [0, 1, 2])
def test_profile_is_exactly_the_engine_result(index: int) -> None:
    response = client.post("/v1/suitability/profile", json=answers(index))

    assert response.status_code == 200
    body = response.json()
    expected = core_assessment(index)
    assert body["assessment"] == expected.model_dump(mode="json")
    assert body["profile_label"] == profile_label(expected.profile, Language.ES)


def test_conservative_client_profile() -> None:
    body = client.post("/v1/suitability/profile", json=answers(0), params={"lang": "en"}).json()

    assert body["assessment"]["profile"]["level"] == 1
    assert body["assessment"]["status"] == "complete"
    assert body["profile_label"] == "1 · Conservative"
    assert body["inconsistencies"] == []


def test_inconsistencies_come_with_their_rule_and_message() -> None:
    body = client.post("/v1/suitability/profile", json=answers(2)).json()

    assert body["assessment"]["status"] == "pending_clarification"
    first = body["inconsistencies"][0]
    rule = QUESTIONNAIRE.inconsistency_rule(first["rule_id"])
    assert first["message"] == rule.message.es
    assert first["questions"] == [c.question for c in rule.when]


def test_profile_for_another_questionnaire_version() -> None:
    sent = answers(0) | {"questionnaire_version": "0"}
    response = client.post("/v1/suitability/profile", json=sent, params={"lang": "en"})

    body = assert_problem(response, 409, "questionnaire-version")
    assert "version 0" in body["detail"]
    assert body["disclaimer"] == DISCLAIMER_EN
    assert body["instance"] == "/v1/suitability/profile"


def test_profile_with_a_missing_answer() -> None:
    sent = answers(0)
    del sent["choices"][QUESTIONNAIRE.questions[0].id]
    response = client.post("/v1/suitability/profile", json=sent)

    body = assert_problem(response, 422, "invalid-answers")
    assert body["errors"][0]["loc"] == ["body"]
    assert "is not answered" in body["errors"][0]["msg"]


def test_profile_with_an_unexpected_field() -> None:
    response = client.post("/v1/suitability/profile", json=answers(0) | {"profile": 5})

    body = assert_problem(response, 422, "validation")
    assert body["errors"][0]["type"] == "extra_forbidden"


# --- Fit --------------------------------------------------------------------------------------


def test_fit_of_a_suitable_fund() -> None:
    response = client.post(
        "/v1/suitability/fit", json={"answers": answers(0), "isin": MONEY_MARKET}
    )

    assert response.status_code == 200
    body = response.json()
    assert body["fit"]["outcome"] == "suitable"
    assert body["reasons"] == []
    assert body["versions"] == {"questionnaire": "1", "product_fit": FIT_RULES.version}


def test_fit_gives_every_failed_rule_with_its_message() -> None:
    response = client.post(
        "/v1/suitability/fit", json={"answers": answers(0), "isin": TECH}, params={"lang": "en"}
    )

    body = response.json()
    product = fund_provider().get_fund(TECH)
    expected = assess_fit(core_assessment(0), product, FIT_RULES)
    assert body["fit"] == expected.model_dump(mode="json")
    assert body["outcome_text"] == "Not suitable"
    assert body["product_name"] == product.name.en
    assert [r["rule_id"] for r in body["reasons"]] == [c.rule_id for c in expected.failed_checks]
    assert "TM-KNW" in [r["rule_id"] for r in body["reasons"]]
    assert body["reasons"][0]["message"] == fit_message(
        expected.failed_checks[0], FIT_RULES, Language.EN
    )


def test_fit_of_an_example_product() -> None:
    product = load_products()[0]
    body = client.post(
        "/v1/suitability/fit", json={"answers": answers(1), "isin": product.isin}
    ).json()

    assert body["fit"]["isin"] == product.isin
    assert body["product_name"] == product.name.es


def test_fit_of_a_product_sent_in_full() -> None:
    product = load_products()[0].model_dump(mode="json")
    body = client.post("/v1/suitability/fit", json={"answers": answers(1), "product": product})

    assert body.status_code == 200
    assert body.json()["fit"]["isin"] == product["isin"]


def test_fit_of_a_pending_assessment_is_pending() -> None:
    body = client.post(
        "/v1/suitability/fit", json={"answers": answers(2), "isin": MONEY_MARKET}
    ).json()

    assert body["fit"]["outcome"] == "pending_clarification"
    assert body["reasons"][0]["rule_id"] == "FIT-PEND"


def test_fit_with_an_invalid_isin() -> None:
    response = client.post(
        "/v1/suitability/fit", json={"answers": answers(0), "isin": "ZZFND0000097"}
    )

    body = assert_problem(response, 422, "invalid-isin")
    assert body["errors"][0]["loc"] == ["body", "isin"]


@pytest.mark.parametrize("isin", ["ZZFND0000048", "ES0000000000"])
def test_fit_of_a_product_sent_with_an_invalid_isin(isin: str) -> None:
    # A wrong check digit, and a real-looking ISIN without the fictitious prefix.
    product = load_products()[0].model_dump(mode="json") | {"isin": isin}
    response = client.post("/v1/suitability/fit", json={"answers": answers(0), "product": product})

    body = assert_problem(response, 422, "invalid-isin")
    assert body["errors"][0]["loc"] == ["body", "product", "isin"]


def test_fit_with_an_unknown_isin() -> None:
    unknown = generate_fictitious_isin("FND999999")
    response = client.post("/v1/suitability/fit", json={"answers": answers(0), "isin": unknown})

    body = assert_problem(response, 422, "unknown-product")
    assert unknown in body["detail"]


@pytest.mark.parametrize(
    "extra", [{}, {"isin": MONEY_MARKET, "product": load_products()[0].model_dump(mode="json")}]
)
def test_fit_needs_exactly_one_product(extra: dict[str, object]) -> None:
    response = client.post("/v1/suitability/fit", json={"answers": answers(0)} | extra)

    body = assert_problem(response, 422, "validation")
    assert "either `isin` or `product`" in body["errors"][0]["msg"]
