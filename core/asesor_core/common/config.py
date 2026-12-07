"""Loading of the versioned YAML files in `config/` (regulatory and tax parameters).

Every configuration YAML starts with mandatory metadata:

```yaml
version: "1"
validity:
  valid_from: 2025-01-01
  valid_to: null          # null = no known end date
source:
  - "Ley 35/2006 del IRPF, art. 66 y 76"
last_reviewed: 2026-12-07
```

Every other key is the file's own content, which each module validates.
"""

from datetime import date
from pathlib import Path
from typing import Any, Self

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

METADATA_KEYS = ("version", "validity", "source", "last_reviewed")


class ConfigError(Exception):
    """A configuration file is missing, is not valid YAML or lacks its metadata."""


class Validity(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    valid_from: date
    valid_to: date | None = None

    @model_validator(mode="after")
    def _dates_in_order(self) -> Self:
        if self.valid_to is not None and self.valid_to < self.valid_from:
            raise ValueError("'valid_to' cannot be earlier than 'valid_from'")
        return self

    def includes(self, day: date) -> bool:
        return self.valid_from <= day and (self.valid_to is None or day <= self.valid_to)


class VersionedConfig(BaseModel):
    """Common metadata of a configuration YAML plus its uninterpreted content."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    version: str = Field(min_length=1)
    validity: Validity
    source: tuple[str, ...] = Field(min_length=1)
    last_reviewed: date
    content: dict[str, Any]
    path: Path

    def is_valid_on(self, day: date) -> bool:
        return self.validity.includes(day)


def load_versioned_yaml(path: Path) -> VersionedConfig:
    """Read a configuration YAML and check its mandatory metadata.

    Raises `ConfigError` with a clear message if anything is wrong.
    """
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise ConfigError(f"Configuration file {path} does not exist") from error

    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as error:
        raise ConfigError(f"{path} is not valid YAML: {error}") from error

    if not isinstance(data, dict):
        raise ConfigError(f"{path} must contain a mapping at the top level")

    missing = [key for key in METADATA_KEYS if key not in data]
    if missing:
        raise ConfigError(f"{path} is missing mandatory metadata: {', '.join(missing)}")

    source = data["source"]
    metadata = {
        "version": str(data["version"]),
        "validity": data["validity"],
        "source": [source] if isinstance(source, str) else source,
        "last_reviewed": data["last_reviewed"],
    }
    content = {key: value for key, value in data.items() if key not in METADATA_KEYS}

    try:
        return VersionedConfig(**metadata, content=content, path=path)
    except ValidationError as error:
        raise ConfigError(f"Invalid metadata in {path}:\n{error}") from error
