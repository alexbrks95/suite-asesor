"""User-facing explanation of a suitability assessment, shared by the app and the PDF.

These functions only turn results into translated text (rule ids, labels, messages from
the catalogues and the YAML files). They take no decisions: the logic stays in
`profile.py` and `fit.py`.
"""

from collections.abc import Sequence

from asesor_core.common.i18n import Language, translate, translate_plural
from asesor_core.suitability.audit import VerificationProblem, VerificationResult
from asesor_core.suitability.fit import FitAssessment, FitOutcome, FitRules, assess_fit
from asesor_core.suitability.products import Product
from asesor_core.suitability.profile import Answers, RiskProfile, SuitabilityAssessment
from asesor_core.suitability.questionnaire import Dimension, Questionnaire

OUTCOME_ORDER = tuple(FitOutcome)


def profile_level_label(level: int, lang: Language) -> str:
    """For example "1 · Conservador"."""
    name = translate(f"suitability.profile_level.{level}", lang)
    return translate("suitability.result.profile_value", lang, level=level, name=name)


def profile_label(profile: RiskProfile, lang: Language) -> str:
    """For example "1 · Conservador"."""
    return profile_level_label(profile.level, lang)


def dimension_rows(profile: RiskProfile, lang: Language) -> list[tuple[str, str, str]]:
    """(dimension, level, effect on the final profile) for each scored dimension."""
    levels = {
        Dimension.TOLERANCE: profile.tolerance_level,
        Dimension.CAPACITY: profile.capacity_level,
        Dimension.HORIZON: profile.horizon_level,
    }
    rows = []
    for dimension, level in levels.items():
        effect = "limits" if dimension in profile.limiting_dimensions else "none"
        rows.append(
            (
                translate(f"suitability.dimension.{dimension.value}", lang),
                translate("suitability.result.level_of", lang, level=level),
                translate(f"suitability.result.effect.{effect}", lang),
            )
        )
    rows.append(
        (
            translate("suitability.dimension.knowledge", lang),
            translate(f"suitability.knowledge_level.{profile.knowledge_level}", lang),
            translate("suitability.result.effect.knowledge", lang),
        )
    )
    return rows


def profile_rule_notes(
    profile: RiskProfile, questionnaire: Questionnaire, lang: Language
) -> list[tuple[str, str]]:
    """(rule id, explanation) for the final profile (PRF-01) and complex products (KNW-01)."""
    final_rule = questionnaire.profile_rules.final_profile
    complex_rule = questionnaire.profile_rules.complex_products
    limiting = ", ".join(
        translate(f"suitability.dimension.{d.value}", lang).lower()
        for d in profile.limiting_dimensions
    )
    complex_key = "complex_allowed" if profile.complex_products_allowed else "complex_not_allowed"
    return [
        (
            final_rule.id,
            f"{final_rule.description.get(lang)} "
            + translate("suitability.result.limited_by", lang, dimensions=limiting),
        ),
        (complex_rule.id, translate(f"suitability.result.{complex_key}", lang)),
    ]


def sustainability_items(profile: RiskProfile, lang: Language) -> list[str]:
    """The client's sustainability preferences, one sentence each."""
    preferences = profile.sustainability
    if not preferences.has_preferences:
        return [translate("suitability.result.sustainability_neutral", lang)]
    items = []
    if preferences.min_taxonomy_pct:
        pct = preferences.min_taxonomy_pct
        items.append(translate("suitability.result.min_taxonomy", lang, pct=pct))
    if preferences.min_sustainable_pct:
        pct = preferences.min_sustainable_pct
        items.append(translate("suitability.result.min_sustainable", lang, pct=pct))
    if preferences.pai_environment:
        items.append(translate("suitability.result.pai_environment", lang))
    if preferences.pai_social:
        items.append(translate("suitability.result.pai_social", lang))
    return items or [translate("suitability.result.sustainability_no_minimum", lang)]


def inconsistency_items(
    assessment: SuitabilityAssessment, questionnaire: Questionnaire, lang: Language
) -> list[tuple[str, str]]:
    """(rule id, message) for each inconsistency found."""
    return [
        (item.rule_id, questionnaire.inconsistency_rule(item.rule_id).message.get(lang))
        for item in assessment.inconsistencies
    ]


def answer_rows(
    answers: Answers, questionnaire: Questionnaire, lang: Language
) -> list[tuple[str, str, str]]:
    """(block, question, chosen answer) for every applicable question that was answered."""
    rows = []
    for block in questionnaire.blocks:
        for question in block.questions:
            choice = answers.choices.get(question.id)
            if choice is None or not question.is_applicable(answers.choices):
                continue
            rows.append(
                (
                    block.title.get(lang),
                    question.text.get(lang),
                    question.option(choice).text.get(lang),
                )
            )
    return rows


def assess_products(
    assessment: SuitabilityAssessment, products: Sequence[Product], rules: FitRules
) -> list[tuple[Product, FitAssessment]]:
    """Fit of every product, the suitable ones first."""
    results = [(product, assess_fit(assessment, product, rules)) for product in products]
    return sorted(results, key=lambda pair: OUTCOME_ORDER.index(pair[1].outcome))


def verification_summary(result: VerificationResult, lang: Language) -> str:
    """The outcome of verifying the audit log, in one sentence."""
    if result.is_valid:
        return translate_plural("audit.valid", result.entries, lang)
    return translate_plural("audit.invalid", len(result.problems), lang)


def verification_problem_text(problem: VerificationProblem, lang: Language) -> str:
    """One problem found when verifying the audit log, in words."""
    return translate(
        f"audit.problem.{problem.kind.value}",
        lang,
        seq=problem.seq if problem.seq is not None else "—",
        line=problem.line if problem.line is not None else "—",
    )


def outcome_text(outcome: FitOutcome, lang: Language, short: bool = False) -> str:
    """The outcome in words; `short` for tables and headings, where it repeats per product."""
    group = "outcome_short" if short else "outcome"
    return translate(f"suitability.fit.{group}.{outcome.value}", lang)
