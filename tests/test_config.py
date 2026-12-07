"""Tests for loading versioned YAML configuration."""

from datetime import date
from pathlib import Path

import pytest

from asesor_core.common.config import ConfigError, load_versioned_yaml

VALID_YAML = """\
version: 1
validity:
  valid_from: 2025-01-01
  valid_to: 2025-12-31
source: "Ley 35/2006 del IRPF"
last_reviewed: 2026-12-07
brackets:
  - up_to: 6000
    rate: 0.19
"""


def _write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_loads_metadata_and_content(tmp_path: Path) -> None:
    config = load_versioned_yaml(_write(tmp_path, VALID_YAML))

    assert config.version == "1"
    assert config.validity.valid_from == date(2025, 1, 1)
    assert config.source == ("Ley 35/2006 del IRPF",)
    assert config.last_reviewed == date(2026, 12, 7)
    assert config.content == {"brackets": [{"up_to": 6000, "rate": 0.19}]}


def test_validity_period(tmp_path: Path) -> None:
    config = load_versioned_yaml(_write(tmp_path, VALID_YAML))

    assert config.is_valid_on(date(2025, 1, 1))
    assert config.is_valid_on(date(2025, 12, 31))
    assert not config.is_valid_on(date(2024, 12, 31))
    assert not config.is_valid_on(date(2026, 1, 1))


def test_open_ended_validity(tmp_path: Path) -> None:
    text = VALID_YAML.replace("valid_to: 2025-12-31", "valid_to: null")
    config = load_versioned_yaml(_write(tmp_path, text))

    assert config.is_valid_on(date(2099, 1, 1))


def test_several_sources(tmp_path: Path) -> None:
    text = VALID_YAML.replace('source: "Ley 35/2006 del IRPF"', "source: [A, B]")
    config = load_versioned_yaml(_write(tmp_path, text))

    assert config.source == ("A", "B")


@pytest.mark.parametrize("key", ["version", "validity", "source", "last_reviewed"])
def test_missing_metadata(tmp_path: Path, key: str) -> None:
    lines = [line for line in VALID_YAML.splitlines() if not line.startswith(key)]
    if key == "validity":
        lines = [line for line in lines if not line.startswith("  ")]

    with pytest.raises(ConfigError, match=key):
        load_versioned_yaml(_write(tmp_path, "\n".join(lines)))


def test_empty_source(tmp_path: Path) -> None:
    text = VALID_YAML.replace('source: "Ley 35/2006 del IRPF"', "source: []")

    with pytest.raises(ConfigError, match="Invalid metadata"):
        load_versioned_yaml(_write(tmp_path, text))


def test_validity_dates_in_wrong_order(tmp_path: Path) -> None:
    text = VALID_YAML.replace("valid_to: 2025-12-31", "valid_to: 2024-12-31")

    with pytest.raises(ConfigError, match="earlier"):
        load_versioned_yaml(_write(tmp_path, text))


def test_missing_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="does not exist"):
        load_versioned_yaml(tmp_path / "missing.yaml")


def test_malformed_yaml(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_versioned_yaml(_write(tmp_path, "version: [1, 2"))


def test_yaml_that_is_not_a_mapping(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="mapping"):
        load_versioned_yaml(_write(tmp_path, "- one\n- two\n"))
