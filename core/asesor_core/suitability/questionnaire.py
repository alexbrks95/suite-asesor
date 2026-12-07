"""Configurable MiFID II suitability questionnaire.

The questionnaire (questions, scoring bands, profile rules and inconsistency rules) lives in
a versioned YAML file under `config/`. This module defines its models, validates its
internal consistency and loads it. The scoring logic lives in `profile.py`.
"""

from enum import StrEnum
from pathlib import Path
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

from asesor_core.common.config import ConfigError, load_versioned_yaml
from asesor_core.common.i18n import LocalizedText
from asesor_core.common.paths import CONFIG_DIR

QUESTIONNAIRE_PATH = CONFIG_DIR / "suitability_v1.yaml"

PROFILE_LEVELS = range(1, 6)  # 1 conservative … 5 aggressive
KNOWLEDGE_LEVELS = range(1, 4)  # 1 basic … 3 advanced


class Dimension(StrEnum):
    """What a question measures."""

    KNOWLEDGE = "knowledge"
    CAPACITY = "capacity"  # ability to bear losses
    TOLERANCE = "tolerance"  # stated risk tolerance
    HORIZON = "horizon"
    OBJECTIVE = "objective"  # not scored; used by inconsistency rules
    SUSTAINABILITY = "sustainability"  # not scored; sustainability preferences


SCORED_DIMENSIONS = (
    Dimension.KNOWLEDGE,
    Dimension.CAPACITY,
    Dimension.TOLERANCE,
    Dimension.HORIZON,
)


class SustainabilityField(StrEnum):
    """Sustainability preference fields (Delegated Regulation (EU) 2017/565, art. 2(7)).

    The principal adverse impacts (PAI) are split into the two groups of mandatory
    indicators of Delegated Regulation (EU) 2022/1288, Annex I, Table 1.
    """

    HAS_PREFERENCES = "has_preferences"
    MIN_TAXONOMY_PCT = "min_taxonomy_pct"
    MIN_SUSTAINABLE_PCT = "min_sustainable_pct"
    PAI_ENVIRONMENT = "pai_environment"
    PAI_SOCIAL = "pai_social"


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", populate_by_name=True)


class Condition(_Frozen):
    """Holds when the answer to `question` is one of the option ids in `in`."""

    question: str
    options: tuple[str, ...] = Field(alias="in", min_length=1)

    def holds(self, choices: dict[str, str]) -> bool:
        return choices.get(self.question) in self.options


class AnswerOption(_Frozen):
    id: str = Field(min_length=1)
    text: LocalizedText
    points: int = Field(default=0, ge=0)
    value: bool | int | None = None  # for sustainability questions


class Question(_Frozen):
    id: str = Field(min_length=1)
    dimension: Dimension
    text: LocalizedText
    options: tuple[AnswerOption, ...] = Field(min_length=2)
    field: SustainabilityField | None = None
    only_if: Condition | None = None

    @model_validator(mode="after")
    def _check(self) -> Self:
        ids = [option.id for option in self.options]
        if len(ids) != len(set(ids)):
            raise ValueError(f"question {self.id}: duplicate option ids")
        is_sustainability = self.dimension is Dimension.SUSTAINABILITY
        if is_sustainability != (self.field is not None):
            raise ValueError(f"question {self.id}: 'field' is only for sustainability questions")
        if is_sustainability and any(option.value is None for option in self.options):
            raise ValueError(f"question {self.id}: sustainability options need a 'value'")
        return self

    def option(self, option_id: str) -> AnswerOption:
        for option in self.options:
            if option.id == option_id:
                return option
        raise KeyError(f"question {self.id} has no option {option_id!r}")

    def is_applicable(self, choices: dict[str, str]) -> bool:
        return self.only_if is None or self.only_if.holds(choices)


class Block(_Frozen):
    id: str = Field(min_length=1)
    title: LocalizedText
    questions: tuple[Question, ...] = Field(min_length=1)

    def unanswered(self, choices: dict[str, str]) -> tuple[Question, ...]:
        """Questions of this block that apply to `choices` and still have no answer."""
        return tuple(
            question
            for question in self.questions
            if question.is_applicable(choices) and question.id not in choices
        )


class ScoringBand(_Frozen):
    min_points: int = Field(ge=0)
    level: int


class ScoringRule(_Frozen):
    id: str = Field(min_length=1)
    dimension: Dimension
    source: str = Field(min_length=1)
    description: LocalizedText
    bands: tuple[ScoringBand, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_bands(self) -> Self:
        points = [band.min_points for band in self.bands]
        levels = [band.level for band in self.bands]
        if points[0] != 0:
            raise ValueError(f"{self.id}: the first band must start at 0 points")
        if points != sorted(set(points)) or levels != sorted(set(levels)):
            raise ValueError(f"{self.id}: bands must be strictly increasing")
        return self

    def level_for(self, points: int) -> int:
        level = self.bands[0].level
        for band in self.bands:
            if points >= band.min_points:
                level = band.level
        return level


class FinalProfileRule(_Frozen):
    id: str = Field(min_length=1)
    source: str = Field(min_length=1)
    description: LocalizedText


class ComplexProductsRule(_Frozen):
    id: str = Field(min_length=1)
    source: str = Field(min_length=1)
    description: LocalizedText
    min_knowledge_level: int
    requires: tuple[Condition, ...] = ()


class ProfileRules(_Frozen):
    final_profile: FinalProfileRule
    complex_products: ComplexProductsRule


class InconsistencyRule(_Frozen):
    id: str = Field(min_length=1)
    source: str = Field(min_length=1)
    when: tuple[Condition, ...] = Field(min_length=2)
    message: LocalizedText


class Questionnaire(_Frozen):
    version: str
    blocks: tuple[Block, ...] = Field(min_length=1)
    scoring: tuple[ScoringRule, ...]
    profile_rules: ProfileRules
    inconsistency_rules: tuple[InconsistencyRule, ...] = ()

    @property
    def questions(self) -> tuple[Question, ...]:
        return tuple(question for block in self.blocks for question in block.questions)

    def question(self, question_id: str) -> Question:
        for question in self.questions:
            if question.id == question_id:
                return question
        raise KeyError(f"unknown question {question_id!r}")

    @property
    def objective_question(self) -> Question:
        """The question about the purpose of the investment (exactly one, validated)."""
        return next(q for q in self.questions if q.dimension is Dimension.OBJECTIVE)

    def scoring_rule(self, dimension: Dimension) -> ScoringRule:
        for rule in self.scoring:
            if rule.dimension is dimension:
                return rule
        raise KeyError(f"no scoring rule for {dimension}")

    def inconsistency_rule(self, rule_id: str) -> InconsistencyRule:
        for rule in self.inconsistency_rules:
            if rule.id == rule_id:
                return rule
        raise KeyError(f"unknown inconsistency rule {rule_id!r}")

    def rule_ids(self) -> tuple[str, ...]:
        """Every rule id defined in the questionnaire, for traceability checks."""
        rules = self.profile_rules
        return (
            *(rule.id for rule in self.scoring),
            rules.final_profile.id,
            rules.complex_products.id,
            *(rule.id for rule in self.inconsistency_rules),
        )

    @model_validator(mode="after")
    def _check_consistency(self) -> Self:
        questions = {question.id: question for question in self.questions}
        if len(questions) != len(self.questions):
            raise ValueError("duplicate question ids")

        def check_condition(condition: Condition, where: str) -> None:
            question = questions.get(condition.question)
            if question is None:
                raise ValueError(f"{where}: unknown question {condition.question!r}")
            known = {option.id for option in question.options}
            unknown = set(condition.options) - known
            if unknown:
                raise ValueError(f"{where}: unknown options {sorted(unknown)} in {question.id}")

        for question in questions.values():
            if question.only_if is not None:
                check_condition(question.only_if, f"question {question.id}")

        scored = [rule.dimension for rule in self.scoring]
        if sorted(scored) != sorted(SCORED_DIMENSIONS):
            raise ValueError("there must be exactly one scoring rule per scored dimension")
        for rule in self.scoring:
            allowed = KNOWLEDGE_LEVELS if rule.dimension is Dimension.KNOWLEDGE else PROFILE_LEVELS
            if any(band.level not in allowed for band in rule.bands):
                raise ValueError(
                    f"{rule.id}: levels must be within {allowed.start}..{allowed.stop - 1}"
                )

        complex_rule = self.profile_rules.complex_products
        if complex_rule.min_knowledge_level not in KNOWLEDGE_LEVELS:
            raise ValueError(f"{complex_rule.id}: invalid min_knowledge_level")
        for condition in complex_rule.requires:
            check_condition(condition, complex_rule.id)

        for rule in self.inconsistency_rules:
            for condition in rule.when:
                check_condition(condition, rule.id)

        objectives = [q for q in questions.values() if q.dimension is Dimension.OBJECTIVE]
        if len(objectives) != 1 or objectives[0].only_if is not None:
            raise ValueError("there must be exactly one unconditional objective question")

        fields = [q.field for q in questions.values() if q.field is not None]
        if sorted(fields) != sorted(SustainabilityField):
            raise ValueError("each sustainability field must be asked exactly once")

        ids = self.rule_ids()
        if len(ids) != len(set(ids)):
            raise ValueError("duplicate rule ids")
        return self


def load_questionnaire(path: Path = QUESTIONNAIRE_PATH) -> Questionnaire:
    """Load and validate the suitability questionnaire from its versioned YAML file."""
    config = load_versioned_yaml(path)
    try:
        return Questionnaire.model_validate({"version": config.version, **config.content})
    except ValueError as error:
        raise ConfigError(f"Invalid questionnaire in {path}:\n{error}") from error
