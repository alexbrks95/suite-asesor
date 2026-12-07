"""Tamper-evident, append-only audit log of suitability assessments.

Each assessment is one line of a JSONL file:

```json
{"seq": 1, "timestamp": "...", "questionnaire_version": "1", "client_id": "<uuid>",
 "answers_hmac": "<hex>", "profile": {...}, "status": "complete",
 "inconsistencies": [], "prev_hash": "<hex>", "hash": "<hex>"}
```

- The answers are never stored: only an HMAC-SHA256 of them (see ADR 0003). With the
  key, a set of answers kept elsewhere can be proved to be the one that was assessed.
- `hash` is an HMAC-SHA256 of the canonical JSON of the entry without `hash`, and
  `prev_hash` links each entry to the previous one. Because the chain is keyed, whoever
  edits the file without the key cannot recompute the hashes of the edited entries.
- The answers and the chain use two subkeys derived from `AUDIT_HMAC_KEY`, so a value
  computed for one purpose can never be valid for the other.
- An anchor file stores the number and hash of the last entry. Without it, deleting the
  last lines of the log would go unnoticed. In production it would live on separate,
  write-once storage.

`verify_chain` reports which entry was altered and how.
"""

import hmac
import json
import os
from collections.abc import Mapping
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from asesor_core.common.paths import AUDIT_DIR
from asesor_core.suitability.profile import (
    Answers,
    AssessmentStatus,
    RiskProfile,
    SuitabilityAssessment,
)

AUDIT_LOG_PATH = AUDIT_DIR / "suitability_audit.jsonl"
AUDIT_ANCHOR_PATH = AUDIT_DIR / "suitability_audit.anchor.json"

KEY_ENV_VAR = "AUDIT_HMAC_KEY"
MIN_KEY_LENGTH = 32  # bytes
GENESIS_HASH = "0" * 64


class AuditError(Exception):
    """The audit log cannot be written (missing key, or log and anchor disagree)."""


# --- Keys and hashing -----------------------------------------------------------------------


class AuditKey:
    """The secret key, with one derived subkey per purpose (domain separation)."""

    def __init__(self, secret: bytes) -> None:
        if len(secret) < MIN_KEY_LENGTH:
            raise AuditError(f"The audit key must be at least {MIN_KEY_LENGTH} bytes long")
        self._answers = hmac.digest(secret, b"suitability-audit/answers", "sha256")
        self._chain = hmac.digest(secret, b"suitability-audit/chain", "sha256")

    def answers_mac(self, payload: Mapping[str, Any]) -> str:
        return hmac.new(self._answers, canonical_json(payload), "sha256").hexdigest()

    def chain_mac(self, payload: Mapping[str, Any]) -> str:
        return hmac.new(self._chain, canonical_json(payload), "sha256").hexdigest()


def load_audit_key(environ: Mapping[str, str] = os.environ) -> AuditKey:
    """The audit key from the `AUDIT_HMAC_KEY` environment variable."""
    secret = environ.get(KEY_ENV_VAR)
    if not secret:
        raise AuditError(f"Set {KEY_ENV_VAR} (see .env.example) to write or verify the log")
    return AuditKey(secret.encode("utf-8"))


def canonical_json(value: Any) -> bytes:
    """Deterministic JSON: sorted keys, fixed separators, UTF-8, no NaN."""
    text = json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    )
    return text.encode("utf-8")


# --- Entries and anchor ---------------------------------------------------------------------


class _Frozen(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class AuditEntry(_Frozen):
    seq: int = Field(ge=1)
    timestamp: str
    questionnaire_version: str
    client_id: UUID
    answers_hmac: str
    profile: RiskProfile
    status: AssessmentStatus
    inconsistencies: tuple[str, ...]
    prev_hash: str
    hash: str = Field(description="HMAC of every other field, as written in the log")


class Anchor(_Frozen):
    entries: int = Field(ge=0)
    last_hash: str
    updated_at: str


def _answers_payload(client_id: UUID, answers: Answers) -> dict[str, Any]:
    return {
        "client_id": str(client_id),
        "questionnaire_version": answers.questionnaire_version,
        "choices": answers.choices,
    }


def verify_answers(entry: AuditEntry, answers: Answers, key: AuditKey) -> bool:
    """Whether `answers` are exactly the ones recorded (by HMAC) in `entry`."""
    expected = key.answers_mac(_answers_payload(entry.client_id, answers))
    return hmac.compare_digest(expected, entry.answers_hmac)


def read_anchor(anchor_path: Path) -> Anchor | None:
    if not anchor_path.exists():
        return None
    return Anchor.model_validate_json(anchor_path.read_text(encoding="utf-8-sig"))


def _write_anchor(anchor_path: Path, anchor: Anchor) -> None:
    """Replace the anchor atomically (write a temporary file, then rename)."""
    temporary = anchor_path.with_name(anchor_path.name + ".tmp")
    temporary.write_text(anchor.model_dump_json(), encoding="utf-8")
    os.replace(temporary, anchor_path)


def _last_entry(log_path: Path) -> AuditEntry | None:
    if not log_path.exists():
        return None
    lines = [line for line in log_path.read_text(encoding="utf-8-sig").splitlines() if line.strip()]
    return AuditEntry.model_validate_json(lines[-1]) if lines else None


def append_entry(
    assessment: SuitabilityAssessment,
    answers: Answers,
    client_id: UUID,
    key: AuditKey,
    log_path: Path = AUDIT_LOG_PATH,
    anchor_path: Path = AUDIT_ANCHOR_PATH,
    now: datetime | None = None,
) -> AuditEntry:
    """Append one assessment to the log and move the anchor to it.

    Refuses to write if the last entry of the log and the anchor disagree: the chain
    must be verified (and the incident handled) before anything else is recorded.
    """
    if answers.questionnaire_version != assessment.profile.questionnaire_version:
        raise AuditError("The answers and the assessment use different questionnaire versions")

    try:
        anchor = read_anchor(anchor_path)
        last = _last_entry(log_path)
    except ValidationError as error:
        raise AuditError("The audit log or its anchor is corrupt: run verify_chain") from error
    expected = (last.seq, last.hash) if last else (0, GENESIS_HASH)
    found = (anchor.entries, anchor.last_hash) if anchor else (0, GENESIS_HASH)
    if expected != found:
        raise AuditError("The audit log and its anchor disagree: run verify_chain first")

    timestamp = (now or datetime.now(UTC)).astimezone(UTC).isoformat(timespec="seconds")
    fields: dict[str, Any] = {
        "seq": expected[0] + 1,
        "timestamp": timestamp,
        "questionnaire_version": answers.questionnaire_version,
        "client_id": str(client_id),
        "answers_hmac": key.answers_mac(_answers_payload(client_id, answers)),
        "profile": assessment.profile.model_dump(mode="json"),
        "status": assessment.status.value,
        "inconsistencies": [i.rule_id for i in assessment.inconsistencies],
        "prev_hash": expected[1],
    }
    record = {**fields, "hash": key.chain_mac(fields)}
    entry = AuditEntry.model_validate(record)

    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8", newline="\n") as log:
        log.write(canonical_json(record).decode("utf-8") + "\n")
        log.flush()
        os.fsync(log.fileno())
    _write_anchor(
        anchor_path, Anchor(entries=entry.seq, last_hash=entry.hash, updated_at=timestamp)
    )
    return entry


def read_entries(log_path: Path = AUDIT_LOG_PATH) -> tuple[AuditEntry, ...]:
    """Every valid entry of the log, in file order (malformed lines are skipped)."""
    if not log_path.exists():
        return ()
    entries: list[AuditEntry] = []
    for line in log_path.read_text(encoding="utf-8-sig").splitlines():
        try:
            entries.append(AuditEntry.model_validate_json(line))
        except ValidationError:
            continue
    return tuple(entries)


# --- Verification ---------------------------------------------------------------------------


class ProblemKind(StrEnum):
    MALFORMED = "malformed"  # the line is not a valid entry
    MODIFIED = "modified"  # the content does not match its hash
    MISSING = "missing"  # an entry is absent from the middle of the log
    OUT_OF_ORDER = "out_of_order"  # an entry appears after a later one
    DUPLICATE = "duplicate"  # two lines claim the same position
    BROKEN_LINK = "broken_link"  # prev_hash is not the hash of the previous entry
    TRUNCATED = "truncated"  # the anchor knows entries that are no longer in the log
    ANCHOR_MISSING = "anchor_missing"
    ANCHOR_MISMATCH = "anchor_mismatch"  # the anchor does not match the last entry


class VerificationProblem(_Frozen):
    kind: ProblemKind
    seq: int | None = Field(default=None, description="Entry number, when known")
    line: int | None = Field(default=None, description="Line in the file, when relevant")


class VerificationResult(_Frozen):
    entries: int = Field(description="Valid entries read from the log")
    problems: tuple[VerificationProblem, ...]

    @property
    def is_valid(self) -> bool:
        return not self.problems


def verify_chain(
    log_path: Path = AUDIT_LOG_PATH,
    anchor_path: Path = AUDIT_ANCHOR_PATH,
    key: AuditKey | None = None,
) -> VerificationResult:
    """Check every entry, the links between them and the anchor.

    Reports each problem with the entry number and the line it affects. A different key
    makes every entry fail as `modified`.
    """
    key = key or load_audit_key()
    problems: list[VerificationProblem] = []
    lines = log_path.read_text(encoding="utf-8-sig").splitlines() if log_path.exists() else []

    by_seq: dict[int, AuditEntry] = {}
    highest = 0
    for line_number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        try:
            raw = json.loads(line)
            entry = AuditEntry.model_validate(raw)
        except (ValueError, ValidationError):
            problems.append(VerificationProblem(kind=ProblemKind.MALFORMED, line=line_number))
            continue

        # The MAC covers the fields exactly as written, so later changes to the models
        # cannot alter how old entries are verified.
        payload = {name: value for name, value in raw.items() if name != "hash"}
        if not hmac.compare_digest(key.chain_mac(payload), entry.hash):
            problems.append(
                VerificationProblem(kind=ProblemKind.MODIFIED, seq=entry.seq, line=line_number)
            )
        if entry.seq in by_seq:
            kind = ProblemKind.DUPLICATE
            problems.append(VerificationProblem(kind=kind, seq=entry.seq, line=line_number))
            continue
        if entry.seq < highest:
            kind = ProblemKind.OUT_OF_ORDER
            problems.append(VerificationProblem(kind=kind, seq=entry.seq, line=line_number))
        by_seq[entry.seq] = entry
        highest = max(highest, entry.seq)

    for seq in range(1, highest + 1):
        if seq not in by_seq:
            problems.append(VerificationProblem(kind=ProblemKind.MISSING, seq=seq))
            continue
        expected_prev = GENESIS_HASH if seq == 1 else by_seq.get(seq - 1)
        if expected_prev is None:
            continue  # the previous entry is missing; already reported
        prev_hash = expected_prev if isinstance(expected_prev, str) else expected_prev.hash
        if not hmac.compare_digest(by_seq[seq].prev_hash, prev_hash):
            problems.append(VerificationProblem(kind=ProblemKind.BROKEN_LINK, seq=seq))

    problems.extend(_check_anchor(anchor_path, by_seq, highest))
    return VerificationResult(entries=len(by_seq), problems=tuple(problems))


def _check_anchor(
    anchor_path: Path, by_seq: dict[int, AuditEntry], highest: int
) -> list[VerificationProblem]:
    try:
        anchor = read_anchor(anchor_path)
    except ValidationError:
        return [VerificationProblem(kind=ProblemKind.ANCHOR_MISMATCH)]
    if anchor is None:
        return [] if highest == 0 else [VerificationProblem(kind=ProblemKind.ANCHOR_MISSING)]
    if anchor.entries > highest:
        return [
            VerificationProblem(kind=ProblemKind.TRUNCATED, seq=seq)
            for seq in range(highest + 1, anchor.entries + 1)
        ]
    last_hash = by_seq[highest].hash if highest else GENESIS_HASH
    if anchor.entries < highest or not hmac.compare_digest(anchor.last_hash, last_hash):
        return [VerificationProblem(kind=ProblemKind.ANCHOR_MISMATCH, seq=anchor.entries)]
    return []
