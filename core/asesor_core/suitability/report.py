"""Suitability report in PDF: the profile, the answers, the product fit and the audit entry.

Every text comes from the locale catalogues or the bilingual YAML files, in the language
chosen in the app. The report is built from the same results the app shows; it adds no
logic of its own.
"""

from collections.abc import Sequence
from datetime import UTC, datetime
from itertools import groupby
from operator import itemgetter
from uuid import UUID

from asesor_core.common.i18n import Language, translate
from asesor_core.common.pdf import ReportPDF, format_datetime
from asesor_core.suitability.audit import AuditEntry
from asesor_core.suitability.fit import FitRules, RuleId, fit_message
from asesor_core.suitability.presentation import (
    answer_rows,
    assess_products,
    dimension_rows,
    inconsistency_items,
    outcome_text,
    profile_label,
    profile_rule_notes,
    sustainability_items,
)
from asesor_core.suitability.products import Product
from asesor_core.suitability.profile import (
    Answers,
    AssessmentStatus,
    SuitabilityAssessment,
)
from asesor_core.suitability.questionnaire import Questionnaire


class ReportError(ValueError):
    """The inputs of the report do not belong together."""


def suitability_report(
    *,
    answers: Answers,
    assessment: SuitabilityAssessment,
    questionnaire: Questionnaire,
    products: Sequence[Product],
    fit_rules: FitRules,
    client_id: UUID,
    lang: Language,
    client_label: str | None = None,
    audit_entry: AuditEntry | None = None,
    generated_at: datetime | None = None,
) -> bytes:
    """The suitability report as PDF bytes.

    `audit_entry`, if given, must be the entry recorded for this client and this
    assessment; its signature is printed so the report can be checked against the log.
    """
    if answers.questionnaire_version != questionnaire.version:
        raise ReportError("The answers are for another questionnaire version")
    if audit_entry is not None and (
        audit_entry.client_id != client_id or audit_entry.profile != assessment.profile
    ):
        raise ReportError("The audit entry belongs to another client or assessment")

    def tr(key: str, **params: object) -> str:
        return translate(key, lang, **params)

    generated_at = generated_at or datetime.now(UTC)
    note = tr("report.footer", version=questionnaire.version, rules=fit_rules.version)
    if audit_entry is not None:
        note += " · " + tr("report.footer_audit", seq=audit_entry.seq, hash=audit_entry.hash[:16])
    pdf = ReportPDF(tr("report.title"), lang, footer_note=note, generated_at=generated_at)

    # --- Identification ---------------------------------------------------------------------
    pdf.title_block(tr("report.title"), client_label or tr("report.unnamed_client"))
    pdf.key_values(
        [
            (tr("report.pseudonym"), str(client_id)),
            (tr("report.generated"), format_datetime(generated_at, lang)),
            (tr("report.questionnaire_version"), questionnaire.version),
            (tr("report.rules_version"), fit_rules.version),
        ]
    )
    pdf.paragraph(tr("report.scope"), muted=True)

    # --- Status and inconsistencies ---------------------------------------------------------
    pdf.heading(tr("report.status_title"))
    pdf.notice(tr(f"suitability.status.{assessment.status.value}"))
    if assessment.status is AssessmentStatus.PENDING_CLARIFICATION:
        pdf.paragraph(tr("suitability.result.clarify_help"))
        pdf.bullets(inconsistency_items(assessment, questionnaire, lang))

    # --- Profile ----------------------------------------------------------------------------
    profile = assessment.profile
    pdf.heading(tr("suitability.result.title"))
    pdf.key_values([(tr("suitability.result.profile"), profile_label(profile, lang))])
    pdf.data_table(
        [
            tr("suitability.result.column.dimension"),
            tr("suitability.result.column.level"),
            tr("suitability.result.column.effect"),
        ],
        dimension_rows(profile, lang),
        col_widths=(55, 30, 89),
    )
    pdf.bullets(profile_rule_notes(profile, questionnaire, lang))
    pdf.subheading(tr("suitability.result.sustainability_title"))
    pdf.bullets([("", item) for item in sustainability_items(profile, lang)])

    # --- Product fit ------------------------------------------------------------------------
    results = assess_products(assessment, products, fit_rules)
    pdf.heading(tr("suitability.fit.title"))
    pdf.paragraph(tr("report.illustrative"), muted=True)
    pdf.data_table(
        [
            tr("suitability.fit.column.product"),
            tr("suitability.fit.column.isin"),
            tr("suitability.fit.column.outcome"),
            tr("suitability.fit.column.failed_rules"),
        ],
        [
            (
                product.name.get(lang),
                product.isin,
                outcome_text(fit.outcome, lang, short=True),
                ", ".join(check.rule_id.value for check in fit.failed_checks) or "—",
            )
            for product, fit in results
        ],
        col_widths=(58, 28, 50, 38),
    )
    pdf.subheading(tr("report.reasons_title"))
    if assessment.status is AssessmentStatus.PENDING_CLARIFICATION:
        pdf.paragraph(tr("report.reasons_pending"), muted=True)
    for product, fit in results:
        # FIT-PEND is the same for every product and is explained in the status section.
        failed = [c for c in fit.failed_checks if c.rule_id is not RuleId.PENDING]
        if not failed:
            continue
        pdf.paragraph(
            f"{product.name.get(lang)} ({product.isin}) — "
            f"{outcome_text(fit.outcome, lang, short=True)}",
            bold=True,
        )
        pdf.bullets([(c.rule_id.value, fit_message(c, fit_rules, lang)) for c in failed])

    # --- Answers ----------------------------------------------------------------------------
    pdf.heading(tr("report.answers_title"))
    for block, rows in groupby(answer_rows(answers, questionnaire, lang), key=itemgetter(0)):
        pdf.subheading(block)
        pdf.data_table(
            [tr("report.column.question"), tr("report.column.answer")],
            [(question, answer) for _, question, answer in rows],
            col_widths=(110, 64),
        )

    # --- Audit ------------------------------------------------------------------------------
    pdf.heading(tr("report.audit_title"))
    if audit_entry is None:
        pdf.notice(tr("report.audit_not_recorded"))
    else:
        recorded_at = datetime.fromisoformat(audit_entry.timestamp)
        pdf.key_values(
            [
                (tr("report.audit_seq"), str(audit_entry.seq)),
                (tr("report.audit_date"), format_datetime(recorded_at, lang)),
                (tr("report.audit_hash"), audit_entry.hash),
                (tr("report.audit_answers_hmac"), audit_entry.answers_hmac),
            ],
            key_width=42,
        )
        pdf.paragraph(tr("report.audit_help"), muted=True)

    return pdf.render()
