# src/simple_kg/api.py
"""Public library API (docs/specs/api-cli.md §3). The CLI is a thin wrapper over this module."""

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from types import TracebackType
from typing import Any, Literal, Self

from simple_kg.config import DEFAULT_CONFIG_PATH, DEFAULT_DB_PATH, ConfigError, load_config
from simple_kg.export import export_graph
from simple_kg.extract import SkippedPdf, extract_pdf
from simple_kg.matching import (
    LabelOverlap,
    OwnId,
    PageMatches,
    RuleSet,
    match_page,
    normalise_id,
    own_id,
)
from simple_kg.models import DocumentDetails, Reference, ReferencedIn
from simple_kg.pipeline import Command, Progress, RunSummary, run_pipeline
from simple_kg.store import RunRecord, Store, StoreError
from simple_kg.viewer import (
    DEFAULT_MAX_NODES,
    Direction,
    GraphView,
    Mode,
    select_graph,
    write_html,
)


class UnknownDocumentError(LookupError):
    """Raised when a document ID is not in the database."""


__all__ = [
    "DEFAULT_DB_PATH",
    "CheckResult",
    "KnowledgeGraph",
    "OverlapReport",
    "UnknownDocumentError",
    "check_pdf",
]

DEFAULT_FILE_TIMEOUT_SECONDS = 300.0

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class CheckResult:
    """Dry-run result for one PDF (nothing is stored).

    Attributes:
        path: The PDF.
        own: The ID taken from its filename.
        skipped: Why the PDF could not be read, or None.
        pages: Matches for each page, in page order.
    """

    path: Path
    own: OwnId
    skipped: SkippedPdf | None
    pages: tuple[PageMatches, ...]


@dataclass(frozen=True, slots=True)
class OverlapReport:
    """Label overlaps across the database.

    Attributes:
        pages: (source document, overlap) for text matched by rules with different labels.
        documents: (document, labels) for IDs seen with more than one label.
    """

    pages: list[tuple[str, LabelOverlap]]
    documents: list[tuple[str, tuple[str, ...]]]


def check_pdf(pdf_path: str | Path, rules: RuleSet) -> CheckResult:
    """Read and match one PDF without storing anything (to test rules).

    Args:
        pdf_path: The PDF.
        rules: The rule set.
    """
    path = Path(pdf_path)
    own = own_id(path, rules)
    extracted = extract_pdf(path)
    if isinstance(extracted, SkippedPdf):
        return CheckResult(path, own, extracted, ())
    pages = tuple(
        match_page(text, rules, own=own.id, page=number)
        for number, text in enumerate(extracted.pages, start=1)
    )
    return CheckResult(path, own, None, pages)


class KnowledgeGraph:
    """A document-reference graph stored in one SQLite file.

    Use as a context manager, or call close() when done.
    """

    def __init__(
        self,
        db_path: str | Path = DEFAULT_DB_PATH,
        *,
        rules: RuleSet | None = None,
        roots: list[str | Path] | None = None,
        workers: int | None = None,
        file_timeout: float | None = DEFAULT_FILE_TIMEOUT_SECONDS,
        must_exist: bool = False,
    ) -> None:
        """Open (or create) the graph database.

        Args:
            db_path: SQLite file; defaults to ./simple_kg.db in the current working directory.
            rules: Matching rules; needed by ingest, update and check.
            roots: Folders used when ingest/update are given none.
            workers: Parallel PDF readers; None means one per CPU.
            file_timeout: Seconds before a PDF is skipped as "timeout"; None means no limit.
            must_exist: Raise StoreError instead of creating a missing database.

        Raises:
            StoreError: If must_exist is set and there is no database file.
        """
        self.db_path = Path(db_path)
        if must_exist and not self.db_path.exists():
            raise StoreError(f"no database at {self.db_path} (run ingest first, or pass --db)")
        self.rules = rules
        self.roots = [Path(root) for root in roots or []]
        self.workers = workers
        self.file_timeout = file_timeout
        self._store = Store(self.db_path)

    @classmethod
    def from_config(
        cls,
        config_path: str | Path | None = None,
        *,
        db_path: str | Path | None = None,
        must_exist: bool = False,
    ) -> Self:
        """Open the graph described by a simple-kg.yaml file.

        Args:
            config_path: The config file; None uses ./simple-kg.yaml if it exists, else no
                config (queries still work, ingest/update/check need rules).
            db_path: Overrides the config's db.
            must_exist: Raise StoreError instead of creating a missing database.

        Raises:
            ConfigError: If the config file cannot be read or is invalid.
            RulesError: If its rules are invalid.
        """
        if config_path is None and not Path(DEFAULT_CONFIG_PATH).exists():
            return cls(db_path if db_path is not None else DEFAULT_DB_PATH, must_exist=must_exist)
        config = load_config(config_path if config_path is not None else DEFAULT_CONFIG_PATH)
        return cls(
            db_path if db_path is not None else config.db,
            rules=config.rules,
            roots=list(config.roots),
            workers=config.workers,
            file_timeout=config.file_timeout_seconds,
            must_exist=must_exist,
        )

    def close(self) -> None:
        """Close the database."""
        self._store.close()

    def __enter__(self) -> Self:
        """Return the graph itself."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Close the database."""
        self.close()

    # -- building -----------------------------------------------------------------------

    def ingest(
        self,
        *roots: str | Path,
        force: bool = False,
        reprocess: bool = False,
        workers: int | None = None,
        file_timeout: float | None = None,
        progress: Progress | None = None,
    ) -> RunSummary:
        """Process new and changed PDFs under the given folders and store their references.

        Args:
            *roots: Folders (searched recursively); none means the config's roots.
            force: Re-process files even if unchanged.
            reprocess: Allow, and apply, a change of rules.
            workers: Parallel readers for this run; None uses the graph's setting.
            file_timeout: Per-file time limit for this run; None uses the graph's setting.
            progress: Called as progress(done, total) after each file.

        Returns:
            The run summary; skipped PDFs are listed there, not raised.

        Raises:
            ConfigError: If there are no rules or no folder.
            RulesChangedError: If the rules changed and reprocess is False.
            FileNotFoundError: If a folder does not exist.
        """
        return self._run("ingest", roots, force, reprocess, workers, file_timeout, progress)

    def update(
        self,
        *roots: str | Path,
        force: bool = False,
        reprocess: bool = False,
        workers: int | None = None,
        file_timeout: float | None = None,
        progress: Progress | None = None,
    ) -> RunSummary:
        """Like ingest, and also mark documents whose PDF has gone as "referenced".

        Args:
            *roots: Folders; none means the config's roots, else every recorded root.
            force: Re-process files even if unchanged.
            reprocess: Allow, and apply, a change of rules.
            workers: Parallel readers for this run; None uses the graph's setting.
            file_timeout: Per-file time limit for this run; None uses the graph's setting.
            progress: Called as progress(done, total) after each file.

        Returns:
            The run summary.

        Raises:
            ConfigError: If there are no rules or no folder.
            RulesChangedError: If the rules changed and reprocess is False.
            FileNotFoundError: If a folder does not exist.
        """
        return self._run("update", roots, force, reprocess, workers, file_timeout, progress)

    def _run(
        self,
        command: Command,
        roots: tuple[str | Path, ...],
        force: bool,
        reprocess: bool,
        workers: int | None,
        file_timeout: float | None,
        progress: Progress | None,
    ) -> RunSummary:
        rules = self._require_rules(command)
        chosen = [Path(root) for root in roots] or self.roots
        if not chosen and command == "update":
            chosen = self._store.roots()
        if not chosen:
            hint = (
                "and no folder has been ingested yet"
                if command == "update"
                else "and simple-kg.yaml lists no roots"
            )
            raise ConfigError(f"{command}: no folder given {hint}")
        return run_pipeline(
            self._store,
            rules,
            chosen,
            command=command,
            force=force,
            reprocess=reprocess,
            workers=workers or self.workers or os.cpu_count() or 1,
            file_timeout=file_timeout if file_timeout is not None else self.file_timeout,
            progress=progress,
        )

    def _require_rules(self, command: str) -> RuleSet:
        if self.rules is None:
            raise ConfigError(
                f"{command} needs matching rules: create simple-kg.yaml or pass rules="
            )
        return self.rules

    # -- queries ------------------------------------------------------------------------

    def normalise(self, doc_id: str) -> str:
        """Return the canonical form of a typed document ID (uppercase, no revision)."""
        return self.rules.normalise(doc_id) if self.rules else normalise_id(doc_id)

    def references_from(self, doc_id: str, *, label: str | None = None) -> list[Reference]:
        """Return the documents that doc_id references, with pages.

        Args:
            doc_id: Document ID (normalised before lookup).
            label: Only return references with this label.

        Returns:
            References sorted by target ID; empty for an unknown ID.
        """
        return self._store.references_from(self.normalise(doc_id), label=label)

    def referenced_by(self, doc_id: str, *, label: str | None = None) -> list[ReferencedIn]:
        """Return the documents that reference doc_id, each with its pages.

        Args:
            doc_id: Document ID (normalised before lookup).
            label: Only return references with this label.

        Returns:
            One entry per source document and label, sorted by source ID.
        """
        return self._store.referenced_by(self.normalise(doc_id), label=label)

    def document(self, doc_id: str) -> DocumentDetails | None:
        """Return a document's details, or None if unknown.

        Args:
            doc_id: Document ID (normalised before lookup).
        """
        return self._store.document(self.normalise(doc_id))

    def documents(
        self,
        *,
        status: Literal["ingested", "referenced"] | None = None,
        label: str | None = None,
    ) -> list[DocumentDetails]:
        """Return documents sorted by ID.

        Args:
            status: Only ingested, or only referenced-only, documents.
            label: Only documents carrying this label.
        """
        return self._store.documents(status=status, label=label)

    def overlaps(self) -> OverlapReport:
        """Return page-level and document-level label overlaps."""
        return OverlapReport(self._store.all_page_overlaps(), self._store.multi_label_documents())

    def stats(self) -> dict[str, Any]:
        """Return totals: documents by status, references, labels, overlaps and the last run."""
        return self._store.stats()

    def report(self, run_id: int | None = None) -> RunRecord | None:
        """Return a recorded run and its issues; the latest run if no ID is given.

        Args:
            run_id: The run number.
        """
        return self._store.run_report(run_id)

    def check(self, pdf_path: str | Path) -> CheckResult:
        """Read and match one PDF without storing anything (to test rules).

        Args:
            pdf_path: The PDF.

        Raises:
            ConfigError: If there are no rules.
        """
        return check_pdf(pdf_path, self._require_rules("check"))

    # -- maintenance and output ---------------------------------------------------------

    def export(self, out_path: str | Path, *, format: str | None = None) -> Path:
        """Export the whole graph.

        Args:
            out_path: Output file.
            format: "csv", "graphml" or "json"; None picks it from the extension.

        Returns:
            The written path.
        """
        return export_graph(self._store, Path(out_path), format)

    def remove(self, doc_id: str) -> bool:
        """Delete a document and its outgoing references (manual correction).

        A document that other documents still reference stays, as "referenced".

        Args:
            doc_id: Document ID (normalised before lookup).

        Returns:
            True if the document existed.
        """
        return self._store.remove(self.normalise(doc_id))

    def graph_view(
        self,
        start: list[str],
        *,
        hops: int = 1,
        direction: Direction = "both",
        labels: list[str] | None = None,
        max_nodes: int = DEFAULT_MAX_NODES,
    ) -> GraphView:
        """Choose the documents and references to draw around the start documents.

        Args:
            start: Document IDs to centre on (normalised before lookup).
            hops: Reference steps out from the start documents.
            direction: Follow references made ("out"), received ("in"), or "both".
            labels: Only follow and draw references with these labels; None means all.
            max_nodes: Most documents to include.

        Raises:
            ValueError: If start is empty.
            UnknownDocumentError: If a start ID is not in the database.
        """
        if not start:
            raise ValueError("give at least one start document")
        ids = list(dict.fromkeys(self.normalise(doc) for doc in start))
        for doc in ids:
            if self._store.document(doc) is None:
                raise UnknownDocumentError(f"unknown document {doc}")
        return select_graph(
            self._store, ids, hops=hops, direction=direction, labels=labels, max_nodes=max_nodes
        )

    def render_graph(
        self,
        out_path: str | Path,
        start: list[str],
        *,
        hops: int = 1,
        direction: Direction = "both",
        labels: list[str] | None = None,
        mode: Mode = "2d",
        max_nodes: int = DEFAULT_MAX_NODES,
    ) -> Path:
        """Write an interactive 2D or 3D HTML file of the graph around the start documents.

        The file contains only that graph, works offline and can be given to anyone.

        Args:
            out_path: HTML file to write.
            start: Document IDs to centre on (normalised before lookup).
            hops: Reference steps out from the start documents.
            direction: Follow references made ("out"), received ("in"), or "both".
            labels: Only follow and draw references with these labels; None means all.
            mode: "2d" (force-graph) or "3d" (3d-force-graph).
            max_nodes: Most documents to include; a warning is logged when some are left out.

        Returns:
            The written path.

        Raises:
            ValueError: If start is empty or mode is invalid.
            UnknownDocumentError: If a start ID is not in the database.
        """
        view = self.graph_view(
            start, hops=hops, direction=direction, labels=labels, max_nodes=max_nodes
        )
        if view.left_out:
            _log.warning(
                "%d documents within reach were left out (max_nodes=%d)", view.left_out, max_nodes
            )
        return write_html(view, Path(out_path), mode=mode, source=self.db_path)
