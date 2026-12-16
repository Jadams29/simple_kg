# src/simple_kg/extract.py
"""Page-by-page text and metadata extraction with PyMuPDF.

Password-protected and corrupt PDFs are not errors: they come back as SkippedPdf so a run can
report and ignore them. Line-end hyphens are deliberately kept (no TEXT_DEHYPHENATE) so IDs such
as "ABC-" + newline + "1234567" can be rejoined by simple_kg.matching.prepare_text.
"""

from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

import pymupdf
import regex

# Corrupt files are expected input here; keep MuPDF's own messages off stderr.
pymupdf.TOOLS.mupdf_display_errors(False)
pymupdf.TOOLS.mupdf_display_warnings(False)

# Default text flags, but expand ligatures (fi, fl, ...) so they match plain-letter patterns.
_TEXT_FLAGS = pymupdf.TEXTFLAGS_TEXT & ~pymupdf.TEXT_PRESERVE_LIGATURES

_PDF_DATE = regex.compile(
    r"^(?:D:)?(\d{4})(\d{2})?(\d{2})?(\d{2})?(\d{2})?(\d{2})?"
    r"(?:(Z)(?:00'?00'?)?|([+-])(\d{2})'?(\d{2})?'?)?$"
)

SkipReason = Literal["password_protected", "corrupt", "unreadable", "timeout", "error"]


@dataclass(frozen=True, slots=True)
class PdfMetadata:
    """Document details read from the PDF.

    Attributes:
        title: Title metadata, or None if blank.
        author: Author metadata, or None if blank.
        created: Creation date, or None if missing or unparseable.
        modified: Modification date, or None if missing or unparseable.
        page_count: Number of pages.
    """

    title: str | None
    author: str | None
    created: datetime | None
    modified: datetime | None
    page_count: int


@dataclass(frozen=True, slots=True)
class ExtractedPdf:
    """A successfully read PDF.

    Attributes:
        path: The PDF file.
        pages: Text of each page; index 0 is page 1.
        metadata: Document details.
    """

    path: Path
    pages: tuple[str, ...]
    metadata: PdfMetadata


@dataclass(frozen=True, slots=True)
class SkippedPdf:
    """A PDF that was ignored, and why.

    Attributes:
        path: The PDF file.
        reason: "password_protected", "corrupt", "unreadable", or (set by the pipeline)
            "timeout" / "error" when the reader process ran too long or failed.
        detail: Underlying error message, for the run report.
    """

    path: Path
    reason: SkipReason
    detail: str = field(default="", compare=False)


def parse_pdf_date(value: str) -> datetime | None:
    """Parse a PDF date string such as "D:20240102030405+01'00'".

    Args:
        value: Raw date from PDF metadata.

    Returns:
        A datetime (timezone-aware when the string has an offset), or None if blank or invalid.
    """
    match = _PDF_DATE.match(value.strip())
    if not match:
        return None
    year, month, day, hour, minute, second, zulu, sign, tz_hour, tz_minute = match.groups()
    tzinfo: timezone | None = None
    if zulu:
        tzinfo = UTC
    elif sign:
        offset = timedelta(hours=int(tz_hour), minutes=int(tz_minute or 0))
        tzinfo = timezone(-offset if sign == "-" else offset)
    try:
        return datetime(
            int(year),
            int(month or 1),
            int(day or 1),
            int(hour or 0),
            int(minute or 0),
            int(second or 0),
            tzinfo=tzinfo,
        )
    except ValueError:
        return None


def _clean(value: object) -> str | None:
    text = str(value or "").strip()
    return text or None


def extract_pdf(path: str | Path) -> ExtractedPdf | SkippedPdf:
    """Read every page's text and the document metadata.

    Args:
        path: The PDF file.

    Returns:
        ExtractedPdf on success; SkippedPdf for password-protected, corrupt or unreadable files.
    """
    pdf_path = Path(path)
    if not pdf_path.is_file():
        return SkippedPdf(pdf_path, "unreadable", "file not found")
    try:
        doc = pymupdf.open(pdf_path, filetype="pdf")
    except (RuntimeError, ValueError) as exc:
        return SkippedPdf(pdf_path, "corrupt", str(exc))
    except OSError as exc:
        return SkippedPdf(pdf_path, "unreadable", str(exc))
    with doc:
        if doc.needs_pass:
            return SkippedPdf(pdf_path, "password_protected")
        if doc.page_count == 0:
            return SkippedPdf(pdf_path, "corrupt", "no pages")
        try:
            pages = tuple(
                doc.load_page(number).get_text("text", flags=_TEXT_FLAGS)
                for number in range(doc.page_count)
            )
        except (RuntimeError, ValueError) as exc:
            return SkippedPdf(pdf_path, "corrupt", str(exc))
        meta = doc.metadata or {}
        metadata = PdfMetadata(
            title=_clean(meta.get("title")),
            author=_clean(meta.get("author")),
            created=parse_pdf_date(str(meta.get("creationDate") or "")),
            modified=parse_pdf_date(str(meta.get("modDate") or "")),
            page_count=doc.page_count,
        )
    return ExtractedPdf(pdf_path, pages, metadata)
