# src/simple_kg/api.py
"""Public library API. The CLI is a thin wrapper over this module.

Method bodies are filled in by later plan steps; signatures are the contract.
"""

from pathlib import Path
from typing import Literal

from simple_kg.config import DEFAULT_DB_PATH
from simple_kg.models import DocumentDetails, Reference, ReferencedIn

__all__ = ["DEFAULT_DB_PATH", "KnowledgeGraph"]


class KnowledgeGraph:
    """A document-reference graph stored in one SQLite file."""

    def __init__(self, db_path: str | Path = DEFAULT_DB_PATH) -> None:
        """Open (or create) the graph database.

        Args:
            db_path: SQLite file; defaults to ./simple_kg.db in the current working directory.
        """
        self.db_path = Path(db_path)

    def ingest(self, root: str | Path, *, force: bool = False, reprocess: bool = False) -> None:
        """Process the PDFs under `root` and store their references.

        Args:
            root: A PDF file or a directory searched recursively for PDFs.
            force: Re-process files even if unchanged.
            reprocess: Required to re-process everything after the rules changed.
        """
        raise NotImplementedError

    def update(self, root: str | Path, *, force: bool = False, reprocess: bool = False) -> None:
        """Like `ingest`, and also mark documents whose PDF is missing under `root`.

        Args:
            root: A directory previously ingested.
            force: Re-process files even if unchanged.
            reprocess: Required to re-process everything after the rules changed.
        """
        raise NotImplementedError

    def references_from(self, doc_id: str, *, label: str | None = None) -> list[Reference]:
        """Return the documents that `doc_id` references, with pages.

        Args:
            doc_id: Document ID (normalised before lookup).
            label: Only return references with this label.

        Returns:
            References sorted by target ID.
        """
        raise NotImplementedError

    def referenced_by(self, doc_id: str, *, label: str | None = None) -> list[ReferencedIn]:
        """Return the documents that reference `doc_id`, each with its pages.

        Args:
            doc_id: Document ID (normalised before lookup).
            label: Only return references with this label.

        Returns:
            One entry per source document, sorted by source ID.
        """
        raise NotImplementedError

    def document(self, doc_id: str) -> DocumentDetails | None:
        """Return a document's details, or None if unknown.

        Args:
            doc_id: Document ID (normalised before lookup).
        """
        raise NotImplementedError

    def remove(self, doc_id: str) -> bool:
        """Delete a document and its outgoing references (manual correction).

        Args:
            doc_id: Document ID (normalised before lookup).

        Returns:
            True if a document was removed.
        """
        raise NotImplementedError

    def render_graph(
        self,
        out_path: str | Path,
        *,
        mode: Literal["2d", "3d"] = "2d",
        start: list[str] | None = None,
        hops: int = 1,
        labels: list[str] | None = None,
        max_nodes: int = 5000,
    ) -> Path:
        """Write a self-contained interactive HTML view of (part of) the graph.

        Args:
            out_path: HTML file to write.
            mode: "2d" (force-graph) or "3d" (3d-force-graph).
            start: Documents to centre on; None means the whole graph up to `max_nodes`.
            hops: How many reference steps out from `start` to include.
            labels: Only include these labels.
            max_nodes: Cap on nodes written; a warning is logged when exceeded.

        Returns:
            The written path.
        """
        raise NotImplementedError
