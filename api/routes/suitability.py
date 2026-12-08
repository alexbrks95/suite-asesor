"""Suitability: the questionnaire, the risk profile, the fit of a product and the record of
an assessment in the audit log."""

from typing import Annotated

from fastapi import APIRouter, Body, Depends, status

from api import deps, examples
from api.problems import ProblemError, ProblemType, problem_responses
from api.routes.common import DEFAULT_LANG, Lang, assess, disclaimer
from api.schemas import (
    AssessmentRecordResponse,
    AssessmentRequest,
    BlockView,
    FitReason,
    FitRequest,
    FitResponse,
    InconsistencyView,
    OptionView,
    ProfileResponse,
    QuestionnaireResponse,
    QuestionView,
)
from asesor_core.common.i18n import translate
from asesor_core.portfolio.data import LocalFundDataProvider
from asesor_core.suitability.audit import AuditError, append_entry, load_audit_key
from asesor_core.suitability.fit import FitRules, assess_fit, fit_message
from asesor_core.suitability.presentation import (
    inconsistency_items,
    outcome_text,
    profile_label,
)
from asesor_core.suitability.products import Product, UnknownProductError, find_product
from asesor_core.suitability.profile import Answers
from asesor_core.suitability.questionnaire import Questionnaire

router = APIRouter(prefix="/suitability", tags=["suitability"])

QuestionnaireDep = Annotated[Questionnaire, Depends(deps.questionnaire)]
FitRulesDep = Annotated[FitRules, Depends(deps.fit_rules)]
ProductsDep = Annotated[tuple[Product, ...], Depends(deps.products)]
FundsDep = Annotated[LocalFundDataProvider, Depends(deps.fund_provider)]
AuditDep = Annotated[deps.AuditSettings, Depends(deps.audit_settings)]


@router.get(
    "/questionnaire",
    response_model=QuestionnaireResponse,
    summary="The questionnaire in force",
)
def get_questionnaire(
    questionnaire: QuestionnaireDep, lang: Lang = DEFAULT_LANG
) -> QuestionnaireResponse:
    """The suitability questionnaire in force, with its version and its texts in `lang`.

    A question with `only_if` is asked only when the answer to another question is one of
    the options listed; otherwise it is left unanswered.
    """
    return QuestionnaireResponse(
        disclaimer=disclaimer(lang),
        versions={"questionnaire": questionnaire.version},
        version=questionnaire.version,
        blocks=[
            BlockView(
                id=block.id,
                title=block.title.get(lang),
                questions=[
                    QuestionView(
                        id=question.id,
                        dimension=question.dimension,
                        text=question.text.get(lang),
                        field=question.field,
                        only_if=question.only_if,
                        options=[
                            OptionView(id=option.id, text=option.text.get(lang))
                            for option in question.options
                        ],
                    )
                    for question in block.questions
                ],
            )
            for block in questionnaire.blocks
        ],
    )


@router.post(
    "/profile",
    response_model=ProfileResponse,
    summary="Risk profile from the answers",
    responses=problem_responses(409, 422),
)
def post_profile(
    answers: Annotated[Answers, Body(openapi_examples=examples.ANSWERS)],
    questionnaire: QuestionnaireDep,
    lang: Lang = DEFAULT_LANG,
) -> ProfileResponse:
    """The risk profile and the contradictions found in the answers.

    The profile is the lowest of risk tolerance, ability to bear losses and time horizon.
    Any contradiction leaves the assessment pending clarification.
    """
    assessment = assess(answers, questionnaire, loc=("body",))
    return ProfileResponse(
        disclaimer=disclaimer(lang),
        versions={"questionnaire": questionnaire.version},
        assessment=assessment,
        profile_label=profile_label(assessment.profile, lang),
        status_text=translate(f"suitability.status.{assessment.status.value}", lang),
        inconsistencies=[
            InconsistencyView(rule_id=rule_id, questions=item.questions, message=message)
            for item, (rule_id, message) in zip(
                assessment.inconsistencies,
                inconsistency_items(assessment, questionnaire, lang),
                strict=True,
            )
        ],
    )


@router.post(
    "/fit",
    response_model=FitResponse,
    summary="Fit of a product with the client",
    responses=problem_responses(409, 422),
)
def post_fit(
    request: Annotated[FitRequest, Body(openapi_examples=examples.FIT)],
    questionnaire: QuestionnaireDep,
    rules: FitRulesDep,
    products: ProductsDep,
    funds: FundsDep,
    lang: Lang = DEFAULT_LANG,
) -> FitResponse:
    """Whether a product fits the client: its target market, the firm's policy and the
    client's sustainability preferences, with the rule behind every check.

    The product is an example product or fund (`isin`) or one sent in full (`product`).
    """
    assessment = assess(request.answers, questionnaire)
    product = request.product
    if product is None:
        assert request.isin is not None  # checked by FitRequest
        try:
            product = find_product(request.isin, products, funds.list_funds())
        except UnknownProductError:
            raise ProblemError(ProblemType.UNKNOWN_PRODUCT, isin=request.isin) from None
    fit = assess_fit(assessment, product, rules, request.client_type)
    return FitResponse(
        disclaimer=disclaimer(lang),
        versions={"questionnaire": questionnaire.version, "product_fit": rules.version},
        fit=fit,
        product_name=product.name.get(lang),
        outcome_text=outcome_text(fit.outcome, lang),
        reasons=[
            FitReason(
                rule_id=check.rule_id,
                stage=check.stage,
                message=fit_message(check, rules, lang),
            )
            for check in fit.failed_checks
        ],
    )


@router.post(
    "/assessments",
    response_model=AssessmentRecordResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Record an assessment in the audit log",
    responses=problem_responses(409, 422, 503),
)
def post_assessment(
    request: Annotated[AssessmentRequest, Body(openapi_examples=examples.ASSESSMENT)],
    questionnaire: QuestionnaireDep,
    audit: AuditDep,
    lang: Lang = DEFAULT_LANG,
) -> AssessmentRecordResponse:
    """Assess the answers and append the result to the tamper-evident audit log.

    The answers themselves are not stored, only their HMAC. The response gives the hash
    of the new entry, which links it to the previous one.
    """
    assessment = assess(request.answers, questionnaire)
    try:
        key = load_audit_key()
    except AuditError:
        raise ProblemError(ProblemType.AUDIT_UNAVAILABLE) from None
    try:
        entry = append_entry(
            assessment,
            request.answers,
            request.client_id,
            key,
            log_path=audit.log_path,
            anchor_path=audit.anchor_path,
        )
    except AuditError:
        raise ProblemError(ProblemType.AUDIT_CONFLICT) from None
    return AssessmentRecordResponse(
        disclaimer=disclaimer(lang),
        versions={"questionnaire": questionnaire.version},
        hash=entry.hash,
        entry=entry,
        assessment=assessment,
        status_text=translate(f"suitability.status.{assessment.status.value}", lang),
    )
