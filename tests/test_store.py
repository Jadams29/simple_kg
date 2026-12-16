# tests/test_store.py
"""Store-level tests for docs/specs/storage.md (scenarios 1-3, 10, 11 and §2-§4)."""

import sqlite3
from datetime import datetime
from pathlib import Path

import pytest

from simple_kg.extract import PdfMetadata
from simple_kg.matching import LabelOverlap, OwnId
from simple_kg.models import Reference, ReferencedIn
from simple_kg.store import SCHEMA_VERSION, EdgeData, ProcessedFile, Store, StoreError


def processed(
    tmp_path: Path,
    own: str,
    refs: dict[tuple[str, str], list[int]],
    *,
    name: str | None = None,
    labels: tuple[str, ...] = ("document",),
    overlaps: list[LabelOverlap] | None = None,
    title: str = "Title",
) -> ProcessedFile:
    return ProcessedFile(
        path=(tmp_path / (name or f"{own}.pdf")).resolve(),
        own=OwnId(own, labels, fallback=False),
        metadata=PdfMetadata(
            title=title,
            author="Synthetic",
            created=datetime(2024, 1, 2, 3, 4, 5),
            modified=None,
            page_count=10,
        ),
        size=100,
        mtime_ns=1,
        sha256="0" * 64,
        rules_hash="h1",
        edges=[
            EdgeData(target, label, tuple(sorted(pages)), len(pages))
            for (target, label), pages in refs.items()
        ],
        overlaps=overlaps or [],
    )


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "simple_kg.db")


def ids(store: Store) -> set[str]:
    return set(store.document_ids())


# §2 Database file ---------------------------------------------------------------


def test_new_database_has_schema_version_and_pragmas(tmp_path: Path) -> None:
    db = tmp_path / "simple_kg.db"
    with Store(db) as s:
        assert s.schema_version == SCHEMA_VERSION
        assert s.pragma("journal_mode") == "wal"
        assert s.pragma("foreign_keys") == 1
    assert db.exists()


def test_newer_database_is_refused(tmp_path: Path) -> None:
    db = tmp_path / "simple_kg.db"
    Store(db).close()
    with sqlite3.connect(db) as conn:
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION + 1}")
    with pytest.raises(StoreError, match="newer"):
        Store(db)


def test_settings_round_trip(store: Store) -> None:
    assert store.get_setting("rules_hash") is None
    store.set_setting("rules_hash", "abc")
    assert store.get_setting("rules_hash") == "abc"


# §4 + §6 scenarios ----------------------------------------------------------------


def test_scenario_1_first_ingest(store: Store, tmp_path: Path) -> None:
    store.apply_file(processed(tmp_path, "A", {("B", "document"): [3, 7]}))
    assert store.references_from("A") == [Reference("B", "document", (3, 7))]
    assert store.referenced_by("B") == [ReferencedIn("A", "document", (3, 7))]
    a = store.document("A")
    b = store.document("B")
    assert a is not None and b is not None
    assert (a.status, a.labels, a.title, a.page_count) == ("ingested", ("document",), "Title", 10)
    assert a.path == (tmp_path / "A.pdf").resolve()
    assert a.created == datetime(2024, 1, 2, 3, 4, 5)
    assert (b.status, b.labels, b.path, b.title) == ("referenced", ("document",), None, None)


def test_scenario_2_incoming_reference(store: Store, tmp_path: Path) -> None:
    store.apply_file(processed(tmp_path, "A", {("B", "document"): [3, 7]}))
    store.apply_file(processed(tmp_path, "C", {("A", "document"): [1]}))
    assert store.referenced_by("A") == [ReferencedIn("C", "document", (1,))]
    assert store.references_from("A") == [Reference("B", "document", (3, 7))]


def test_scenario_3_reprocess_replaces_outgoing_and_deletes_orphan(
    store: Store, tmp_path: Path
) -> None:
    store.apply_file(processed(tmp_path, "A", {("B", "document"): [3, 7]}))
    store.apply_file(processed(tmp_path, "C", {("A", "document"): [1]}))
    store.apply_file(processed(tmp_path, "A", {("D", "document"): [2]}, title="New"))
    assert store.references_from("A") == [Reference("D", "document", (2,))]
    assert store.referenced_by("A") == [ReferencedIn("C", "document", (1,))]
    assert ids(store) == {"A", "C", "D"}  # B was an orphan
    a = store.document("A")
    assert a is not None and a.title == "New"


def test_ingested_document_is_never_an_orphan(store: Store, tmp_path: Path) -> None:
    store.apply_file(processed(tmp_path, "A", {}))
    assert ids(store) == {"A"}


def test_scenario_10_same_id_from_another_file_replaces(store: Store, tmp_path: Path) -> None:
    store.apply_file(processed(tmp_path, "A", {("B", "document"): [1]}))
    other = processed(tmp_path / "other", "A", {("E", "document"): [4]}, name="A Rev B.pdf")
    store.apply_file(other)
    assert store.references_from("A") == [Reference("E", "document", (4,))]
    a = store.document("A")
    assert a is not None and a.path == other.path


def test_scenario_11_remove_keeps_referenced_node(store: Store, tmp_path: Path) -> None:
    store.apply_file(processed(tmp_path, "A", {("B", "document"): [3]}))
    store.apply_file(processed(tmp_path, "C", {("A", "document"): [1]}))
    assert store.remove("A") is True
    assert store.references_from("A") == []
    a = store.document("A")
    assert a is not None
    assert (a.status, a.path, a.title) == ("referenced", None, None)
    assert ids(store) == {"A", "C"}  # B orphaned and deleted


def test_remove_unreferenced_deletes_row(store: Store, tmp_path: Path) -> None:
    store.apply_file(processed(tmp_path, "A", {("B", "document"): [3]}))
    assert store.remove("A") is True
    assert ids(store) == set()
    assert store.remove("A") is False


def test_label_filter_and_multiple_labels(store: Store, tmp_path: Path) -> None:
    store.apply_file(processed(tmp_path, "A", {("DBR-1", "dbr"): [3], ("DBR-1", "document"): [3]}))
    assert store.references_from("A", label="dbr") == [Reference("DBR-1", "dbr", (3,))]
    d = store.document("DBR-1")
    assert d is not None and d.labels == ("dbr", "document")
    assert store.multi_label_documents() == [("DBR-1", ("dbr", "document"))]


def test_page_overlaps_stored_and_replaced(store: Store, tmp_path: Path) -> None:
    overlap = LabelOverlap(page=3, text="DBR-1", labels=("dbr", "document"), rule_indexes=(1, 2))
    store.apply_file(processed(tmp_path, "A", {}, overlaps=[overlap]))
    assert store.page_overlaps("A") == [overlap]
    store.apply_file(processed(tmp_path, "A", {}))
    assert store.page_overlaps("A") == []


def test_failed_apply_leaves_previous_data(store: Store, tmp_path: Path) -> None:
    store.apply_file(processed(tmp_path, "A", {("B", "document"): [3]}))
    bad = processed(tmp_path, "A", {("D", "document"): [1]})
    bad.edges.append(EdgeData("E", None, (1,), 1))  # type: ignore[arg-type]  # NOT NULL label
    with pytest.raises(sqlite3.IntegrityError):
        store.apply_file(bad)
    assert store.references_from("A") == [Reference("B", "document", (3,))]
    assert ids(store) == {"A", "B"}
