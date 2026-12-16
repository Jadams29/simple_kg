# src/simple_kg/models.py
"""Public result types returned by the query API."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Literal

DocumentStatus = Literal["ingested", "referenced"]


@dataclass(frozen=True, slots=True)
class Reference:
    """An outgoing reference: the source document mentions `target_id` on `pages`.

    Attributes:
        target_id: Normalised ID of the referenced document.
        label: Rule label the reference was matched with (e.g. "document", "dbr").
        pages: Sorted 1-based page numbers in the source document.
    """

    target_id: str
    label: str
    pages: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class ReferencedIn:
    """An incoming reference: `source_id` mentions the queried document on `pages`.

    Attributes:
        source_id: Normalised ID of the document containing the reference.
        label: Rule label the reference was matched with.
        pages: Sorted 1-based page numbers in the source document.
    """

    source_id: str
    label: str
    pages: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class DocumentDetails:
    """A document node and, when ingested, its PDF metadata.

    Attributes:
        id: Normalised document ID.
        labels: Rule labels the document has been seen with (normally one).
        status: "ingested" if its PDF is present, otherwise "referenced".
        path: Path of the PDF last processed for this ID, if any.
        title: PDF title metadata, if any.
        author: PDF author metadata, if any.
        created: PDF creation date, if any.
        modified: PDF modification date, if any.
        page_count: Number of pages, if ingested.
    """

    id: str
    labels: tuple[str, ...]
    status: DocumentStatus
    path: Path | None = None
    title: str | None = None
    author: str | None = None
    created: datetime | None = None
    modified: datetime | None = None
    page_count: int | None = None
