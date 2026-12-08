"""Audit: integrity check of the log of suitability assessments."""

from typing import Annotated

from fastapi import APIRouter, Depends

from api import deps
from api.problems import ProblemError, ProblemType, problem_responses
from api.routes.common import DEFAULT_LANG, Lang, disclaimer
from api.schemas import VerificationProblemView, VerificationResponse
from asesor_core.common.i18n import translate
from asesor_core.suitability.audit import AuditError, load_audit_key, verify_chain
from asesor_core.suitability.presentation import verification_problem_text

router = APIRouter(prefix="/audit", tags=["audit"])


@router.get(
    "/verification",
    response_model=VerificationResponse,
    summary="Verify the audit log",
    responses=problem_responses(503),
)
def get_verification(
    audit: Annotated[deps.AuditSettings, Depends(deps.audit_settings)],
    lang: Lang = DEFAULT_LANG,
) -> VerificationResponse:
    """Check every entry of the audit log, the links between them and the anchor.

    Each problem names the entry and the line it affects: a modified, missing, reordered
    or duplicated entry, or entries deleted from the end of the log.
    """
    try:
        key = load_audit_key()
    except AuditError:
        raise ProblemError(ProblemType.AUDIT_UNAVAILABLE) from None
    result = verify_chain(log_path=audit.log_path, anchor_path=audit.anchor_path, key=key)
    summary = (
        translate("audit.valid", lang, entries=result.entries)
        if result.is_valid
        else translate("audit.invalid", lang, problems=len(result.problems))
    )
    return VerificationResponse(
        disclaimer=disclaimer(lang),
        versions={},
        valid=result.is_valid,
        entries=result.entries,
        summary=summary,
        problems=[
            VerificationProblemView(
                kind=problem.kind,
                seq=problem.seq,
                line=problem.line,
                message=verification_problem_text(problem, lang),
            )
            for problem in result.problems
        ],
    )
