"""Tests for the suitability PDF report and the shared presentation helpers."""

import tempfile
from datetime import UTC, datetime
from io import BytesIO
from pathlib import Path
from uuid import uuid4

import pytest
from pypdf import PdfReader

from asesor_core.common.clients import load_clients
from asesor_core.common.i18n import Language, translate
from asesor_core.suitability.audit import AuditEntry, AuditKey, append_entry
from asesor_core.suitability.fit import FitOutcome, RuleId, load_fit_rules
from asesor_core.suitability.presentation import (
    OUTCOME_ORDER,
    answer_rows,
    assess_products,
    dimension_rows,
    inconsistency_items,
    outcome_text,
    profile_label,
    profile_rule_notes,
    sustainability_items,
)
from asesor_core.suitability.products import load_products
from asesor_core.suitability.profile import (
    Answers,
    AssessmentStatus,
    SuitabilityAssessment,
    assess_suitability,
)
from asesor_core.suitability.questionnaire import load_questionnaire
from asesor_core.suitability.report import ReportError, suitability_report

QUESTIONNAIRE = load_questionnaire()
CLIENTS = load_clients()
PRODUCTS = load_products()
RULES = load_fit_rules()
KEY = AuditKey(b"k" * 32)
MOMENT = datetime(2026, 12, 7, 15, 30, tzinfo=UTC)


def case(index: int) -> tuple[Answers, SuitabilityAssessment]:
    client = CLIENTS[index]
    answers = Answers(
        questionnaire_version=QUESTIONNAIRE.version, choices=client.suitability_answers or {}
    )
    return answers, assess_suitability(answers, QUESTIONNAIRE)


def pending_index() -> int:
    return next(
        i
        for i in range(len(CLIENTS))
        if case(i)[1].status is AssessmentStatus.PENDING_CLARIFICATION
    )


def complete_index() -> int:
    return next(i for i in range(len(CLIENTS)) if case(i)[1].status is AssessmentStatus.COMPLETE)


def record(index: int) -> AuditEntry:
    answers, assessment = case(index)
    with tempfile.TemporaryDirectory() as folder:
        return append_entry(
            assessment,
            answers,
            CLIENTS[index].id,
            KEY,
            Path(folder) / "audit.jsonl",
            Path(folder) / "audit.anchor.json",
            now=MOMENT,
        )


def report(index: int, lang: Language, entry: AuditEntry | None = None, **overrides) -> bytes:
    answers, assessment = case(index)
    params = {
        "answers": answers,
        "assessment": assessment,
        "questionnaire": QUESTIONNAIRE,
        "products": PRODUCTS,
        "fit_rules": RULES,
        "client_id": CLIENTS[index].id,
        "lang": lang,
        "client_label": CLIENTS[index].label.get(lang),
        "audit_entry": entry,
        "generated_at": MOMENT,
    }
    params.update(overrides)
    return suitability_report(**params)


def text_of(data: bytes) -> str:
    """The text of every page, with whitespace collapsed so wrapped lines compare."""
    raw = " ".join(page.extract_text() for page in PdfReader(BytesIO(data)).pages)
    return " ".join(raw.split())


# --- Report ---------------------------------------------------------------------------------


@pytest.mark.parametrize("lang", list(Language))
@pytest.mark.parametrize("index", range(len(CLIENTS)))
def test_report_contains_identification_profile_and_products(index: int, lang: Language):
    _, assessment = case(index)
    text = text_of(report(index, lang))
    assert translate("report.title", lang) in text
    assert str(CLIENTS[index].id) in text
    assert profile_label(assessment.profile, lang) in text
    assert translate(f"suitability.status.{assessment.status.value}", lang) in text
    assert translate("report.audit_not_recorded", lang) in text
    assert translate("report.scope", lang) in text
    assert translate("disclaimer", lang) in text
    for product in PRODUCTS:
        assert product.isin in text


@pytest.mark.parametrize("lang", list(Language))
def test_report_with_audit_entry_prints_its_signatures(lang: Language):
    index = complete_index()
    entry = record(index)
    text = text_of(report(index, lang, entry))
    assert entry.hash in text.replace(" ", "")
    assert entry.answers_hmac in text.replace(" ", "")
    assert translate("report.footer_audit", lang, seq=entry.seq, hash=entry.hash[:16]) in text
    assert translate("report.audit_not_recorded", lang) not in text


def test_report_lists_answers_in_the_chosen_language():
    index = complete_index()
    answers, _ = case(index)
    text = text_of(report(index, Language.EN))
    for _, question, answer in answer_rows(answers, QUESTIONNAIRE, Language.EN)[:3]:
        assert question in text
        assert answer in text


def test_pending_report_lists_inconsistencies_and_does_not_repeat_fit_pend():
    index = pending_index()
    _, assessment = case(index)
    text = text_of(report(index, Language.ES))
    assert translate("report.reasons_pending", Language.ES) in text
    for rule_id, _ in inconsistency_items(assessment, QUESTIONNAIRE, Language.ES):
        assert rule_id in text
    # FIT-PEND appears in the summary table, not once more per product in the reasons.
    assert text.count(RuleId.PENDING.value) <= len(PRODUCTS) + 1


def test_report_rejects_answers_for_another_questionnaire():
    index = complete_index()
    answers, _ = case(index)
    stale = answers.model_copy(update={"questionnaire_version": "0"})
    with pytest.raises(ReportError):
        report(index, Language.ES, answers=stale)


def test_report_rejects_an_audit_entry_of_another_client():
    index = complete_index()
    entry = record(index)
    with pytest.raises(ReportError):
        report(index, Language.ES, entry, client_id=uuid4())


def test_report_without_label_uses_the_pseudonym_text():
    text = text_of(report(complete_index(), Language.EN, client_label=None))
    assert translate("report.unnamed_client", Language.EN) in text


# --- Presentation helpers -------------------------------------------------------------------


@pytest.mark.parametrize("lang", list(Language))
def test_dimension_rows_cover_the_four_dimensions(lang: Language):
    _, assessment = case(complete_index())
    rows = dimension_rows(assessment.profile, lang)
    names = [row[0] for row in rows]
    for dimension in ("tolerance", "capacity", "horizon", "knowledge"):
        assert translate(f"suitability.dimension.{dimension}", lang) in names


def test_profile_rule_notes_cite_rule_ids():
    _, assessment = case(complete_index())
    ids = [
        rule_id for rule_id, _ in profile_rule_notes(assessment.profile, QUESTIONNAIRE, Language.ES)
    ]
    assert ids == ["PRF-01", "KNW-01"]


def test_sustainability_items_are_never_empty():
    for index in range(len(CLIENTS)):
        _, assessment = case(index)
        assert sustainability_items(assessment.profile, Language.EN)


def test_inconsistency_items_empty_when_complete():
    _, assessment = case(complete_index())
    assert inconsistency_items(assessment, QUESTIONNAIRE, Language.ES) == []


def test_assess_products_sorted_by_outcome():
    _, assessment = case(complete_index())
    results = assess_products(assessment, PRODUCTS, RULES)
    assert len(results) == len(PRODUCTS)
    positions = [OUTCOME_ORDER.index(fit.outcome) for _, fit in results]
    assert positions == sorted(positions)


@pytest.mark.parametrize("lang", list(Language))
def test_outcome_text_comes_from_the_catalogue(lang: Language):
    for outcome in FitOutcome:
        short = outcome_text(outcome, lang, short=True)
        assert short == translate(f"suitability.fit.outcome_short.{outcome.value}", lang)
        assert len(short) <= len(outcome_text(outcome, lang))
        assert outcome_text(outcome, lang) == translate(
            f"suitability.fit.outcome.{outcome.value}", lang
        )
