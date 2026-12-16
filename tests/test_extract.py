# tests/test_extract.py
"""Tests for page text and metadata extraction (plan step 3)."""

from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from simple_kg.extract import ExtractedPdf, SkippedPdf, extract_pdf, parse_pdf_date
from simple_kg.matching import load_rules, match_page
from tests.conftest import MakePdf

PLUS_1 = timezone(timedelta(hours=1))
MINUS_5_30 = timezone(-timedelta(hours=5, minutes=30))


def test_extracts_pages_and_metadata(make_pdf: MakePdf) -> None:
    path = make_pdf(
        "123A4567.pdf",
        ["Page one cites ABC-1234567.", "Page two cites DBR-0000042."],
        title="  Pump spec ",
        author="Synthetic",
        created="D:20240102030405+01'00'",
        modified="D:20250607",
    )
    result = extract_pdf(path)
    assert isinstance(result, ExtractedPdf)
    assert result.path == path
    assert len(result.pages) == 2
    assert "ABC-1234567" in result.pages[0]
    assert "DBR-0000042" in result.pages[1]
    meta = result.metadata
    assert meta.title == "Pump spec"
    assert meta.author == "Synthetic"
    assert meta.page_count == 2
    assert meta.created == datetime(2024, 1, 2, 3, 4, 5, tzinfo=PLUS_1)
    assert meta.modified == datetime(2025, 6, 7)


def test_blank_metadata_is_none(make_pdf: MakePdf) -> None:
    result = extract_pdf(make_pdf("blank.pdf", ["text"]))
    assert isinstance(result, ExtractedPdf)
    assert (result.metadata.title, result.metadata.author) == (None, None)


def test_password_protected_is_skipped(make_pdf: MakePdf) -> None:
    path = make_pdf("secret.pdf", ["hidden ABC-1234567"], password="s3cret")
    result = extract_pdf(path)
    assert result == SkippedPdf(path=path, reason="password_protected")


@pytest.mark.parametrize("content", [b"", b"this is not a pdf", b"%PDF-1.7\n\x00\x01garbage"])
def test_corrupt_file_is_skipped(tmp_path: Path, content: bytes) -> None:
    path = tmp_path / "broken.pdf"
    path.write_bytes(content)
    result = extract_pdf(path)
    assert isinstance(result, SkippedPdf)
    assert result.reason == "corrupt"


def test_missing_file_is_skipped(tmp_path: Path) -> None:
    result = extract_pdf(tmp_path / "gone.pdf")
    assert isinstance(result, SkippedPdf)
    assert result.reason == "unreadable"


def test_line_end_hyphen_survives_extraction(make_pdf: MakePdf) -> None:
    path = make_pdf("456B7890.pdf", ["see document ABC-\n1234567 for details"])
    result = extract_pdf(path)
    assert isinstance(result, ExtractedPdf)
    rules = load_rules([{"label": "document", "pattern": r"\b[A-Z]{3}-\d{7}\b"}])
    matches = match_page(result.pages[0], rules, own="456B7890", page=1)
    assert matches.references == {("ABC-1234567", "document"): 1}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("D:20240102030405+01'00'", datetime(2024, 1, 2, 3, 4, 5, tzinfo=PLUS_1)),
        ("D:20240102030405-05'30'", datetime(2024, 1, 2, 3, 4, 5, tzinfo=MINUS_5_30)),
        ("D:20240102030405Z", datetime(2024, 1, 2, 3, 4, 5, tzinfo=UTC)),
        ("D:2024", datetime(2024, 1, 1)),
        ("20240102", datetime(2024, 1, 2)),
        ("", None),
        ("yesterday", None),
        ("D:20241399", None),
    ],
)
def test_parse_pdf_date(raw: str, expected: datetime | None) -> None:
    assert parse_pdf_date(raw) == expected
