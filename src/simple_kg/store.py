# src/simple_kg/store.py
"""SQLite storage for the document-reference graph.

Behaviour is defined in docs/specs/storage.md; section numbers below refer to it.
"""

import json
import sqlite3
from collections.abc import Iterable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from types import TracebackType
from typing import Any, Self, cast

from simple_kg.extract import PdfMetadata
from simple_kg.matching import LabelOverlap, OwnId
from simple_kg.models import DocumentDetails, DocumentStatus, Reference, ReferencedIn

SCHEMA_VERSION = 1

_SCHEMA_V1 = """
CREATE TABLE settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE roots (path TEXT PRIMARY KEY, added_at TEXT NOT NULL);
CREATE TABLE documents (
    id TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('ingested', 'referenced')),
    own_labels TEXT NOT NULL DEFAULT '[]',
    path TEXT,
    title TEXT,
    author TEXT,
    created TEXT,
    modified TEXT,
    page_count INTEGER,
    own_id_fallback INTEGER NOT NULL DEFAULT 0,
    ingested_at TEXT
);
CREATE TABLE files (
    path TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL REFERENCES documents(id),
    size INTEGER NOT NULL,
    mtime_ns INTEGER NOT NULL,
    sha256 TEXT NOT NULL,
    rules_hash TEXT NOT NULL,
    present INTEGER NOT NULL DEFAULT 1,
    last_run_id INTEGER
);
CREATE INDEX files_doc_id ON files(doc_id);
CREATE TABLE edges (
    source_id TEXT NOT NULL REFERENCES documents(id),
    target_id TEXT NOT NULL REFERENCES documents(id),
    label TEXT NOT NULL,
    pages TEXT NOT NULL,
    count INTEGER NOT NULL,
    PRIMARY KEY (source_id, target_id, label)
) WITHOUT ROWID;
CREATE INDEX edges_target_id ON edges(target_id);
CREATE TABLE label_overlaps (
    source_id TEXT NOT NULL REFERENCES documents(id),
    page INTEGER NOT NULL,
    text TEXT NOT NULL,
    labels TEXT NOT NULL,
    rule_indexes TEXT NOT NULL
);
CREATE INDEX label_overlaps_source_id ON label_overlaps(source_id);
CREATE TABLE runs (
    run_id INTEGER PRIMARY KEY,
    command TEXT NOT NULL,
    root TEXT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    rules_hash TEXT,
    counts TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL CHECK (status IN ('interrupted', 'completed'))
);
CREATE TABLE run_issues (
    run_id INTEGER NOT NULL REFERENCES runs(run_id),
    path TEXT,
    kind TEXT NOT NULL,
    detail TEXT NOT NULL DEFAULT ''
);
CREATE INDEX run_issues_run_id ON run_issues(run_id);
"""

# Schema version -> script that upgrades from the previous version.
_MIGRATIONS: dict[int, str] = {1: _SCHEMA_V1}


class StoreError(RuntimeError):
    """Raised when the database cannot be used (e.g. created by a newer version)."""


@dataclass(frozen=True, slots=True)
class EdgeData:
    """One outgoing reference of a processed file.

    Attributes:
        target_id: Normalised ID of the referenced document.
        label: Rule label.
        pages: Sorted, unique 1-based pages.
        count: Total occurrences across those pages.
    """

    target_id: str
    label: str
    pages: tuple[int, ...]
    count: int


@dataclass(frozen=True, slots=True)
class ProcessedFile:
    """Everything needed to store one processed PDF (spec §4).

    Attributes:
        path: Absolute path of the PDF.
        own: The PDF's own ID and labels.
        metadata: PDF details.
        size: File size in bytes.
        mtime_ns: Modification time in nanoseconds.
        sha256: Hex SHA-256 of the file contents.
        rules_hash: Hash of the rules used.
        edges: Outgoing references.
        overlaps: Page-level label overlaps.
    """

    path: Path
    own: OwnId
    metadata: PdfMetadata
    size: int
    mtime_ns: int
    sha256: str
    rules_hash: str
    edges: list[EdgeData]
    overlaps: list[LabelOverlap]


@dataclass(frozen=True, slots=True)
class FileRecord:
    """What the database knows about one PDF file.

    Attributes:
        path: Absolute path as stored.
        doc_id: Document the file was processed as.
        size: Size in bytes when last seen.
        mtime_ns: Modification time when last seen.
        sha256: Contents hash when last processed.
        rules_hash: Rules hash used when last processed.
        present: False once an update found it missing.
    """

    path: str
    doc_id: str
    size: int
    mtime_ns: int
    sha256: str
    rules_hash: str
    present: bool


@dataclass(frozen=True, slots=True)
class RunRecord:
    """One recorded ingest/update run (spec §3 runs and run_issues).

    Attributes:
        run_id: Run number.
        command: "ingest" or "update".
        roots: Folders the run covered.
        started_at: ISO timestamp.
        finished_at: ISO timestamp, or None if the run was interrupted.
        status: "completed" or "interrupted".
        counts: Counter name to value.
        issues: (path, kind, detail) for each reported issue.
    """

    run_id: int
    command: str
    roots: tuple[str, ...]
    started_at: str
    finished_at: str | None
    status: str
    counts: dict[str, int]
    issues: list[tuple[str | None, str, str]]


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def _iso(value: datetime | None) -> str | None:
    return value.isoformat() if value else None


def _document_filter(
    query: str | None,
    status: str | None,
    label: str | None,
    *,
    min_out: int | None = None,
    max_out: int | None = None,
    min_in: int | None = None,
    max_in: int | None = None,
) -> tuple[str, list[str | int | None]]:
    """Build the WHERE clause and parameters shared by the viewer's document queries.

    The reference counts are rows of the edges table, as in the list's Out and In columns.
    """
    where = "WHERE (? IS NULL OR d.status = ?)"
    params: list[str | int | None] = [status, status]
    if query:
        escaped = query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        pattern = f"%{escaped}%"
        where += r" AND (d.id LIKE ? ESCAPE '\' OR d.title LIKE ? ESCAPE '\')"
        params += [pattern, pattern]
    if label is not None:
        where += (
            " AND (EXISTS (SELECT 1 FROM json_each(d.own_labels) WHERE value = ?)"
            " OR EXISTS (SELECT 1 FROM edges e WHERE e.target_id = d.id AND e.label = ?))"
        )
        params += [label, label]
    out_count = "(SELECT count(*) FROM edges e WHERE e.source_id = d.id)"
    in_count = "(SELECT count(*) FROM edges e WHERE e.target_id = d.id)"
    for count, op, bound in (
        (out_count, ">=", min_out),
        (out_count, "<=", max_out),
        (in_count, ">=", min_in),
        (in_count, "<=", max_in),
    ):
        if bound is not None:
            where += f" AND {count} {op} ?"
            params.append(bound)
    return where, params


class Store:
    """The SQLite file holding the graph. Use one Store per process; one writer at a time."""

    def __init__(self, path: str | Path, *, read_only: bool = False) -> None:
        """Open (creating or migrating) the database.

        Args:
            path: SQLite file path.
            read_only: Open an existing file so that no statement can change it (the viewer).

        Raises:
            StoreError: If the file was created by a newer schema version, or read_only is set
                and the file does not exist or needs upgrading.
        """
        self.path = Path(path)
        if read_only:
            if not self.path.is_file():
                raise StoreError(f"no database at {self.path}")
            uri = self.path.resolve().as_uri() + "?mode=ro"
            self._conn = sqlite3.connect(
                uri, uri=True, isolation_level=None, check_same_thread=False
            )
            self._conn.row_factory = sqlite3.Row
            if self.schema_version != SCHEMA_VERSION:
                self._conn.close()
                raise StoreError(f"{self.path} needs upgrading: run simple-kg update first")
            return
        self._conn = sqlite3.connect(self.path, isolation_level=None)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode = WAL")
        self._conn.execute("PRAGMA foreign_keys = ON")
        self._conn.execute("PRAGMA synchronous = NORMAL")
        try:
            self._migrate()
        except Exception:
            self._conn.close()
            raise

    # -- lifecycle ---------------------------------------------------------------

    def close(self) -> None:
        """Close the database connection."""
        self._conn.close()

    def __enter__(self) -> Self:
        """Return the store for use in a with-block."""
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        """Close the store."""
        self.close()

    @property
    def schema_version(self) -> int:
        """The schema version stored in PRAGMA user_version."""
        return int(self.pragma("user_version"))

    def pragma(self, name: str) -> Any:
        """Return the value of a PRAGMA (for diagnostics and tests).

        Args:
            name: PRAGMA name, e.g. "journal_mode".
        """
        if not name.isidentifier():
            raise ValueError(f"invalid pragma name: {name!r}")
        return self._conn.execute(f"PRAGMA {name}").fetchone()[0]

    def _migrate(self) -> None:
        version = self.schema_version
        if version > SCHEMA_VERSION:
            raise StoreError(
                f"{self.path} was created by a newer simple-kg (schema {version}, "
                f"this version supports {SCHEMA_VERSION}); upgrade simple-kg"
            )
        for target in range(version + 1, SCHEMA_VERSION + 1):
            self._conn.executescript(
                f"BEGIN; {_MIGRATIONS[target]} PRAGMA user_version = {target}; COMMIT;"
            )

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            yield self._conn
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        self._conn.execute("COMMIT")

    # -- settings ------------------------------------------------------------------

    def get_setting(self, key: str) -> str | None:
        """Return a stored setting, or None.

        Args:
            key: Setting name, e.g. "rules_hash".
        """
        row = self._conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return None if row is None else str(row["value"])

    def set_setting(self, key: str, value: str) -> None:
        """Store a setting.

        Args:
            key: Setting name.
            value: Setting value.
        """
        self._conn.execute(
            "INSERT INTO settings (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )

    # -- writes (spec §4, §5) ------------------------------------------------------

    def apply_file(self, processed: ProcessedFile) -> None:
        """Store one processed PDF in a single transaction (spec §4).

        Replaces the document's details, outgoing edges and page overlaps; incoming edges are not
        touched. On any error nothing changes.

        Args:
            processed: The processed file.
        """
        doc_id = processed.own.id
        meta = processed.metadata
        with self._transaction() as conn:
            old_targets = self._targets_of(doc_id)
            conn.execute(
                """
                INSERT INTO documents (id, status, own_labels, path, title, author, created,
                                       modified, page_count, own_id_fallback, ingested_at)
                VALUES (?, 'ingested', ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    status = 'ingested', own_labels = excluded.own_labels, path = excluded.path,
                    title = excluded.title, author = excluded.author, created = excluded.created,
                    modified = excluded.modified, page_count = excluded.page_count,
                    own_id_fallback = excluded.own_id_fallback, ingested_at = excluded.ingested_at
                """,
                (
                    doc_id,
                    json.dumps(list(processed.own.labels)),
                    str(processed.path),
                    meta.title,
                    meta.author,
                    _iso(meta.created),
                    _iso(meta.modified),
                    meta.page_count,
                    int(processed.own.fallback),
                    _now(),
                ),
            )
            conn.execute("DELETE FROM edges WHERE source_id = ?", (doc_id,))
            conn.execute("DELETE FROM label_overlaps WHERE source_id = ?", (doc_id,))
            conn.executemany(
                "INSERT OR IGNORE INTO documents (id, status) VALUES (?, 'referenced')",
                [(edge.target_id,) for edge in processed.edges],
            )
            conn.executemany(
                "INSERT INTO edges (source_id, target_id, label, pages, count) "
                "VALUES (?, ?, ?, ?, ?)",
                [
                    (doc_id, e.target_id, e.label, json.dumps(list(e.pages)), e.count)
                    for e in processed.edges
                ],
            )
            conn.executemany(
                "INSERT INTO label_overlaps (source_id, page, text, labels, rule_indexes) "
                "VALUES (?, ?, ?, ?, ?)",
                [
                    (doc_id, o.page, o.text, json.dumps(o.labels), json.dumps(o.rule_indexes))
                    for o in processed.overlaps
                ],
            )
            conn.execute(
                """
                INSERT INTO files (path, doc_id, size, mtime_ns, sha256, rules_hash, present)
                VALUES (?, ?, ?, ?, ?, ?, 1)
                ON CONFLICT(path) DO UPDATE SET
                    doc_id = excluded.doc_id, size = excluded.size, mtime_ns = excluded.mtime_ns,
                    sha256 = excluded.sha256, rules_hash = excluded.rules_hash, present = 1
                """,
                (
                    str(processed.path),
                    doc_id,
                    processed.size,
                    processed.mtime_ns,
                    processed.sha256,
                    processed.rules_hash,
                ),
            )
            self._delete_orphans(old_targets)

    def remove(self, doc_id: str) -> bool:
        """Remove a document's own data (spec §5 remove).

        Args:
            doc_id: Exact (already normalised) document ID.

        Returns:
            True if the document existed.
        """
        with self._transaction() as conn:
            if conn.execute("SELECT 1 FROM documents WHERE id = ?", (doc_id,)).fetchone() is None:
                return False
            old_targets = self._targets_of(doc_id)
            conn.execute("DELETE FROM edges WHERE source_id = ?", (doc_id,))
            conn.execute("DELETE FROM label_overlaps WHERE source_id = ?", (doc_id,))
            conn.execute("DELETE FROM files WHERE doc_id = ?", (doc_id,))
            conn.execute(
                """
                UPDATE documents SET status = 'referenced', own_labels = '[]', path = NULL,
                    title = NULL, author = NULL, created = NULL, modified = NULL,
                    page_count = NULL, own_id_fallback = 0, ingested_at = NULL
                WHERE id = ?
                """,
                (doc_id,),
            )
            self._delete_orphans([*old_targets, doc_id])
            return True

    def _targets_of(self, doc_id: str) -> list[str]:
        rows = self._conn.execute("SELECT target_id FROM edges WHERE source_id = ?", (doc_id,))
        return [str(row["target_id"]) for row in rows]

    def _delete_orphans(self, candidates: Iterable[str]) -> None:
        """Delete never-ingested documents with no edges, among the given candidates (§4.5)."""
        self._conn.executemany(
            """
            DELETE FROM documents
            WHERE id = ? AND status = 'referenced'
              AND NOT EXISTS (SELECT 1 FROM edges WHERE target_id = documents.id)
              AND NOT EXISTS (SELECT 1 FROM edges WHERE source_id = documents.id)
              AND NOT EXISTS (SELECT 1 FROM files WHERE doc_id = documents.id)
            """,
            [(doc_id,) for doc_id in set(candidates)],
        )

    # -- files, roots and runs (spec §5) ------------------------------------------------

    def file_record(self, path: Path) -> FileRecord | None:
        """Return what is stored about a PDF file, or None if never processed.

        Args:
            path: Absolute PDF path.
        """
        row = self._conn.execute("SELECT * FROM files WHERE path = ?", (str(path),)).fetchone()
        if row is None:
            return None
        return FileRecord(
            path=row["path"],
            doc_id=row["doc_id"],
            size=row["size"],
            mtime_ns=row["mtime_ns"],
            sha256=row["sha256"],
            rules_hash=row["rules_hash"],
            present=bool(row["present"]),
        )

    def document_path(self, doc_id: str) -> str | None:
        """Return the file last processed for a document, or None.

        Args:
            doc_id: Exact document ID.
        """
        row = self._conn.execute("SELECT path FROM documents WHERE id = ?", (doc_id,)).fetchone()
        return None if row is None or row["path"] is None else str(row["path"])

    def touch_file(self, path: Path, size: int, mtime_ns: int) -> None:
        """Record a new size/mtime for a file whose contents did not change.

        Args:
            path: Absolute PDF path.
            size: File size in bytes.
            mtime_ns: Modification time in nanoseconds.
        """
        self._conn.execute(
            "UPDATE files SET size = ?, mtime_ns = ? WHERE path = ?", (size, mtime_ns, str(path))
        )

    def restore_file(self, path: Path) -> None:
        """Mark a previously missing, unchanged file as present again.

        Args:
            path: Absolute PDF path.
        """
        with self._transaction() as conn:
            conn.execute("UPDATE files SET present = 1 WHERE path = ?", (str(path),))
            conn.execute(
                "UPDATE documents SET status = 'ingested' WHERE path = ? AND status = 'referenced'",
                (str(path),),
            )

    def mark_missing(self, path: str) -> None:
        """Mark a file as missing; its document becomes 'referenced' if this was its file.

        Args:
            path: Absolute PDF path as stored.
        """
        with self._transaction() as conn:
            conn.execute("UPDATE files SET present = 0 WHERE path = ?", (path,))
            conn.execute("UPDATE documents SET status = 'referenced' WHERE path = ?", (path,))

    def present_files(self) -> list[str]:
        """Return the paths of all files currently marked present."""
        rows = self._conn.execute("SELECT path FROM files WHERE present = 1 ORDER BY path")
        return [str(row["path"]) for row in rows]

    def stale_files(self, rules_hash: str) -> list[str]:
        """Return present files processed with different rules.

        Args:
            rules_hash: The current rules hash.
        """
        rows = self._conn.execute(
            "SELECT path FROM files WHERE present = 1 AND rules_hash != ? ORDER BY path",
            (rules_hash,),
        )
        return [str(row["path"]) for row in rows]

    def has_files(self) -> bool:
        """Return True if any PDF has been processed into this database."""
        return self._conn.execute("SELECT 1 FROM files LIMIT 1").fetchone() is not None

    def add_root(self, path: Path) -> None:
        """Record a folder as ingested.

        Args:
            path: Absolute folder (or file) path.
        """
        self._conn.execute(
            "INSERT OR IGNORE INTO roots (path, added_at) VALUES (?, ?)", (str(path), _now())
        )

    def roots(self) -> list[Path]:
        """Return every recorded root, sorted."""
        rows = self._conn.execute("SELECT path FROM roots ORDER BY path")
        return [Path(row["path"]) for row in rows]

    def start_run(self, command: str, roots: Sequence[Path], rules_hash: str) -> int:
        """Create a run record with status 'interrupted' and return its ID.

        Args:
            command: "ingest" or "update".
            roots: Folders the run covers.
            rules_hash: Rules hash in use.
        """
        cursor = self._conn.execute(
            "INSERT INTO runs (command, root, started_at, rules_hash, status) "
            "VALUES (?, ?, ?, ?, 'interrupted')",
            (command, ";".join(str(r) for r in roots), _now(), rules_hash),
        )
        return int(cursor.lastrowid or 0)

    def add_issues(self, run_id: int, issues: Iterable[tuple[str | None, str, str]]) -> None:
        """Store reportable issues for a run.

        Args:
            run_id: The run.
            issues: (path, kind, detail) tuples.
        """
        self._conn.executemany(
            "INSERT INTO run_issues (run_id, path, kind, detail) VALUES (?, ?, ?, ?)",
            [(run_id, path, kind, detail) for path, kind, detail in issues],
        )

    def finish_run(self, run_id: int, counts: Mapping[str, int]) -> None:
        """Mark a run completed with its counters.

        Args:
            run_id: The run.
            counts: Counter name to value.
        """
        self._conn.execute(
            "UPDATE runs SET finished_at = ?, counts = ?, status = 'completed' WHERE run_id = ?",
            (_now(), json.dumps(dict(counts)), run_id),
        )

    def run_status(self, run_id: int) -> tuple[str, dict[str, int]]:
        """Return a run's status and counters.

        Args:
            run_id: The run.
        """
        row = self._conn.execute(
            "SELECT status, counts FROM runs WHERE run_id = ?", (run_id,)
        ).fetchone()
        if row is None:
            raise KeyError(run_id)
        return str(row["status"]), dict(json.loads(row["counts"]))

    # -- queries ---------------------------------------------------------------------

    def references_from(self, doc_id: str, *, label: str | None = None) -> list[Reference]:
        """Return the outgoing references of a document, sorted by target then label.

        Args:
            doc_id: Exact document ID.
            label: Only this label, if given.
        """
        sql = "SELECT target_id, label, pages FROM edges WHERE source_id = ?"
        params: list[str] = [doc_id]
        if label is not None:
            sql += " AND label = ?"
            params.append(label)
        rows = self._conn.execute(sql + " ORDER BY target_id, label", params)
        return [
            Reference(row["target_id"], row["label"], tuple(json.loads(row["pages"])))
            for row in rows
        ]

    def referenced_by(self, doc_id: str, *, label: str | None = None) -> list[ReferencedIn]:
        """Return the documents referencing a document, sorted by source then label.

        Args:
            doc_id: Exact document ID.
            label: Only this label, if given.
        """
        sql = "SELECT source_id, label, pages FROM edges WHERE target_id = ?"
        params: list[str] = [doc_id]
        if label is not None:
            sql += " AND label = ?"
            params.append(label)
        rows = self._conn.execute(sql + " ORDER BY source_id, label", params)
        return [
            ReferencedIn(row["source_id"], row["label"], tuple(json.loads(row["pages"])))
            for row in rows
        ]

    def _labels(self, doc_id: str, own_labels: str) -> tuple[str, ...]:
        incoming = self._conn.execute(
            "SELECT DISTINCT label FROM edges WHERE target_id = ?", (doc_id,)
        )
        labels = set(json.loads(own_labels)) | {str(row["label"]) for row in incoming}
        return tuple(sorted(labels))

    def document(self, doc_id: str) -> DocumentDetails | None:
        """Return a document's details, or None if unknown.

        Args:
            doc_id: Exact document ID.
        """
        row = self._conn.execute("SELECT * FROM documents WHERE id = ?", (doc_id,)).fetchone()
        if row is None:
            return None
        return DocumentDetails(
            id=row["id"],
            labels=self._labels(row["id"], row["own_labels"]),
            status=cast(DocumentStatus, row["status"]),
            path=Path(row["path"]) if row["path"] else None,
            title=row["title"],
            author=row["author"],
            created=datetime.fromisoformat(row["created"]) if row["created"] else None,
            modified=datetime.fromisoformat(row["modified"]) if row["modified"] else None,
            page_count=row["page_count"],
        )

    def multi_label_documents(self) -> list[tuple[str, tuple[str, ...]]]:
        """Return document-level label overlaps: IDs seen with more than one label."""
        rows = self._conn.execute(
            """
            WITH labels(id, label) AS (
                SELECT d.id, j.value FROM documents d, json_each(d.own_labels) j
                UNION
                SELECT target_id, label FROM edges
            )
            SELECT id, json_group_array(label) AS labels FROM labels
            GROUP BY id HAVING count(*) > 1 ORDER BY id
            """
        )
        return [(str(row["id"]), tuple(sorted(json.loads(row["labels"])))) for row in rows]

    def page_overlaps(self, doc_id: str) -> list[LabelOverlap]:
        """Return the page-level label overlaps stored for a document.

        Args:
            doc_id: Exact document ID.
        """
        rows = self._conn.execute(
            "SELECT page, text, labels, rule_indexes FROM label_overlaps "
            "WHERE source_id = ? ORDER BY page, rowid",
            (doc_id,),
        )
        return [
            LabelOverlap(
                page=row["page"],
                text=row["text"],
                labels=tuple(json.loads(row["labels"])),
                rule_indexes=tuple(json.loads(row["rule_indexes"])),
            )
            for row in rows
        ]

    def all_page_overlaps(self) -> list[tuple[str, LabelOverlap]]:
        """Return every stored page-level label overlap as (source ID, overlap)."""
        rows = self._conn.execute(
            "SELECT source_id, page, text, labels, rule_indexes FROM label_overlaps "
            "ORDER BY source_id, page, rowid"
        )
        return [
            (
                str(row["source_id"]),
                LabelOverlap(
                    page=row["page"],
                    text=row["text"],
                    labels=tuple(json.loads(row["labels"])),
                    rule_indexes=tuple(json.loads(row["rule_indexes"])),
                ),
            )
            for row in rows
        ]

    def documents(
        self, *, status: str | None = None, label: str | None = None
    ) -> list[DocumentDetails]:
        """Return documents sorted by ID, optionally filtered.

        Args:
            status: Only "ingested" or only "referenced" documents.
            label: Only documents carrying this label (own or from incoming references).
        """
        sql = "SELECT id FROM documents d WHERE (? IS NULL OR status = ?)"
        params: list[str | None] = [status, status]
        if label is not None:
            sql += (
                " AND (EXISTS (SELECT 1 FROM json_each(d.own_labels) WHERE value = ?)"
                " OR EXISTS (SELECT 1 FROM edges e WHERE e.target_id = d.id AND e.label = ?))"
            )
            params += [label, label]
        rows = self._conn.execute(sql + " ORDER BY id", params).fetchall()
        return [doc for row in rows if (doc := self.document(str(row["id"]))) is not None]

    def document_page(
        self,
        *,
        query: str | None = None,
        status: str | None = None,
        label: str | None = None,
        min_out: int | None = None,
        max_out: int | None = None,
        min_in: int | None = None,
        max_in: int | None = None,
        offset: int = 0,
        limit: int = 100,
    ) -> tuple[int, list[dict[str, Any]]]:
        """Return one page of the document list for the viewer, sorted by ID.

        Args:
            query: Only documents whose ID or title contains this text (any case).
            status: Only "ingested" or only "referenced" documents.
            label: Only documents carrying this label (own or from incoming references).
            min_out: Only documents making at least this many references.
            max_out: Only documents making at most this many references.
            min_in: Only documents receiving at least this many references.
            max_in: Only documents receiving at most this many references.
            offset: Rows to skip.
            limit: Most rows to return.

        Returns:
            The number of matching documents, and for each document on the page its id,
            title, status and reference counts out and in.
        """
        where, params = _document_filter(
            query, status, label, min_out=min_out, max_out=max_out, min_in=min_in, max_in=max_in
        )
        total = int(
            self._conn.execute(f"SELECT count(*) FROM documents d {where}", params).fetchone()[0]
        )
        rows = self._conn.execute(
            "SELECT d.id, d.title, d.status,"
            " (SELECT count(*) FROM edges e WHERE e.source_id = d.id) AS n_out,"
            " (SELECT count(*) FROM edges e WHERE e.target_id = d.id) AS n_in"
            f" FROM documents d {where} ORDER BY d.id LIMIT ? OFFSET ?",
            [*params, limit, offset],
        )
        items = [
            {
                "id": str(r["id"]),
                "title": r["title"],
                "status": str(r["status"]),
                "out": int(r["n_out"]),
                "in": int(r["n_in"]),
            }
            for r in rows
        ]
        return total, items

    def document_ids(
        self,
        *,
        query: str | None = None,
        status: str | None = None,
        label: str | None = None,
        min_out: int | None = None,
        max_out: int | None = None,
        min_in: int | None = None,
        max_in: int | None = None,
    ) -> list[str]:
        """Return the ID of every document matching the viewer's list filters, sorted.

        Args:
            query: Only documents whose ID or title contains this text (any case).
            status: Only "ingested" or only "referenced" documents.
            label: Only documents carrying this label (own or from incoming references).
            min_out: Only documents making at least this many references.
            max_out: Only documents making at most this many references.
            min_in: Only documents receiving at least this many references.
            max_in: Only documents receiving at most this many references.

        Returns:
            The matching document IDs, in the same order as document_page.
        """
        where, params = _document_filter(
            query, status, label, min_out=min_out, max_out=max_out, min_in=min_in, max_in=max_in
        )
        rows = self._conn.execute(f"SELECT d.id FROM documents d {where} ORDER BY d.id", params)
        return [str(r["id"]) for r in rows]

    def reference_count_max(self) -> tuple[int, int]:
        """Return the most references any one document makes and the most it receives.

        Returns:
            (most out, most in), counted like the viewer list's Out and In columns; (0, 0)
            when there are no references.
        """
        row = self._conn.execute(
            "SELECT (SELECT max(n) FROM (SELECT count(*) AS n FROM edges GROUP BY source_id)),"
            " (SELECT max(n) FROM (SELECT count(*) AS n FROM edges GROUP BY target_id))"
        ).fetchone()
        return int(row[0] or 0), int(row[1] or 0)

    def stats(self) -> dict[str, Any]:
        """Return totals: documents by status, references, labels, overlaps and the last run."""
        conn = self._conn
        status = {
            str(row["status"]): int(row["n"])
            for row in conn.execute("SELECT status, count(*) AS n FROM documents GROUP BY status")
        }
        labels = {
            str(row["label"]): int(row["n"])
            for row in conn.execute(
                "SELECT label, count(*) AS n FROM edges GROUP BY label ORDER BY label"
            )
        }
        return {
            "documents": sum(status.values()),
            "ingested": status.get("ingested", 0),
            "referenced": status.get("referenced", 0),
            "references": sum(labels.values()),
            "labels": labels,
            "page_overlaps": conn.execute("SELECT count(*) FROM label_overlaps").fetchone()[0],
            "multi_label_documents": len(self.multi_label_documents()),
            "last_run": conn.execute("SELECT max(run_id) FROM runs").fetchone()[0],
        }

    def run_report(self, run_id: int | None = None) -> RunRecord | None:
        """Return a run with its issues; the latest run if no ID is given.

        Args:
            run_id: The run, or None for the most recent.
        """
        if run_id is None:
            row = self._conn.execute("SELECT * FROM runs ORDER BY run_id DESC LIMIT 1").fetchone()
        else:
            row = self._conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
        if row is None:
            return None
        issues = self._conn.execute(
            "SELECT path, kind, detail FROM run_issues WHERE run_id = ? ORDER BY rowid",
            (row["run_id"],),
        )
        return RunRecord(
            run_id=int(row["run_id"]),
            command=str(row["command"]),
            roots=tuple(root for root in (row["root"] or "").split(";") if root),
            started_at=str(row["started_at"]),
            finished_at=row["finished_at"],
            status=str(row["status"]),
            counts=dict(json.loads(row["counts"])),
            issues=[(r["path"], str(r["kind"]), str(r["detail"])) for r in issues],
        )

    def iter_edges(self) -> Iterator[tuple[str, str, str, tuple[int, ...], int]]:
        """Yield every reference as (source, target, label, pages, count), sorted."""
        rows = self._conn.execute(
            "SELECT source_id, target_id, label, pages, count FROM edges "
            "ORDER BY source_id, target_id, label"
        )
        for row in rows:
            yield (
                str(row["source_id"]),
                str(row["target_id"]),
                str(row["label"]),
                tuple(json.loads(row["pages"])),
                int(row["count"]),
            )

    # -- graph selection (viewer spec §3) ----------------------------------------------

    def _select(self, ids: Iterable[str]) -> None:
        """Load IDs into the temporary table temp.sel used by the selection queries."""
        conn = self._conn
        conn.execute("CREATE TEMP TABLE IF NOT EXISTS sel (id TEXT PRIMARY KEY) WITHOUT ROWID")
        conn.execute("DELETE FROM temp.sel")
        conn.executemany("INSERT OR IGNORE INTO temp.sel VALUES (?)", ((i,) for i in ids))

    @staticmethod
    def _label_filter(labels: Sequence[str] | None) -> tuple[str, list[str | None]]:
        if labels is None:
            return "", []
        return " AND e.label IN (SELECT value FROM json_each(?))", [json.dumps(list(labels))]

    def neighbours(
        self, ids: Iterable[str], *, direction: str, labels: Sequence[str] | None = None
    ) -> set[str]:
        """Return documents one reference away from any of ids.

        Args:
            ids: Starting documents.
            direction: "out" (documents they reference), "in" (documents that reference
                them) or "both".
            labels: Only follow references with these labels; None means all.
        """
        self._select(ids)
        where, params = self._label_filter(labels)
        parts: list[str] = []
        args: list[str | None] = []
        if direction in ("out", "both"):
            parts.append(
                f"SELECT e.target_id FROM edges e JOIN temp.sel s ON e.source_id = s.id{where}"
            )
            args += params
        if direction in ("in", "both"):
            parts.append(
                f"SELECT e.source_id FROM edges e JOIN temp.sel s ON e.target_id = s.id{where}"
            )
            args += params
        if not parts:
            raise ValueError(f"direction must be out, in or both, not {direction!r}")
        rows = self._conn.execute(" UNION ".join(parts), args)
        return {str(row[0]) for row in rows}

    def edges_among(
        self, ids: Iterable[str], *, labels: Sequence[str] | None = None
    ) -> list[tuple[str, str, str, tuple[int, ...], int]]:
        """Return references whose source and target are both in ids, sorted.

        Args:
            ids: The documents.
            labels: Only references with these labels; None means all.
        """
        self._select(ids)
        where, params = self._label_filter(labels)
        rows = self._conn.execute(
            "SELECT e.source_id, e.target_id, e.label, e.pages, e.count FROM edges e "
            "JOIN temp.sel a ON e.source_id = a.id JOIN temp.sel b ON e.target_id = b.id"
            f" WHERE 1 = 1{where} ORDER BY e.source_id, e.target_id, e.label",
            params,
        )
        return [(str(r[0]), str(r[1]), str(r[2]), tuple(json.loads(r[3])), int(r[4])) for r in rows]

    def reference_totals(
        self, ids: Iterable[str], *, labels: Sequence[str] | None = None
    ) -> dict[str, tuple[int, int]]:
        """Return (references out, references in) in the whole database for each ID.

        Args:
            ids: The documents.
            labels: Only count references with these labels; None means all.
        """
        self._select(ids)
        where, params = self._label_filter(labels)
        rows = self._conn.execute(
            f"SELECT s.id,"
            f" (SELECT count(*) FROM edges e WHERE e.source_id = s.id{where}),"
            f" (SELECT count(*) FROM edges e WHERE e.target_id = s.id{where})"
            " FROM temp.sel s",
            params + params,
        )
        return {str(r[0]): (int(r[1]), int(r[2])) for r in rows}
