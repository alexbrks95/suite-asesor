"""Suitability page: questionnaire by steps, profile, product fit and audit record."""

import streamlit as st

import loaders
import state
from asesor_core.suitability.audit import AuditError, append_entry, load_audit_key
from asesor_core.suitability.fit import FitAssessment, FitOutcome, assess_fit, fit_message
from asesor_core.suitability.products import Product
from asesor_core.suitability.profile import (
    Answers,
    AnswersError,
    AssessmentStatus,
    RiskProfile,
    SuitabilityAssessment,
    assess_suitability,
)
from asesor_core.suitability.questionnaire import Block, Dimension, Question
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
    lines = [t("suitability.status.pending_clarification"), t("suitability.result.clarify_help")]
    for inconsistency in assessment.inconsistencies:
        rule = questionnaire.inconsistency_rule(inconsistency.rule_id)
        lines.append(f"- **{rule.id}** · {rule.message.get(lang)}")
    st.warning("\n\n".join(lines), icon="⚠️")


def show_profile(profile: RiskProfile) -> None:
    st.subheader(t("suitability.result.title"))
    st.metric(
        t("suitability.result.profile"),
        t(
            "suitability.result.profile_value",
            level=profile.level,
            name=t(f"suitability.profile_level.{profile.level}"),
        ),
    )
    levels = {
        Dimension.TOLERANCE: t("suitability.result.level_of", level=profile.tolerance_level),
        Dimension.CAPACITY: t("suitability.result.level_of", level=profile.capacity_level),
        Dimension.HORIZON: t("suitability.result.level_of", level=profile.horizon_level),
        Dimension.KNOWLEDGE: t(f"suitability.knowledge_level.{profile.knowledge_level}"),
    }
    st.dataframe(
        [
            {
                t("suitability.result.column.dimension"): t(f"suitability.dimension.{d.value}"),
                t("suitability.result.column.level"): level,
                t("suitability.result.column.effect"): t(
                    "suitability.result.effect.knowledge"
                    if d is Dimension.KNOWLEDGE
                    else "suitability.result.effect.limits"
                    if d in profile.limiting_dimensions
                    else "suitability.result.effect.none"
                ),
            }
            for d, level in levels.items()
        ],
        hide_index=True,
        width="stretch",
    )

    final_rule = questionnaire.profile_rules.final_profile
    limiting = ", ".join(
        t(f"suitability.dimension.{d.value}").lower() for d in profile.limiting_dimensions
    )
    complex_rule = questionnaire.profile_rules.complex_products
    complex_key = (
        "suitability.result.complex_allowed"
        if profile.complex_products_allowed
        else "suitability.result.complex_not_allowed"
    )
    st.markdown(
        "\n".join(
            (
                f"- **{final_rule.id}** · {final_rule.description.get(lang)} "
                + t("suitability.result.limited_by", dimensions=limiting),
                f"- **{complex_rule.id}** · {t(complex_key)}",
            )
        )
    )

    preferences = profile.sustainability
    st.markdown(f"**{t('suitability.result.sustainability_title')}**")
    if not preferences.has_preferences:
        st.markdown(t("suitability.result.sustainability_neutral"))
        return
    items = []
    if preferences.min_taxonomy_pct:
        items.append(t("suitability.result.min_taxonomy", pct=preferences.min_taxonomy_pct))
    if preferences.min_sustainable_pct:
        items.append(t("suitability.result.min_sustainable", pct=preferences.min_sustainable_pct))
    if preferences.pai_environment:
        items.append(t("suitability.result.pai_environment"))
    if preferences.pai_social:
        items.append(t("suitability.result.pai_social"))
    if not items:
        items.append(t("suitability.result.sustainability_no_minimum"))
    st.markdown("\n".join(f"- {item}" for item in items))


def outcome_label(outcome: FitOutcome) -> str:
    return f"{OUTCOME_ICONS[outcome]} {t(f'suitability.fit.outcome.{outcome.value}')}"


def show_product(product: Product, fit: FitAssessment) -> None:
    rules = loaders.fit_rules()
    with st.expander(f"{product.name.get(lang)} — {outcome_label(fit.outcome)}"):
        st.caption(
            t(
                "suitability.fit.details",
                isin=product.isin,
                type=t(f"suitability.product_type.{product.product_type.value}"),
                sri=product.sri,
                years=product.recommended_holding_years,
                sfdr=t("suitability.sfdr_article", article=int(product.sfdr_article)),
            )
            + (f" · {t('suitability.fit.complex')}" if product.complex else "")
        )
        if fit.failed_checks:
            st.markdown(
                "\n".join(
                    f"- **{c.rule_id.value}** · {fit_message(c, rules, lang)}"
                    for c in fit.failed_checks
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
    rules = loaders.fit_rules()
    order = list(FitOutcome)
    results = sorted(
        ((product, assess_fit(assessment, product, rules)) for product in loaders.products()),
        key=lambda pair: order.index(pair[1].outcome),
    )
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
