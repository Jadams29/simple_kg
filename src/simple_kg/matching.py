# src/simple_kg/matching.py
"""Rules, text preparation, ID normalisation and page matching.

Behaviour is defined in docs/specs/matching.md; section numbers below refer to it.
"""

import hashlib
import json
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import regex
import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

DEFAULT_REVISION_PATTERN = r"[\s_-]+REV(?:ISION)?\b\.?\s*[A-Z0-9]{1,3}$"
UNKNOWN_LABEL = "unknown"

_LABEL_RE = regex.compile(r"^[a-z0-9_-]+$")
_DASH_CODEPOINTS = (*range(0x2010, 0x2016), 0x2212, 0xFE58, 0xFE63, 0xFF0D)
_SPACE_CODEPOINTS = (0x00A0, *range(0x2000, 0x200B), 0x202F, 0x205F, 0x3000)
_SOFT_HYPHEN = 0x00AD
_TRANSLATION: dict[int, str | None] = {
    **dict.fromkeys(_DASH_CODEPOINTS, "-"),
    **dict.fromkeys(_SPACE_CODEPOINTS, " "),
    _SOFT_HYPHEN: None,
}
_HYPHEN_BREAK = regex.compile(r"-[ \t]*(?:\r\n|\r|\n)[ \t]*")
_LINE_BREAK = regex.compile(r"[ \t]*(?:\r\n|\r|\n)[ \t]*")
_DEFAULT_REVISION = regex.compile(DEFAULT_REVISION_PATTERN)


def normalise_id(value: str, revision: regex.Pattern[str] = _DEFAULT_REVISION) -> str:
    """Normalise a document ID (spec §4). Idempotent.

    Args:
        value: Raw ID from page text, a filename or a query.
        revision: Compiled revision pattern; the default pattern if omitted.

    Returns:
        The canonical ID.
    """
    text = " ".join(value.translate(_TRANSLATION).upper().split())
    while True:
        stripped = revision.sub("", text).strip()
        if stripped == text:
            return text
        text = stripped


class RulesError(ValueError):
    """Raised when a rules file or rules value is invalid."""


class RegexRule(BaseModel):
    """One labelled pattern from the rules file (spec §2)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    label: str
    pattern: str
    ignore_case: bool = False

    @field_validator("label")
    @classmethod
    def _check_label(cls, value: str) -> str:
        if not _LABEL_RE.fullmatch(value):
            raise ValueError("label must be lowercase letters, digits, '_' or '-'")
        return value

    @field_validator("pattern")
    @classmethod
    def _check_pattern(cls, value: str) -> str:
        try:
            compiled = regex.compile(value)
        except regex.error as exc:
            raise ValueError(f"invalid regex: {exc}") from exc
        if compiled.search("") is not None:
            raise ValueError("pattern can match the empty string")
        return value


class _RulesConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rules: list[RegexRule] = Field(min_length=1)
    revision_pattern: str = DEFAULT_REVISION_PATTERN
    regex_timeout_seconds: float = Field(default=1.0, gt=0)


@dataclass(frozen=True, slots=True)
class RuleSet:
    """Validated, compiled rules plus normalisation settings."""

    rules: tuple[RegexRule, ...]
    revision_pattern: str
    regex_timeout_seconds: float
    _compiled: tuple[regex.Pattern[str], ...] = field(repr=False, compare=False)
    _revision: regex.Pattern[str] = field(repr=False, compare=False)

    @property
    def rules_hash(self) -> str:
        """SHA-256 of the canonical rules and revision pattern (spec §2)."""
        payload = {
            "rules": [rule.model_dump() for rule in self.rules],
            "revision_pattern": self.revision_pattern,
        }
        canonical = json.dumps(payload, sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def normalise(self, value: str) -> str:
        """Normalise a document ID (spec §4). Idempotent.

        Args:
            value: Raw ID from page text, a filename or a query.

        Returns:
            The canonical ID.
        """
        return normalise_id(value, self._revision)


@dataclass(frozen=True, slots=True)
class OwnId:
    """A PDF's own document ID derived from its filename (spec §5)."""

    id: str
    labels: tuple[str, ...]
    fallback: bool


@dataclass(frozen=True, slots=True)
class LabelOverlap:
    """Text on one page matched by rules with different labels (spec §6.3, §7)."""

    page: int
    text: str
    labels: tuple[str, ...]
    rule_indexes: tuple[int, ...]


@dataclass(slots=True)
class PageMatches:
    """Result of matching one page (spec §6)."""

    references: dict[tuple[str, str], int] = field(default_factory=dict)
    overlaps: list[LabelOverlap] = field(default_factory=list)
    timeouts: list[tuple[int, int]] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class _Candidate:
    start: int
    end: int
    value: str
    label: str
    rule_index: int


def load_rules(source: str | Path | Sequence[Mapping[str, Any]] | Mapping[str, Any]) -> RuleSet:
    """Load and validate rules (spec §2).

    Args:
        source: Path to a YAML file, a list of rule mappings, or a full config mapping.

    Returns:
        The compiled rule set.

    Raises:
        RulesError: If the file or any rule is invalid.
    """
    data: object
    if isinstance(source, str | Path):
        try:
            data = yaml.safe_load(Path(source).read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError) as exc:
            raise RulesError(f"cannot read rules file {source}: {exc}") from exc
    elif isinstance(source, Mapping):
        data = dict(source)
    else:
        data = {"rules": list(source)}
    if not isinstance(data, dict):
        raise RulesError("rules file must be a mapping with a 'rules' list")
    try:
        config = _RulesConfig.model_validate(data)
    except ValidationError as exc:
        raise RulesError(str(exc)) from exc
    try:
        revision = regex.compile(config.revision_pattern)
    except regex.error as exc:
        raise RulesError(f"revision_pattern: invalid regex: {exc}") from exc
    compiled = tuple(
        regex.compile(rule.pattern, regex.IGNORECASE if rule.ignore_case else 0)
        for rule in config.rules
    )
    return RuleSet(
        rules=tuple(config.rules),
        revision_pattern=config.revision_pattern,
        regex_timeout_seconds=config.regex_timeout_seconds,
        _compiled=compiled,
        _revision=revision,
    )


def prepare_text(text: str) -> str:
    """Prepare page text for matching (spec §3).

    Args:
        text: Raw text extracted from a page.

    Returns:
        Text with unified dashes/spaces, hyphenated line breaks joined and other breaks as spaces.
    """
    text = text.translate(_TRANSLATION)
    text = _HYPHEN_BREAK.sub("-", text)
    return _LINE_BREAK.sub(" ", text)


def _find_candidates(text: str, rules: RuleSet) -> tuple[list[_Candidate], list[int]]:
    candidates: list[_Candidate] = []
    timed_out: list[int] = []
    for index, (rule, pattern) in enumerate(zip(rules.rules, rules._compiled, strict=True)):
        found: list[_Candidate] = []
        try:
            for match in pattern.finditer(text, timeout=rules.regex_timeout_seconds):
                start, end = match.span()
                if start == end:
                    continue
                value = match.group("id") if "id" in pattern.groupindex else match.group()
                if value:
                    found.append(_Candidate(start, end, value, rule.label, index))
        except TimeoutError:
            timed_out.append(index)
            continue
        candidates.extend(found)
    return candidates, timed_out


def _overlaps(a: _Candidate, b: _Candidate) -> bool:
    return a.start < b.end and b.start < a.end


def _resolve_same_label(candidates: list[_Candidate]) -> list[_Candidate]:
    """Keep the longest span per label; ties go to the earlier rule, then position."""
    ordered = sorted(candidates, key=lambda c: (-(c.end - c.start), c.rule_index, c.start))
    accepted: list[_Candidate] = []
    for candidate in ordered:
        if not any(
            other.label == candidate.label and _overlaps(other, candidate) for other in accepted
        ):
            accepted.append(candidate)
    return sorted(accepted, key=lambda c: (c.start, c.rule_index))


def _label_overlaps(text: str, accepted: list[_Candidate], page: int) -> list[LabelOverlap]:
    clusters: list[list[_Candidate]] = []
    cluster_end = -1
    for candidate in accepted:  # sorted by start
        if clusters and candidate.start < cluster_end:
            clusters[-1].append(candidate)
            cluster_end = max(cluster_end, candidate.end)
        else:
            clusters.append([candidate])
            cluster_end = candidate.end
    result: list[LabelOverlap] = []
    for cluster in clusters:
        if len(cluster) < 2:
            continue
        start = min(c.start for c in cluster)
        end = max(c.end for c in cluster)
        result.append(
            LabelOverlap(
                page=page,
                text=text[start:end],
                labels=tuple(sorted({c.label for c in cluster})),
                rule_indexes=tuple(sorted({c.rule_index for c in cluster})),
            )
        )
    return result


def own_id(filename: str | Path, rules: RuleSet) -> OwnId:
    """Derive a PDF's own document ID from its filename (spec §5).

    Args:
        filename: File name or path of the PDF.
        rules: The rule set.

    Returns:
        The own ID, its labels, and whether the filename-stem fallback was used.
    """
    name = Path(filename).name
    stem = name[:-4] if name.lower().endswith(".pdf") else Path(name).stem
    candidates, _ = _find_candidates(prepare_text(stem), rules)
    ids: dict[str, set[str]] = {}
    for candidate in _resolve_same_label(candidates):
        ids.setdefault(rules.normalise(candidate.value), set()).add(candidate.label)
    ids.pop("", None)
    if len(ids) == 1:
        ((doc_id, labels),) = ids.items()
        return OwnId(doc_id, tuple(sorted(labels)), fallback=False)
    return OwnId(rules.normalise(stem), (UNKNOWN_LABEL,), fallback=True)


def match_page(text: str, rules: RuleSet, *, own: str, page: int) -> PageMatches:
    """Find the references on one page (spec §6).

    Args:
        text: Raw page text.
        rules: The rule set.
        own: The PDF's own (normalised) ID; matches equal to it are dropped.
        page: 1-based page number, recorded on overlaps and timeouts.

    Returns:
        References with per-page counts, label overlaps and rule timeouts.
    """
    prepared = prepare_text(text)
    candidates, timed_out = _find_candidates(prepared, rules)
    accepted = _resolve_same_label(candidates)
    own_normalised = rules.normalise(own)
    counts: Counter[tuple[str, str]] = Counter()
    for candidate in accepted:
        target = rules.normalise(candidate.value)
        if target and target != own_normalised:
            counts[(target, candidate.label)] += 1
    return PageMatches(
        references=dict(counts),
        overlaps=_label_overlaps(prepared, accepted, page),
        timeouts=[(page, index) for index in timed_out],
    )
