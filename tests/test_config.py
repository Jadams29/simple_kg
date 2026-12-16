# tests/test_config.py
"""Tests for simple-kg.yaml loading (rules + application settings)."""

from pathlib import Path

import pytest

from simple_kg.config import DEFAULT_DB_PATH, ConfigError, load_config
from simple_kg.matching import RulesError

RULES_YAML = "rules:\n  - label: document\n    pattern: '\\b\\d{3}[A-Za-z]\\d{4}\\b'\n"


def write(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "simple-kg.yaml"
    path.write_text(text, encoding="utf-8")
    return path


def test_defaults(tmp_path: Path) -> None:
    config = load_config(write(tmp_path, RULES_YAML))
    assert config.db == DEFAULT_DB_PATH
    assert config.roots == []
    assert config.workers is None
    assert config.file_timeout_seconds == 300.0
    assert [r.label for r in config.rules.rules] == ["document"]


def test_full_config(tmp_path: Path) -> None:
    text = RULES_YAML + (
        "regex_timeout_seconds: 2\n"
        "db: data/refs.db\n"
        "roots: [pdfs, more/pdfs]\n"
        "workers: 4\n"
        "file_timeout_seconds: 60\n"
    )
    config = load_config(write(tmp_path, text))
    assert config.db == Path("data/refs.db")
    assert config.roots == [Path("pdfs"), Path("more/pdfs")]
    assert (config.workers, config.file_timeout_seconds) == (4, 60.0)
    assert config.rules.regex_timeout_seconds == 2.0


@pytest.mark.parametrize(
    ("extra", "message"),
    [
        ("colour: red\n", "colour"),
        ("workers: 0\n", "workers"),
        ("file_timeout_seconds: -1\n", "file_timeout"),
    ],
)
def test_invalid_settings(tmp_path: Path, extra: str, message: str) -> None:
    with pytest.raises(ConfigError, match=message):
        load_config(write(tmp_path, RULES_YAML + extra))


def test_invalid_rules_raise_rules_error(tmp_path: Path) -> None:
    with pytest.raises(RulesError, match="label"):
        load_config(write(tmp_path, "rules:\n  - label: Bad Label\n    pattern: X\n"))


def test_missing_or_non_mapping_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read"):
        load_config(tmp_path / "nope.yaml")
    with pytest.raises(ConfigError, match="mapping"):
        load_config(write(tmp_path, "- just a list\n"))
