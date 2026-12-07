"""Suitability page: questionnaire by steps, profile, product fit, audit record and report."""

import streamlit as st

import loaders
import state
from asesor_core.common.i18n import format_years
from asesor_core.suitability.audit import AuditError, append_entry, load_audit_key
from asesor_core.suitability.fit import FitAssessment, FitOutcome, fit_message
from asesor_core.suitability.presentation import (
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
    AnswersError,
    AssessmentStatus,
    RiskProfile,
    SuitabilityAssessment,
    assess_suitability,
)
from asesor_core.suitability.questionnaire import Block, Question
from asesor_core.suitability.report import suitability_report
from state import t

OUTCOME_ICONS = {
    FitOutcome.SUITABLE: "✅",
    FitOutcome.SUITABLE_IF_PREFERENCES_ADAPTED: "🟡",
    FitOutcome.NOT_SUITABLE: "❌",
    FitOutcome.PENDING_CLARIFICATION: "⏸️",
}

TABLE_ROW_PX = 35  # row height of st.dataframe

lang = state.get_language()
questionnaire = loaders.questionnaire()


def option_text(question: Question, option_id: str) -> str:
    return question.option(option_id).text.get(lang)


def bullet_list(items: list[tuple[str, str]]) -> str:
    return "\n".join(f"- **{label}** · {text}" if label else f"- {text}" for label, text in items)


def show_block(step: int) -> None:
    blocks = questionnaire.blocks
    block: Block = blocks[step]
    st.progress(
        step / len(blocks),
        text=t(
            "suitability.page.step",
            step=step + 1,
            total=len(blocks),
            block=block.title.get(lang),
        ),
    )
    choices = state.get_choices()
    for question in block.questions:
        if not question.is_applicable(choices):
            continue
        options = [option.id for option in question.options]
        current = choices.get(question.id)
        st.radio(
            label=question.text.get(lang),
            options=options,
            index=options.index(current) if current in options else None,
            format_func=lambda option_id, q=question: option_text(q, option_id),
            key=state.answer_widget_key(question.id),
            on_change=state.store_answer,
            args=(question.id,),
        )

    missing = block.unanswered(choices)
    is_last = step == len(blocks) - 1
    back, forward, _ = st.columns([1, 1, 4])
    back.button(
        t("suitability.page.previous"),
        disabled=step == 0,
        on_click=state.set_step,
        args=(step - 1,),
        width="stretch",
    )
    forward.button(
        t("suitability.page.see_result" if is_last else "suitability.page.next"),
        type="primary",
        disabled=bool(missing),
        on_click=state.set_step,
        args=(step + 1,),
        width="stretch",
    )
    if missing:
        st.caption(t("suitability.page.answer_all", count=len(missing)))


def show_status(assessment: SuitabilityAssessment) -> None:
    if assessment.status is AssessmentStatus.COMPLETE:
        st.success(t("suitability.status.complete"))
        return
    st.warning(
        "\n\n".join(
            (
                t("suitability.status.pending_clarification"),
                t("suitability.result.clarify_help"),
                bullet_list(inconsistency_items(assessment, questionnaire, lang)),
            )
        ),
        icon="⚠️",
    )


def show_profile(profile: RiskProfile) -> None:
    st.subheader(t("suitability.result.title"))
    st.metric(t("suitability.result.profile"), profile_label(profile, lang))
    # A markdown table wraps long cells instead of cutting them, unlike st.dataframe.
    headings = [t(f"suitability.result.column.{c}") for c in ("dimension", "level", "effect")]
    lines = [" | ".join(headings), " | ".join("---" for _ in headings)]
    lines += [" | ".join(row) for row in dimension_rows(profile, lang)]
    st.markdown("\n".join(f"| {line} |" for line in lines))
    st.markdown(bullet_list(profile_rule_notes(profile, questionnaire, lang)))
    st.markdown(f"**{t('suitability.result.sustainability_title')}**")
    st.markdown(bullet_list([("", item) for item in sustainability_items(profile, lang)]))


def outcome_label(outcome: FitOutcome) -> str:
    return f"{OUTCOME_ICONS[outcome]} {outcome_text(outcome, lang, short=True)}"


def show_product(product: Product, fit: FitAssessment) -> None:
    rules = loaders.fit_rules()
    with st.expander(f"{product.name.get(lang)} — {outcome_label(fit.outcome)}"):
        st.markdown(f"**{outcome_text(fit.outcome, lang)}**")
        st.caption(
            t(
                "suitability.fit.details",
                isin=product.isin,
                type=t(f"suitability.product_type.{product.product_type.value}"),
                sri=product.sri,
                period=format_years(product.recommended_holding_years, lang),
                sfdr=t("suitability.sfdr_article", article=int(product.sfdr_article)),
            )
            + (f" · {t('suitability.fit.complex')}" if product.complex else "")
        )
        if fit.failed_checks:
            st.markdown(
                bullet_list(
                    [(c.rule_id.value, fit_message(c, rules, lang)) for c in fit.failed_checks]
                )
            )
        st.dataframe(
            [
                {
                    t("suitability.fit.column.stage"): t(f"suitability.fit.stage.{c.stage.value}"),
                    t("suitability.fit.column.rule"): c.rule_id.value,
                    t("suitability.fit.column.result"): t(
                        "suitability.fit.passed" if c.passed else "suitability.fit.failed"
                    ),
                }
                for c in fit.checks
            ],
            hide_index=True,
            width="stretch",
            height=TABLE_ROW_PX * (len(fit.checks) + 1) + 3,  # every row, no scrolling
        )


def show_fit(assessment: SuitabilityAssessment) -> None:
    st.subheader(t("suitability.fit.title"))
    st.caption(t("suitability.fit.intro"))
    results = assess_products(assessment, loaders.products(), loaders.fit_rules())
    st.dataframe(
        [
            {
                t("suitability.fit.column.product"): product.name.get(lang),
                t("suitability.fit.column.isin"): product.isin,
                t("suitability.fit.column.outcome"): outcome_label(fit.outcome),
                t("suitability.fit.column.failed_rules"): ", ".join(
                    check.rule_id.value for check in fit.failed_checks
                ),
            }
            for product, fit in results
        ],
        hide_index=True,
        width="stretch",
        height=TABLE_ROW_PX * (len(results) + 1) + 3,
    )
    for product, fit in results:
        show_product(product, fit)


def show_record(assessment: SuitabilityAssessment, answers: Answers) -> None:
    st.subheader(t("suitability.record.title"))
    st.caption(t("suitability.record.help"))
    entry = state.get_audit_entry()
    if entry is not None:
        st.success(t("suitability.record.saved", seq=entry.seq, hash=entry.hash[:16]))
        return
    client_id = state.get_client_id()
    if client_id is None or not st.button(t("suitability.record.button"), type="primary"):
        return
    try:
        key = load_audit_key()
    except AuditError:
        st.error(t("audit.key_missing"))
        return
    try:
        state.set_audit_entry(append_entry(assessment, answers, client_id, key))
    except AuditError:
        st.error(t("audit.write_refused"))
        return
    st.rerun()


def show_report(assessment: SuitabilityAssessment, answers: Answers) -> None:
    client_id = state.get_client_id()
    if client_id is None:
        return
    entry = state.get_audit_entry()
    client = loaders.example_client(client_id)
    if entry is None:
        st.caption(t("report.download_help"))
    data = suitability_report(
        answers=answers,
        assessment=assessment,
        questionnaire=questionnaire,
        products=loaders.products(),
        fit_rules=loaders.fit_rules(),
        client_id=client_id,
        lang=lang,
        client_label=client.label.get(lang) if client else None,
        audit_entry=entry,
    )
    suffix = f"-{entry.seq}" if entry else ""
    st.download_button(
        t("report.download"),
        data=data,
        file_name=f"suitability-report-{str(client_id)[:8]}{suffix}-{lang.value}.pdf",
        mime="application/pdf",
        on_click="ignore",
        icon="📄",
    )


def show_result() -> None:
    st.progress(1.0, text=t("suitability.page.done"))
    answers = Answers(questionnaire_version=questionnaire.version, choices=state.get_choices())
    try:
        assessment = assess_suitability(answers, questionnaire)
    except AnswersError:
        st.error(t("suitability.page.incomplete"))
        st.button(t("suitability.page.edit"), on_click=state.set_step, args=(0,))
        return
    state.set_assessment(assessment)

    st.button(t("suitability.page.edit"), on_click=state.set_step, args=(0,))
    show_status(assessment)
    show_profile(assessment.profile)
    st.divider()
    show_fit(assessment)
    st.divider()
    show_record(assessment, answers)
    show_report(assessment, answers)


st.title(t("nav.suitability"))
client = loaders.example_client(state.get_client_id())
if client is None:
    st.caption(t("client.new_help"))
else:
    with st.expander(client.label.get(lang)):
        st.write(client.story.get(lang))

if state.get_step() < len(questionnaire.blocks):
    show_block(state.get_step())
else:
    show_result()
