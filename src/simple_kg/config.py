# src/simple_kg/config.py
"""Loading simple-kg.yaml: application settings plus the matching rules.

The rules keys (rules, revision_pattern, regex_timeout_seconds) are validated by
simple_kg.matching.load_rules; every other key is an application setting defined here.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from simple_kg.matching import RuleSet, load_rules

DEFAULT_CONFIG_PATH = Path("simple-kg.yaml")
DEFAULT_DB_PATH = Path("simple_kg.db")
_RULE_KEYS = frozenset({"rules", "revision_pattern", "regex_timeout_seconds"})


class ConfigError(ValueError):
    """Raised when simple-kg.yaml cannot be read or has invalid settings."""


class _AppSettings(BaseModel):
    model_config = ConfigDict(extra="forbid")

    db: Path = DEFAULT_DB_PATH
    roots: list[Path] = Field(default_factory=list)
    workers: int | None = Field(default=None, ge=1)
    file_timeout_seconds: float | None = Field(default=300.0, gt=0)


@dataclass(frozen=True, slots=True)
class Config:
    """Everything from simple-kg.yaml.

    Attributes:
        db: SQLite file; relative paths are relative to the current working directory.
        roots: PDF folders used when a command is given no folder.
        workers: Parallel PDF readers; None means one per CPU.
        file_timeout_seconds: A PDF taking longer than this is skipped and reported;
            None (null in YAML) means no limit.
        rules: The compiled matching rules.
    """

    db: Path
    roots: list[Path]
    workers: int | None
    file_timeout_seconds: float | None
    rules: RuleSet


def load_config(path: str | Path = DEFAULT_CONFIG_PATH) -> Config:
    """Read and validate a configuration file.

    Args:
        path: The YAML file; defaults to ./simple-kg.yaml.

    Returns:
        The validated configuration.

    Raises:
        ConfigError: If the file is unreadable or a setting is invalid.
        RulesError: If the rules are invalid.
    """
    try:
        data: Any = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError) as exc:
        raise ConfigError(f"cannot read config file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ConfigError(f"config file {path} must be a mapping")
    rules = load_rules({k: v for k, v in data.items() if k in _RULE_KEYS})
    try:
        settings = _AppSettings.model_validate(
            {k: v for k, v in data.items() if k not in _RULE_KEYS}
        )
    except ValidationError as exc:
        raise ConfigError(str(exc)) from exc
    return Config(
        db=settings.db,
        roots=settings.roots,
        workers=settings.workers,
        file_timeout_seconds=settings.file_timeout_seconds,
        rules=rules,
    )
