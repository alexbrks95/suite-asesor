"""Tests for loading and validating the suitability questionnaire."""

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml
from pydantic import ValidationError

from asesor_core.common.config import ConfigError, load_versioned_yaml
from asesor_core.common.paths import PROJECT_ROOT
from asesor_core.suitability.questionnaire import (
    QUESTIONNAIRE_PATH,
    Dimension,
    Questionnaire,
    ScoringBand,
    ScoringRule,
    load_questionnaire,
)


@pytest.fixture
def raw() -> dict[str, Any]:
    """The real questionnaire content as a mutable dict, to break it in each test."""
    config = load_versioned_yaml(QUESTIONNAIRE_PATH)
    return {"version": config.version, **copy.deepcopy(config.content)}


def _question(raw: dict[str, Any], question_id: str) -> dict[str, Any]:
    for block in raw["blocks"]:
        for question in block["questions"]:
            if question["id"] == question_id:
                return question
    raise KeyError(question_id)


def test_real_questionnaire_loads() -> None:
    questionnaire = load_questionnaire()

    assert questionnaire.version == "1"
    assert [block.id for block in questionnaire.blocks] == [
        "knowledge_experience",
        "financial_situation",
        "objectives",
        "sustainability",
    ]


def test_every_rule_has_a_source_and_bilingual_text() -> None:
    questionnaire = load_questionnaire()
    rules = questionnaire.profile_rules

    for rule in (*questionnaire.scoring, rules.final_profile, rules.complex_products):
        assert rule.source.strip()
        assert rule.description.es and rule.description.en
    for rule in questionnaire.inconsistency_rules:
        assert rule.source.strip()
        assert rule.message.es and rule.message.en


def test_rule_ids_are_listed() -> None:
    ids = load_questionnaire().rule_ids()

    assert {"SCO-KNW", "SCO-CAP", "SCO-TOL", "SCO-HOR", "PRF-01", "KNW-01"} <= set(ids)
    assert len(ids) == len(set(ids))


def test_scored_questions_have_points() -> None:
    for question in load_questionnaire().questions:
        if question.dimension in (Dimension.OBJECTIVE, Dimension.SUSTAINABILITY):
            assert all(option.points == 0 for option in question.options)
        else:
            assert max(option.points for option in question.options) > 0, question.id


def test_knowledge_quizzes_have_one_right_answer_and_a_dont_know_option() -> None:
    quizzes = [q for q in load_questionnaire().questions if q.id.startswith("k_quiz_")]

    assert len(quizzes) == 3
    for quiz in quizzes:
        assert [option.points for option in quiz.options].count(1) == 1, quiz.id
        assert sum(option.points for option in quiz.options) == 1, quiz.id
        assert quiz.option("dont_know").points == 0


def test_objective_question() -> None:
    assert load_questionnaire().objective_question.id == "o_purpose"


@pytest.mark.parametrize("change", ["second", "conditional"])
def test_exactly_one_unconditional_objective_question(raw: dict[str, Any], change: str) -> None:
    if change == "second":
        _question(raw, "h_horizon")["dimension"] = "objective"
        for option in _question(raw, "h_horizon")["options"]:
            option["points"] = 0
    else:
        _question(raw, "o_purpose")["only_if"] = {"question": "k_education", "in": ["none"]}

    with pytest.raises(ValidationError, match="exactly one unconditional objective"):
        Questionnaire.model_validate(raw)


def test_scoring_band_lookup() -> None:
    rule = ScoringRule.model_validate(
        {
            "id": "X",
            "dimension": "capacity",
            "source": "s",
            "description": {"es": "d", "en": "d"},
            "bands": [{"min_points": 0, "level": 1}, {"min_points": 3, "level": 2}],
        }
    )

    assert [rule.level_for(points) for points in (0, 2, 3, 10)] == [1, 1, 2, 2]


def test_valid_raw_content_validates(raw: dict[str, Any]) -> None:
    assert isinstance(Questionnaire.model_validate(raw), Questionnaire)


def test_duplicate_question_id(raw: dict[str, Any]) -> None:
    _question(raw, "k_experience")["id"] = "k_education"

    with pytest.raises(ValidationError, match="duplicate question ids"):
        Questionnaire.model_validate(raw)


def test_duplicate_option_id(raw: dict[str, Any]) -> None:
    question = _question(raw, "k_education")
    question["options"][1]["id"] = question["options"][0]["id"]

    with pytest.raises(ValidationError, match="duplicate option ids"):
        Questionnaire.model_validate(raw)


def test_condition_with_unknown_question(raw: dict[str, Any]) -> None:
    raw["inconsistency_rules"][0]["when"][0]["question"] = "does_not_exist"

    with pytest.raises(ValidationError, match="unknown question"):
        Questionnaire.model_validate(raw)


def test_condition_with_unknown_option(raw: dict[str, Any]) -> None:
    raw["inconsistency_rules"][0]["when"][0]["in"] = ["does_not_exist"]

    with pytest.raises(ValidationError, match="unknown options"):
        Questionnaire.model_validate(raw)


def test_only_if_with_unknown_option(raw: dict[str, Any]) -> None:
    _question(raw, "s_pai_environment")["only_if"]["in"] = ["maybe"]

    with pytest.raises(ValidationError, match="unknown options"):
        Questionnaire.model_validate(raw)


def test_bands_must_start_at_zero(raw: dict[str, Any]) -> None:
    raw["scoring"][0]["bands"][0]["min_points"] = 1

    with pytest.raises(ValidationError, match="start at 0"):
        Questionnaire.model_validate(raw)


def test_bands_must_increase(raw: dict[str, Any]) -> None:
    raw["scoring"][1]["bands"][2]["level"] = 2

    with pytest.raises(ValidationError, match="strictly increasing"):
        Questionnaire.model_validate(raw)


def test_profile_levels_out_of_range(raw: dict[str, Any]) -> None:
    raw["scoring"][1]["bands"][-1]["level"] = 6

    with pytest.raises(ValidationError, match="levels must be within"):
        Questionnaire.model_validate(raw)


def test_missing_scoring_dimension(raw: dict[str, Any]) -> None:
    raw["scoring"] = [rule for rule in raw["scoring"] if rule["dimension"] != "horizon"]

    with pytest.raises(ValidationError, match="one scoring rule per scored dimension"):
        Questionnaire.model_validate(raw)


def test_invalid_min_knowledge_level(raw: dict[str, Any]) -> None:
    raw["profile_rules"]["complex_products"]["min_knowledge_level"] = 4

    with pytest.raises(ValidationError, match="min_knowledge_level"):
        Questionnaire.model_validate(raw)


def test_sustainability_field_asked_twice(raw: dict[str, Any]) -> None:
    _question(raw, "s_pai_environment")["field"] = "has_preferences"

    with pytest.raises(ValidationError, match="exactly once"):
        Questionnaire.model_validate(raw)


def test_sustainability_option_without_value(raw: dict[str, Any]) -> None:
    del _question(raw, "s_pai_environment")["options"][0]["value"]

    with pytest.raises(ValidationError, match="need a 'value'"):
        Questionnaire.model_validate(raw)


def test_field_only_on_sustainability_questions(raw: dict[str, Any]) -> None:
    _question(raw, "k_education")["field"] = "has_preferences"

    with pytest.raises(ValidationError, match="only for sustainability"):
        Questionnaire.model_validate(raw)


def test_duplicate_rule_ids(raw: dict[str, Any]) -> None:
    raw["inconsistency_rules"][1]["id"] = raw["inconsistency_rules"][0]["id"]

    with pytest.raises(ValidationError, match="duplicate rule ids"):
        Questionnaire.model_validate(raw)


def test_inconsistency_rule_needs_two_conditions(raw: dict[str, Any]) -> None:
    raw["inconsistency_rules"][0]["when"] = raw["inconsistency_rules"][0]["when"][:1]

    with pytest.raises(ValidationError):
        Questionnaire.model_validate(raw)


def test_load_invalid_questionnaire_file(tmp_path: Path, raw: dict[str, Any]) -> None:
    config = load_versioned_yaml(QUESTIONNAIRE_PATH)
    raw["scoring"] = []
    document = {
        "version": config.version,
        "validity": {"valid_from": config.validity.valid_from},
        "source": list(config.source),
        "last_reviewed": config.last_reviewed,
        **{key: value for key, value in raw.items() if key != "version"},
    }
    path = tmp_path / "questionnaire.yaml"
    path.write_text(yaml.safe_dump(document, allow_unicode=True), encoding="utf-8")

    with pytest.raises(ConfigError, match="Invalid questionnaire"):
        load_questionnaire(path)


def test_lookups() -> None:
    questionnaire = load_questionnaire()

    assert questionnaire.question("h_horizon").dimension is Dimension.HORIZON
    assert questionnaire.question("h_horizon").option("over_10").points == 4
    assert questionnaire.scoring_rule(Dimension.CAPACITY).id == "SCO-CAP"
    with pytest.raises(KeyError):
        questionnaire.question("does_not_exist")
    with pytest.raises(KeyError):
        questionnaire.question("h_horizon").option("forever")
    with pytest.raises(KeyError):
        questionnaire.scoring_rule(Dimension.OBJECTIVE)
    assert questionnaire.inconsistency_rule("INC-01").id == "INC-01"
    with pytest.raises(KeyError):
        questionnaire.inconsistency_rule("INC-99")


def test_unanswered_questions_of_a_block_follow_the_conditions() -> None:
    block = next(b for b in load_questionnaire().blocks if b.id == "sustainability")
    conditional = [q.id for q in block.questions if q.only_if is not None]

    assert [q.id for q in block.unanswered({})] == ["s_has_preferences"]
    assert block.unanswered({"s_has_preferences": "no"}) == ()
    assert [q.id for q in block.unanswered({"s_has_preferences": "yes"})] == conditional


def test_every_rule_is_in_the_regulatory_matrix() -> None:
    matrix = (PROJECT_ROOT / "docs" / "regulatory_matrix.md").read_text(encoding="utf-8")

    missing = [
        rule_id for rule_id in load_questionnaire().rule_ids() if f"| {rule_id} |" not in matrix
    ]
    assert missing == [], f"add these rules to docs/regulatory_matrix.md: {missing}"


def test_scoring_band_rejects_negative_points() -> None:
    with pytest.raises(ValidationError):
        ScoringBand(min_points=-1, level=1)
