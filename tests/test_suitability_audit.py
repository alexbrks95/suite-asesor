"""Tests for the tamper-evident audit log of suitability assessments."""

import json
import tempfile
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from asesor_core.common.clients import load_clients
from asesor_core.common.i18n import Language, translate
from asesor_core.suitability.audit import (
    GENESIS_HASH,
    AuditError,
    AuditKey,
    ProblemKind,
    VerificationProblem,
    VerificationResult,
    append_entry,
    canonical_json,
    load_audit_key,
    read_anchor,
    read_entries,
    verify_answers,
    verify_chain,
)
from asesor_core.suitability.presentation import verification_summary
from asesor_core.suitability.profile import Answers, assess_suitability
from asesor_core.suitability.questionnaire import load_questionnaire

QUESTIONNAIRE = load_questionnaire()
CLIENTS = load_clients()
KEY = AuditKey(b"k" * 32)
OTHER_KEY = AuditKey(b"o" * 32)
START = datetime(2026, 12, 7, 10, 0, tzinfo=UTC)


class Log:
    """An audit log and its anchor in a temporary folder."""

    def __init__(self, folder: Path) -> None:
        self.path = folder / "audit.jsonl"
        self.anchor = folder / "audit.anchor.json"

    def append(self, index: int, minutes: int = 0):
        client = CLIENTS[index % len(CLIENTS)]
        answers = Answers(questionnaire_version="1", choices=client.suitability_answers or {})
        return append_entry(
            assess_suitability(answers, QUESTIONNAIRE),
            answers,
            client.id,
            KEY,
            self.path,
            self.anchor,
            now=START + timedelta(minutes=minutes),
        )

    def fill(self, count: int) -> "Log":
        for index in range(count):
            self.append(index, minutes=index)
        return self

    @property
    def lines(self) -> list[str]:
        return self.path.read_text(encoding="utf-8").splitlines()

    @lines.setter
    def lines(self, lines: list[str]) -> None:
        self.path.write_text("".join(line + "\n" for line in lines), encoding="utf-8")

    def verify(self, key: AuditKey = KEY):
        return verify_chain(self.path, self.anchor, key)


def problems(*items: tuple[ProblemKind, int | None, int | None]) -> tuple:
    return tuple(VerificationProblem(kind=kind, seq=seq, line=line) for kind, seq, line in items)


@pytest.fixture
def log(tmp_path: Path) -> Log:
    return Log(tmp_path).fill(5)


# --- Writing ------------------------------------------------------------------------------


def test_valid_chain(log: Log) -> None:
    result = log.verify()

    assert result.is_valid
    assert result.entries == 5
    assert result.problems == ()


def test_entries_are_chained_and_anchored(log: Log) -> None:
    entries = read_entries(log.path)
    anchor = read_anchor(log.anchor)

    assert [entry.seq for entry in entries] == [1, 2, 3, 4, 5]
    assert entries[0].prev_hash == GENESIS_HASH
    assert all(b.prev_hash == a.hash for a, b in pairwise(entries))
    assert anchor is not None
    assert (anchor.entries, anchor.last_hash) == (5, entries[-1].hash)
    assert entries[0].timestamp == "2026-12-07T10:00:00+00:00"


def test_entry_records_the_assessment(log: Log) -> None:
    third = read_entries(log.path)[2]  # client 3: pending clarification

    assert third.client_id == CLIENTS[2].id
    assert third.questionnaire_version == "1"
    assert third.profile.level == 1
    assert third.status == "pending_clarification"
    assert third.inconsistencies == ("INC-01", "INC-02")


def test_lines_are_canonical_json(log: Log) -> None:
    for line in log.lines:
        assert line == canonical_json(json.loads(line)).decode("utf-8")


def test_answers_are_not_stored(log: Log) -> None:
    text = log.path.read_text(encoding="utf-8")

    for question in ("k_quiz_bonds", "c_emergency_fund", "t_max_loss"):
        assert question not in text
    assert "lower_concentration_risk" not in text


def test_answers_can_be_proved_with_the_key(log: Log) -> None:
    entry = read_entries(log.path)[0]
    choices = CLIENTS[0].suitability_answers or {}
    answers = Answers(questionnaire_version="1", choices=choices)

    assert verify_answers(entry, answers, KEY)
    assert not verify_answers(entry, answers, OTHER_KEY)
    changed = Answers(questionnaire_version="1", choices={**choices, "c_debt": "high"})
    assert not verify_answers(entry, changed, KEY)


def test_same_answers_of_different_clients_have_different_hmacs(tmp_path: Path) -> None:
    log = Log(tmp_path)
    answers = Answers(questionnaire_version="1", choices=CLIENTS[0].suitability_answers or {})
    assessment = assess_suitability(answers, QUESTIONNAIRE)
    first = append_entry(assessment, answers, CLIENTS[0].id, KEY, log.path, log.anchor)
    second = append_entry(assessment, answers, CLIENTS[1].id, KEY, log.path, log.anchor)

    assert first.answers_hmac != second.answers_hmac


def test_version_mismatch_is_refused(tmp_path: Path) -> None:
    log = Log(tmp_path)
    answers = Answers(questionnaire_version="1", choices=CLIENTS[0].suitability_answers or {})
    assessment = assess_suitability(answers, QUESTIONNAIRE)
    other = Answers(questionnaire_version="2", choices=answers.choices)

    with pytest.raises(AuditError, match="questionnaire versions"):
        append_entry(assessment, other, CLIENTS[0].id, KEY, log.path, log.anchor)


def test_append_refuses_when_log_and_anchor_disagree(log: Log) -> None:
    log.lines = log.lines[:-1]

    with pytest.raises(AuditError, match="disagree"):
        log.append(0)


def test_append_refuses_a_corrupt_last_line(log: Log) -> None:
    log.lines = [*log.lines[:-1], "not json"]

    with pytest.raises(AuditError, match="corrupt"):
        log.append(0)


def test_read_entries_skips_what_is_not_an_entry(log: Log, tmp_path: Path) -> None:
    log.lines = [log.lines[0], "garbage", *log.lines[1:]]

    assert [entry.seq for entry in read_entries(log.path)] == [1, 2, 3, 4, 5]
    assert read_entries(tmp_path / "missing.jsonl") == ()


def test_a_byte_order_mark_added_by_an_editor_is_tolerated(log: Log) -> None:
    log.path.write_text("﻿" + log.path.read_text(encoding="utf-8"), encoding="utf-8")

    assert log.verify().is_valid


def test_blank_lines_are_ignored(log: Log) -> None:
    log.lines = [*log.lines[:2], "", *log.lines[2:]]

    assert log.verify().is_valid


def test_empty_log_without_anchor_is_valid(tmp_path: Path) -> None:
    result = Log(tmp_path).verify()

    assert result.is_valid
    assert result.entries == 0


# --- Tampering ----------------------------------------------------------------------------


def _edit(line: str, **changes) -> str:
    entry = json.loads(line)
    entry.update(changes)
    return canonical_json(entry).decode("utf-8")


def test_modified_line(log: Log) -> None:
    lines = log.lines
    entry = json.loads(lines[2])
    entry["profile"]["level"] = 5
    lines[2] = canonical_json(entry).decode("utf-8")
    log.lines = lines

    assert log.verify().problems == problems((ProblemKind.MODIFIED, 3, 3))


def test_modified_line_with_a_hash_recomputed_without_the_key(log: Log) -> None:
    lines = log.lines
    entry = json.loads(lines[2])  # client 3, pending clarification
    entry["status"] = "complete"
    entry.pop("hash")
    entry["hash"] = OTHER_KEY.chain_mac(entry)
    lines[2] = canonical_json(entry).decode("utf-8")
    log.lines = lines

    result = log.verify()

    assert (ProblemKind.MODIFIED, 3, 3) in [(p.kind, p.seq, p.line) for p in result.problems]
    assert not result.is_valid


def test_line_deleted_in_the_middle(log: Log) -> None:
    log.lines = [line for number, line in enumerate(log.lines, 1) if number != 3]

    assert log.verify().problems == problems((ProblemKind.MISSING, 3, None))


def test_last_lines_truncated(log: Log) -> None:
    log.lines = log.lines[:3]

    assert log.verify().problems == problems(
        (ProblemKind.TRUNCATED, 4, None), (ProblemKind.TRUNCATED, 5, None)
    )


def test_whole_log_deleted(log: Log) -> None:
    log.path.unlink()

    result = log.verify()

    assert result.entries == 0
    assert [p.seq for p in result.problems] == [1, 2, 3, 4, 5]
    assert {p.kind for p in result.problems} == {ProblemKind.TRUNCATED}


def test_two_lines_reordered(log: Log) -> None:
    lines = log.lines
    lines[1], lines[2] = lines[2], lines[1]
    log.lines = lines

    assert log.verify().problems == problems((ProblemKind.OUT_OF_ORDER, 2, 3))


def test_duplicated_line(log: Log) -> None:
    log.lines = [*log.lines[:3], log.lines[1], *log.lines[3:]]

    assert log.verify().problems == problems((ProblemKind.DUPLICATE, 2, 4))


def test_different_key(log: Log) -> None:
    result = log.verify(OTHER_KEY)

    assert [(p.kind, p.seq) for p in result.problems] == [
        (ProblemKind.MODIFIED, seq) for seq in range(1, 6)
    ]


def test_malformed_line(log: Log) -> None:
    lines = log.lines
    lines[3] = "{this is not json"
    log.lines = lines

    assert log.verify().problems == problems(
        (ProblemKind.MALFORMED, None, 4), (ProblemKind.MISSING, 4, None)
    )


def test_broken_link_signed_with_the_key(log: Log) -> None:
    # Only someone with the key could do this: a correctly signed entry with a wrong link.
    lines = log.lines
    entry = json.loads(lines[2])
    entry.pop("hash")
    entry["prev_hash"] = "f" * 64
    entry["hash"] = KEY.chain_mac(entry)
    lines[2] = canonical_json(entry).decode("utf-8")
    log.lines = lines

    result = log.verify()

    assert (ProblemKind.BROKEN_LINK, 3) in [(p.kind, p.seq) for p in result.problems]
    assert (ProblemKind.MODIFIED, 3) not in [(p.kind, p.seq) for p in result.problems]


def test_missing_anchor(log: Log) -> None:
    log.anchor.unlink()

    assert log.verify().problems == problems((ProblemKind.ANCHOR_MISSING, None, None))


def test_corrupt_anchor(log: Log) -> None:
    log.anchor.write_text("garbage", encoding="utf-8")

    assert log.verify().problems == problems((ProblemKind.ANCHOR_MISMATCH, None, None))


def test_entry_appended_without_moving_the_anchor(log: Log) -> None:
    old_anchor = log.anchor.read_text(encoding="utf-8")
    log.append(0, minutes=10)
    log.anchor.write_text(old_anchor, encoding="utf-8")

    assert log.verify().problems == problems((ProblemKind.ANCHOR_MISMATCH, 5, None))


def test_anchor_pointing_to_another_hash(log: Log) -> None:
    anchor = json.loads(log.anchor.read_text(encoding="utf-8"))
    anchor["last_hash"] = "a" * 64
    log.anchor.write_text(json.dumps(anchor), encoding="utf-8")

    assert log.verify().problems == problems((ProblemKind.ANCHOR_MISMATCH, 5, None))


def test_every_problem_kind_has_a_message() -> None:
    for lang in Language:
        for kind in ProblemKind:
            assert translate(f"audit.problem.{kind.value}", lang, seq=1, line=1)


@pytest.mark.parametrize(
    ("entries", "problems", "expected"),
    [
        (1, 0, "Log intact: 1 assessment verified."),
        (3, 0, "Log intact: 3 assessments verified."),
        (3, 1, "The log has been altered: 1 problem found."),
        (3, 2, "The log has been altered: 2 problems found."),
    ],
)
def test_verification_summary_agrees_with_the_count(
    entries: int, problems: int, expected: str
) -> None:
    result = VerificationResult(
        entries=entries,
        problems=tuple(VerificationProblem(kind=ProblemKind.MODIFIED) for _ in range(problems)),
    )

    assert verification_summary(result, Language.EN) == expected


# --- Keys and canonical JSON ----------------------------------------------------------------


def test_key_from_the_environment(log: Log) -> None:
    key = load_audit_key({"AUDIT_HMAC_KEY": "k" * 32})

    assert verify_chain(log.path, log.anchor, key).is_valid


def test_verify_reads_the_key_from_the_environment(
    log: Log, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("AUDIT_HMAC_KEY", "k" * 32)

    assert verify_chain(log.path, log.anchor).is_valid


@pytest.mark.parametrize("environ", [{}, {"AUDIT_HMAC_KEY": ""}])
def test_missing_key(environ: dict[str, str]) -> None:
    with pytest.raises(AuditError, match="AUDIT_HMAC_KEY"):
        load_audit_key(environ)


def test_short_key() -> None:
    with pytest.raises(AuditError, match="at least 32 bytes"):
        load_audit_key({"AUDIT_HMAC_KEY": "short"})


def test_answers_and_chain_use_different_subkeys() -> None:
    payload = {"a": 1}

    assert KEY.answers_mac(payload) != KEY.chain_mac(payload)


def test_canonical_json() -> None:
    assert canonical_json({"b": 1, "a": "€ñ"}) == canonical_json({"a": "€ñ", "b": 1})
    assert canonical_json({"b": 1, "a": "ñ"}) == '{"a":"ñ","b":1}'.encode()
    with pytest.raises(ValueError):
        canonical_json({"x": float("nan")})


# --- Property: any deletion is detected -------------------------------------------------------


@settings(max_examples=40, deadline=None)
@given(st.integers(min_value=1, max_value=6), st.data())
def test_property_deleting_any_lines_is_detected(count: int, data: st.DataObject) -> None:
    deleted = data.draw(st.sets(st.integers(0, count - 1), min_size=1))
    with tempfile.TemporaryDirectory() as folder:
        log = Log(Path(folder)).fill(count)
        log.lines = [line for index, line in enumerate(log.lines) if index not in deleted]

        assert not log.verify().is_valid
