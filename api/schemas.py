"""Request and response models of the API.

The results are the `asesor_core` models themselves (`SuitabilityAssessment`,
`FitAssessment`, `PortfolioAnalysis`…), so the API returns exactly what the engine
computes, with rule ids and parameters. Next to them, each response adds the same results
in words, in the language requested with `lang`, and every response carries the
`disclaimer` and the `versions` of the configuration files it used.

Amounts in euros are `Decimal` and are serialised as decimal strings, never as floats.
"""

from decimal import Decimal
from typing import Self
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, model_validator

from asesor_core.common.isin import Isin
from asesor_core.portfolio.analysis import PortfolioAnalysis
from asesor_core.portfolio.fit import PortfolioFit
from asesor_core.portfolio.model import Portfolio
from asesor_core.portfolio.rules import PortfolioRuleId
from asesor_core.suitability.audit import AuditEntry, ProblemKind
from asesor_core.suitability.fit import FitAssessment, FitStage, RuleId
from asesor_core.suitability.products import ClientType, Product
from asesor_core.suitability.profile import Answers, SuitabilityAssessment
from asesor_core.suitability.questionnaire import Condition, Dimension, SustainabilityField

DEFAULT_TOTAL_VALUE = Decimal(100_000)


class _Request(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ApiResponse(BaseModel):
    disclaimer: str = Field(description="The legal notice, in the language requested")
    versions: dict[str, str] = Field(description="Version of each configuration file used, by name")


# --- Questionnaire ----------------------------------------------------------------------------


class OptionView(BaseModel):
    id: str
    text: str


class QuestionView(BaseModel):
    id: str
    dimension: Dimension
    text: str
    field: SustainabilityField | None = Field(
        default=None, description="The sustainability preference it sets, if any"
    )
    only_if: Condition | None = Field(
        default=None, description="Asked only when another answer is one of these options"
    )
    options: list[OptionView]


class BlockView(BaseModel):
    id: str
    title: str
    questions: list[QuestionView]


class QuestionnaireResponse(ApiResponse):
    version: str = Field(description="Send it back with the answers")
    blocks: list[BlockView]


# --- Profile and fit --------------------------------------------------------------------------


class InconsistencyView(BaseModel):
    rule_id: str
    questions: tuple[str, ...]
    message: str


class ProfileResponse(ApiResponse):
    assessment: SuitabilityAssessment
    profile_label: str = Field(description='For example "1 · Conservador"')
    status_text: str
    inconsistencies: list[InconsistencyView]


class FitRequest(_Request):
    answers: Answers
    isin: Isin | None = Field(
        default=None, description="An example product or fund; or send `product` instead"
    )
    product: Product | None = Field(
        default=None, description="A product with its target market, with a fictitious ISIN"
    )
    client_type: ClientType = ClientType.RETAIL

    @model_validator(mode="after")
    def _one_product(self) -> Self:
        if (self.isin is None) == (self.product is None):
            raise ValueError("Send either `isin` or `product`")
        return self


class FitReason(BaseModel):
    rule_id: RuleId
    stage: FitStage
    message: str


class FitResponse(ApiResponse):
    fit: FitAssessment
    product_name: str
    outcome_text: str
    reasons: list[FitReason] = Field(description="Every check that failed, with its rule")


# --- Audit ------------------------------------------------------------------------------------


class AssessmentRequest(_Request):
    client_id: UUID = Field(description="The client's pseudonym, never a real identifier")
    answers: Answers


class AssessmentRecordResponse(ApiResponse):
    hash: str = Field(description="Hash of the new audit entry")
    entry: AuditEntry
    assessment: SuitabilityAssessment
    status_text: str


class VerificationProblemView(BaseModel):
    kind: ProblemKind
    seq: int | None
    line: int | None
    message: str


class VerificationResponse(ApiResponse):
    valid: bool
    entries: int
    summary: str
    problems: list[VerificationProblemView]


# --- Portfolio --------------------------------------------------------------------------------


class PortfolioAnalysisRequest(_Request):
    portfolio: Portfolio | None = Field(
        default=None, description="Tax lots, valued at each fund's latest NAV"
    )
    weights: dict[Isin, Decimal] | None = Field(
        default=None, description="Or weights in % by ISIN, which must add up to 100"
    )
    total_value: Decimal | None = Field(
        default=None,
        gt=0,
        description=f"Euros, only with `weights` ({DEFAULT_TOTAL_VALUE} if not given)",
    )
    answers: Answers | None = Field(
        default=None, description="The client's answers, to check the fit with the profile"
    )
    client_type: ClientType = ClientType.RETAIL

    @model_validator(mode="after")
    def _one_portfolio(self) -> Self:
        if (self.portfolio is None) == (self.weights is None):
            raise ValueError("Send either `portfolio` or `weights`")
        if self.total_value is not None and self.weights is None:
            raise ValueError("`total_value` goes only with `weights`")
        return self


class RuleMessage(BaseModel):
    rule_id: PortfolioRuleId
    message: str


class PortfolioAnalysisResponse(ApiResponse):
    analysis: PortfolioAnalysis
    risk_summary: str
    alerts: list[RuleMessage]
    fit: PortfolioFit | None = Field(default=None, description="Only when `answers` are sent")
    fit_outcome_text: str | None = None
    fit_reasons: list[RuleMessage] = Field(
        default_factory=list, description="The portfolio checks that failed"
    )
