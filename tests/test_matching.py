# tests/test_matching.py
"""Tests for docs/specs/matching.md. Section numbers refer to the spec."""

from pathlib import Path
from typing import Any

import pytest
from hypothesis import given
from hypothesis import strategies as st

from simple_kg.matching import (
    LabelOverlap,
    RulesError,
    RuleSet,
    load_rules,
    match_page,
    own_id,
    prepare_text,
)

EN_DASH = "\N{EN DASH}"
MINUS = "\N{MINUS SIGN}"
NBSP = "\N{NO-BREAK SPACE}"
SOFT_HYPHEN = "\N{SOFT HYPHEN}"

SPEC_RULES: list[dict[str, Any]] = [
    {"label": "document", "pattern": r"\b\d{3}[A-Za-z]\d{4}\b"},
    {"label": "document", "pattern": r"\b[A-Za-z]{3}-\d{7}\b"},
    {"label": "dbr", "pattern": r"\bDBR-\d{7}\b", "ignore_case": True},
]


@pytest.fixture
def rules() -> RuleSet:
    return load_rules({"rules": SPEC_RULES})


# §2 Rules file -------------------------------------------------------------


def test_load_rules_from_yaml(tmp_path: Path) -> None:
    path = tmp_path / "simple-kg.yaml"
    path.write_text(
        "rules:\n"
        "  - label: document\n"
        "    pattern: '\\b\\d{3}[A-Za-z]\\d{4}\\b'\n"
        "  - label: dbr\n"
        "    pattern: '\\bDBR-\\d{7}\\b'\n",
        encoding="utf-8",
    )
    ruleset = load_rules(path)
    assert [r.label for r in ruleset.rules] == ["document", "dbr"]
    assert ruleset.regex_timeout_seconds == 1.0


def test_load_rules_from_list() -> None:
    assert len(load_rules(SPEC_RULES).rules) == 3


@pytest.mark.parametrize(
    ("rule", "message"),
    [
        ({"label": "", "pattern": "X"}, "label"),
        ({"label": "Bad Label", "pattern": "X"}, "label"),
        ({"label": "doc", "pattern": "("}, "invalid regex"),
        ({"label": "doc", "pattern": "a*"}, "empty"),
        ({"label": "doc", "pattern": "X", "colour": "red"}, "colour"),
    ],
)
def test_invalid_rules_rejected(rule: dict[str, object], message: str) -> None:
    with pytest.raises(RulesError, match=message):
        load_rules([rule])


def test_unknown_top_level_key_rejected() -> None:
    with pytest.raises(RulesError, match="nonsense"):
        load_rules({"rules": SPEC_RULES, "nonsense": 1})


def test_rules_hash_stable_and_sensitive() -> None:
    a = load_rules(SPEC_RULES).rules_hash
    assert a == load_rules(SPEC_RULES).rules_hash
    changed: list[dict[str, Any]] = [*SPEC_RULES[:2], {"label": "dbr", "pattern": r"\bDBR-\d{6}\b"}]
    assert a != load_rules(changed).rules_hash
    assert len(a) == 64


# §3 Text preparation -------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "prepared"),
    [
        (f"ABC{EN_DASH}1234567", "ABC-1234567"),
        (f"ABC{MINUS}1234567", "ABC-1234567"),
        (f"ABC{NBSP}X", "ABC X"),
        (f"AB{SOFT_HYPHEN}C", "ABC"),
        ("ref ABC-\n1234567", "ref ABC-1234567"),
        ("ref ABC- \r\n 1234567", "ref ABC-1234567"),
        ("line one\nline two", "line one line two"),
    ],
)
def test_prepare_text(raw: str, prepared: str) -> None:
    assert prepare_text(raw) == prepared


# §4 normalise ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("123a4567", "123A4567"),
        (f"ABC{EN_DASH}1234567", "ABC-1234567"),
        ("123A4567 Rev B", "123A4567"),
        ("123A4567_rev.2", "123A4567"),
        ("123A4567-REVISION C1", "123A4567"),
        ("  abc-1234567  ", "ABC-1234567"),
        ("ABC-1234567 REVIEW", "ABC-1234567 REVIEW"),
        ("123A4567REVB", "123A4567REVB"),
    ],
)
def test_normalise(rules: RuleSet, raw: str, expected: str) -> None:
    assert rules.normalise(raw) == expected


@given(st.text(max_size=40))
def test_normalise_is_idempotent(raw: str) -> None:
    ruleset = load_rules(SPEC_RULES)
    once = ruleset.normalise(raw)
    assert ruleset.normalise(once) == once


# §5 Own ID from filename ----------------------------------------------------


@pytest.mark.parametrize(
    ("filename", "doc_id", "labels", "fallback"),
    [
        ("123A4567 Rev B.pdf", "123A4567", ("document",), False),
        ("abc-1234567.PDF", "ABC-1234567", ("document",), False),
        ("123A4567 and 456B7890.pdf", "123A4567 AND 456B7890", ("unknown",), True),
        ("meeting notes.pdf", "MEETING NOTES", ("unknown",), True),
        ("DBR-1234567.pdf", "DBR-1234567", ("dbr", "document"), False),
    ],
)
def test_own_id(
    rules: RuleSet, filename: str, doc_id: str, labels: tuple[str, ...], fallback: bool
) -> None:
    result = own_id(filename, rules)
    assert (result.id, result.labels, result.fallback) == (doc_id, labels, fallback)


# §6 Matching a page ----------------------------------------------------------


def test_self_reference_dropped(rules: RuleSet) -> None:
    assert match_page("Doc 123A4567 Rev C", rules, own="123A4567", page=1).references == {}


def test_variants_counted_once_per_page(rules: RuleSet) -> None:
    text = f"see ABC-1234567, ABC{EN_DASH}1234567 and abc-1234567"
    result = match_page(text, rules, own="123A4567", page=2)
    assert result.references == {("ABC-1234567", "document"): 3}


def test_different_labels_keep_both_and_report_overlap(rules: RuleSet) -> None:
    result = match_page("DBR-1234567", rules, own="123A4567", page=3)
    assert result.references == {("DBR-1234567", "dbr"): 1, ("DBR-1234567", "document"): 1}
    assert result.overlaps == [
        LabelOverlap(page=3, text="DBR-1234567", labels=("dbr", "document"), rule_indexes=(1, 2))
    ]


def test_hyphen_line_break_joined(rules: RuleSet) -> None:
    result = match_page("ref ABC-\n1234567", rules, own="123A4567", page=4)
    assert result.references == {("ABC-1234567", "document"): 1}


def test_same_label_overlap_longest_wins() -> None:
    ruleset = load_rules(
        [
            {"label": "document", "pattern": r"\d{4}"},
            {"label": "document", "pattern": r"[A-Z]\d{4}"},
        ]
    )
    result = match_page("X1234", ruleset, own="NONE", page=1)
    assert result.references == {("X1234", "document"): 1}
    assert result.overlaps == []


def test_same_label_same_length_earlier_rule_wins() -> None:
    ruleset = load_rules(
        [
            {"label": "document", "pattern": r"(?P<id>AB)C"},
            {"label": "document", "pattern": r"A(?P<id>BC)"},
        ]
    )
    assert match_page("ABC", ruleset, own="NONE", page=1).references == {("AB", "document"): 1}


def test_named_id_group_keeps_only_group() -> None:
    ruleset = load_rules([{"label": "dbr", "pattern": r"see (?P<id>DBR-\d{7})"}])
    result = match_page("see DBR-0000042", ruleset, own="NONE", page=1)
    assert result.references == {("DBR-0000042", "dbr"): 1}


def test_ignore_case_flag() -> None:
    ruleset = load_rules([{"label": "dbr", "pattern": r"DBR-\d{7}", "ignore_case": True}])
    result = match_page("dbr-0000042", ruleset, own="NONE", page=1)
    assert result.references == {("DBR-0000042", "dbr"): 1}


@given(st.text(alphabet="ABC-0123456789 \n", max_size=60))
def test_never_returns_self_reference(text: str) -> None:
    ruleset = load_rules(SPEC_RULES)
    result = match_page(text + " ABC-1234567", ruleset, own="ABC-1234567", page=1)
    assert all(target != "ABC-1234567" for target, _ in result.references)


# §8 Timeouts -------------------------------------------------------------------


def test_regex_timeout_skips_rule_and_reports() -> None:
    ruleset = load_rules(
        {
            "rules": [
                {"label": "slow", "pattern": r"(a|aa)+b"},  # catastrophic in `regex`
                {"label": "document", "pattern": r"\b\d{3}[A-Z]\d{4}\b"},
            ],
            "regex_timeout_seconds": 0.05,
        }
    )
    result = match_page("a" * 40 + " 123A4567", ruleset, own="NONE", page=7)
    assert result.timeouts == [(7, 0)]
    assert result.references == {("123A4567", "document"): 1}
