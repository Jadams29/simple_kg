# tests/test_serve.py
"""Tests for the local viewer server in docs/specs/viewer.md §3."""

import sqlite3
from collections.abc import Iterator
from pathlib import Path

import pytest

from simple_kg import KnowledgeGraph
from simple_kg.store import Store, StoreError
from simple_kg.viewer import filter_view, select_graph
from tests.test_viewer import DBR, A, B, C, D, E, ids, kg, links

__all__ = ["kg"]  # the fixture is imported for use here


@pytest.fixture
def store(kg: KnowledgeGraph) -> Iterator[Store]:
    kg.close()
    with Store(kg.db_path, read_only=True) as read_only:
        yield read_only


# -- read-only store ------------------------------------------------------------------------


def test_read_only_store_refuses_writes(store: Store) -> None:
    with pytest.raises(sqlite3.OperationalError, match="readonly"):
        store.set_setting("x", "y")


def test_read_only_store_still_selects_graphs(store: Store) -> None:
    assert ids(select_graph(store, [A])) == [A, B, C, DBR]


def test_read_only_store_needs_an_existing_file(tmp_path: Path) -> None:
    with pytest.raises(StoreError, match="no database"):
        Store(tmp_path / "missing.db", read_only=True)
    assert not (tmp_path / "missing.db").exists()


# -- document list --------------------------------------------------------------------------


def page_ids(store: Store, **kwargs: object) -> tuple[int, list[str]]:
    total, items = store.document_page(**kwargs)  # type: ignore[arg-type]
    return total, [item["id"] for item in items]


def test_document_page_lists_all_sorted(store: Store) -> None:
    total, items = store.document_page()
    assert total == 6
    assert [item["id"] for item in items] == [A, B, C, D, E, DBR]
    assert items[0] == {"id": A, "title": "Pump", "status": "ingested", "out": 2, "in": 1}


def test_document_page_pages(store: Store) -> None:
    assert page_ids(store, offset=2, limit=2) == (6, [C, D])


def test_document_page_search_matches_id_or_title_ignoring_case(store: Store) -> None:
    assert page_ids(store, query="pump") == (1, [A])
    assert page_ids(store, query="dbr-00") == (1, [DBR])
    assert page_ids(store, query="%") == (0, [])  # wildcards are literal


def test_document_page_filters(store: Store) -> None:
    assert page_ids(store, status="referenced") == (2, [D, DBR])
    assert page_ids(store, label="dbr") == (1, [DBR])


# -- export filters (what is drawn) -------------------------------------------------------------


def test_filter_view_hides_labels_and_statuses(store: Store) -> None:
    view = select_graph(store, [A])
    no_dbr = filter_view(view, hide_labels={"dbr"})
    assert ids(no_dbr) == [A, B, C, DBR]
    assert links(no_dbr) == [(A, B, "document"), (C, A, "document")]
    assert ids(filter_view(view, hide_labels={"dbr"}, hide_unconnected=True)) == [A, B, C]
    no_ref = filter_view(view, hide_status={"referenced"})
    assert ids(no_ref) == [A, B, C]
    assert (A, DBR, "dbr") not in links(no_ref)


def test_filter_view_keeps_start_documents_when_hiding_unconnected(store: Store) -> None:
    view = select_graph(store, [A, D], hops=0)
    assert ids(filter_view(view, hide_unconnected=True)) == [A, D]
