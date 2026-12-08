"""Errors as problem details (RFC 9457), in the language of the request.

Every error the API returns is `application/problem+json` with a `type` that names the
problem, a translated `title` and `detail`, the HTTP `status` and the request path as
`instance`. Like every other response, it carries the `disclaimer`.

Routes raise `ProblemError`; the handlers below also turn request validation errors and
unknown routes into problem details.
"""

from enum import StrEnum
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from starlette.exceptions import HTTPException as StarletteHTTPException

from asesor_core.common.i18n import DEFAULT_LANGUAGE, Language, translate
from asesor_core.common.isin import INVALID_ISIN_ERROR

PROBLEM_MEDIA_TYPE = "application/problem+json"
TYPE_PREFIX = "urn:suite-asesor:problem:"


class ProblemType(StrEnum):
    """Every problem the API can report. Each has a title and a detail in the catalogues."""

    VALIDATION = "validation"
    INVALID_ISIN = "invalid-isin"
    UNKNOWN_FUND = "unknown-fund"
    UNKNOWN_PRODUCT = "unknown-product"
    INVALID_WEIGHTS = "invalid-weights"
    QUESTIONNAIRE_VERSION = "questionnaire-version"
    INVALID_ANSWERS = "invalid-answers"
    UNKNOWN_TAX_YEAR = "unknown-tax-year"
    AUDIT_UNAVAILABLE = "audit-unavailable"
    AUDIT_CONFLICT = "audit-conflict"
    NOT_FOUND = "not-found"
    METHOD_NOT_ALLOWED = "method-not-allowed"
    HTTP_ERROR = "http-error"


_STATUS = {
    ProblemType.VALIDATION: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ProblemType.INVALID_ISIN: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ProblemType.UNKNOWN_FUND: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ProblemType.UNKNOWN_PRODUCT: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ProblemType.INVALID_WEIGHTS: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ProblemType.QUESTIONNAIRE_VERSION: status.HTTP_409_CONFLICT,
    ProblemType.INVALID_ANSWERS: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ProblemType.UNKNOWN_TAX_YEAR: status.HTTP_422_UNPROCESSABLE_CONTENT,
    ProblemType.AUDIT_UNAVAILABLE: status.HTTP_503_SERVICE_UNAVAILABLE,
    ProblemType.AUDIT_CONFLICT: status.HTTP_409_CONFLICT,
    ProblemType.NOT_FOUND: status.HTTP_404_NOT_FOUND,
    ProblemType.METHOD_NOT_ALLOWED: status.HTTP_405_METHOD_NOT_ALLOWED,
    ProblemType.HTTP_ERROR: status.HTTP_400_BAD_REQUEST,  # replaced by the error's own status
}


class ValidationIssue(BaseModel):
    """One field that failed validation (the message is the validator's, in English)."""

    loc: tuple[str | int, ...]
    msg: str
    type: str


class Problem(BaseModel):
    """Problem details object (RFC 9457)."""

    type: str = Field(description="URI that identifies the problem type")
    title: str
    status: int
    detail: str
    instance: str = Field(description="The request path")
    disclaimer: str
    errors: list[ValidationIssue] | None = Field(
        default=None, description="The fields that failed validation, if any"
    )


class ProblemError(Exception):
    """Raised by a route to answer with a problem; `params` fill the translated detail.

    `errors` can say which part of the request is wrong, in the engine's own words.
    `status` replaces the usual status of the problem: 404 for an unknown fund in the path,
    where it is 422 in a request body.
    """

    def __init__(
        self,
        problem: ProblemType,
        errors: list[ValidationIssue] | None = None,
        status: int | None = None,
        **params: Any,
    ) -> None:
        super().__init__(problem.value)
        self.problem = problem
        self.params = params
        self.errors = errors
        self.status = status


def _language(request: Request) -> Language:
    try:
        return Language(request.query_params.get("lang", DEFAULT_LANGUAGE.value))
    except ValueError:
        return DEFAULT_LANGUAGE


def problem_response(
    request: Request,
    problem: ProblemType,
    params: dict[str, Any] | None = None,
    errors: list[ValidationIssue] | None = None,
    status_code: int | None = None,
) -> JSONResponse:
    lang = _language(request)
    body = Problem(
        type=TYPE_PREFIX + problem.value,
        title=translate(f"api.problem.{problem.value}.title", lang),
        status=status_code or _STATUS[problem],
        detail=translate(f"api.problem.{problem.value}.detail", lang, **(params or {})),
        instance=request.url.path,
        disclaimer=translate("disclaimer", lang),
        errors=errors,
    )
    return JSONResponse(
        jsonable_encoder(body, exclude_none=True),
        status_code=body.status,
        media_type=PROBLEM_MEDIA_TYPE,
    )


async def _on_problem(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, ProblemError)
    return problem_response(request, error.problem, error.params, error.errors, error.status)


async def _on_validation(request: Request, error: Exception) -> JSONResponse:
    assert isinstance(error, RequestValidationError)
    issues = [
        ValidationIssue(
            loc=tuple(item.get("loc", ())),
            msg=str(item.get("msg", "")),
            type=str(item.get("type", "")),
        )
        for item in error.errors()
    ]
    problem = (
        ProblemType.INVALID_ISIN
        if any(issue.type == INVALID_ISIN_ERROR for issue in issues)
        else ProblemType.VALIDATION
    )
    return problem_response(request, problem, errors=issues)


async def _on_http_error(request: Request, error: Exception) -> JSONResponse:
    """Unknown path or method; any other HTTP error keeps its own status."""
    assert isinstance(error, StarletteHTTPException)
    if error.status_code == status.HTTP_404_NOT_FOUND:
        return problem_response(request, ProblemType.NOT_FOUND)
    if error.status_code == status.HTTP_405_METHOD_NOT_ALLOWED:
        return problem_response(request, ProblemType.METHOD_NOT_ALLOWED)
    return problem_response(
        request,
        ProblemType.HTTP_ERROR,
        {"status": error.status_code},
        status_code=error.status_code,
    )


def install_problem_handlers(app: FastAPI) -> None:
    app.add_exception_handler(ProblemError, _on_problem)
    app.add_exception_handler(RequestValidationError, _on_validation)
    app.add_exception_handler(StarletteHTTPException, _on_http_error)


def problem_responses(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """OpenAPI documentation of the problem responses a route can give."""
    return {
        code: {
            "model": Problem,
            "description": "Problem details (RFC 9457)",
            "content": {PROBLEM_MEDIA_TYPE: {}},
        }
        for code in statuses
    }
