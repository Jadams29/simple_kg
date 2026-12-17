# tests/test_serve.py
"""Tests for the local viewer server in docs/specs/viewer.md §3."""

import hashlib
import http.client
import json
import sqlite3
import threading
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from simple_kg import KnowledgeGraph
from simple_kg.store import Store, StoreError
from simple_kg.viewer import filter_view, select_graph
from simple_kg.viewer.server import make_server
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


def test_document_ids_lists_every_match_with_the_page_filters(store: Store) -> None:
    assert store.document_ids() == [A, B, C, D, E, DBR]
    assert store.document_ids(status="referenced") == [D, DBR]
    assert store.document_ids(query="pump") == [A]
    assert store.document_ids(label="dbr") == [DBR]
    assert store.document_ids(query="%") == []


def test_document_page_filters_by_reference_counts(store: Store) -> None:
    # Out/in: A 2/1, B 1/1, C 1/1, D 0/1, E 1/0, DBR 0/1.
    assert page_ids(store, min_out=1) == (4, [A, B, C, E])
    assert page_ids(store, min_out=2) == (1, [A])
    assert page_ids(store, max_out=0) == (2, [D, DBR])
    assert page_ids(store, max_in=0) == (1, [E])
    assert page_ids(store, min_out=1, max_out=1, min_in=1) == (2, [B, C])
    assert page_ids(store, min_in=1, max_out=0, status="referenced") == (2, [D, DBR])
    assert page_ids(store, min_out=3) == (0, [])


def test_document_ids_filters_by_reference_counts(store: Store) -> None:
    assert store.document_ids(min_out=1, max_out=1, min_in=1) == [B, C]
    assert store.document_ids(max_in=0) == [E]


def test_reference_count_max(store: Store) -> None:
    assert store.reference_count_max() == (2, 1)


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


# -- the server ---------------------------------------------------------------------------------


class Client:
    """Talks to a running viewer server."""

    def __init__(self, port: int) -> None:
        self.port = port

    def get(
        self, path: str, *, host: str | None = None, method: str = "GET"
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.putrequest(method, path, skip_host=True)
        conn.putheader("Host", host if host is not None else f"127.0.0.1:{self.port}")
        conn.endheaders()
        response = conn.getresponse()
        body = response.read()
        conn.close()
        return response.status, {k.lower(): v for k, v in response.getheaders()}, body

    def json(self, path: str) -> tuple[int, Any]:
        status, _, body = self.get(path)
        return status, json.loads(body)

    def post(
        self, path: str, form: str, *, content_type: str = "application/x-www-form-urlencoded"
    ) -> tuple[int, dict[str, str], bytes]:
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": f"127.0.0.1:{self.port}", "Content-Type": content_type}
        conn.request("POST", path, body=form.encode(), headers=headers)
        response = conn.getresponse()
        body = response.read()
        conn.close()
        return response.status, {k.lower(): v for k, v in response.getheaders()}, body


@pytest.fixture
def client(kg: KnowledgeGraph) -> Iterator[Client]:
    kg.close()
    server = make_server(kg.db_path, port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield Client(server.server_address[1])
    finally:
        server.shutdown()
        server.server_close()


def test_page_and_assets(client: Client) -> None:
    status, headers, body = client.get("/")
    assert status == 200
    assert headers["content-type"].startswith("text/html")
    assert "content-security-policy" in headers
    assert "form-action 'self'" in headers["content-security-policy"]  # Export HTML posts a form
    assert b"/assets/viewer.js" in body
    status, headers, body = client.get("/assets/graph.js")
    assert (status, headers["content-type"]) == (200, "text/javascript; charset=utf-8")
    assert client.get("/assets/force-graph.min.js")[0] == 200
    assert client.get("/assets/3d-force-graph.min.js")[0] == 200
    assert client.get("/assets/../__init__.py")[0] == 404
    assert client.get("/assets/export.html")[0] == 404
    assert client.get("/nothing")[0] == 404


def test_info(client: Client) -> None:
    status, info = client.json("/api/info")
    assert status == 200
    assert info == {
        "database": "simple_kg.db",
        "documents": 6,
        "labels": ["dbr", "document"],
        "max_out": 2,
        "max_in": 1,
    }


def test_documents(client: Client) -> None:
    status, page = client.json("/api/documents?q=pump")
    assert (status, page["total"], [d["id"] for d in page["items"]]) == (200, 1, [A])
    _, page = client.json("/api/documents?offset=2&limit=2&status=ingested")
    assert (page["total"], [d["id"] for d in page["items"]]) == (4, [C, E])
    _, page = client.json("/api/documents?label=dbr")
    assert [d["id"] for d in page["items"]] == [DBR]
    assert client.get("/api/documents?limit=x")[0] == 400
    assert client.get("/api/documents?status=other")[0] == 400


def test_documents_filter_by_reference_counts(client: Client) -> None:
    _, page = client.json("/api/documents?min_out=1&max_out=1&min_in=1")
    assert [d["id"] for d in page["items"]] == [B, C]
    _, page = client.json("/api/documents?max_in=0&min_out=")  # an empty bound is no bound
    assert [d["id"] for d in page["items"]] == [E]
    _, body = client.json("/api/document-ids?min_out=2")
    assert body == {"ids": [A]}
    for bad in ("min_out=x", "max_in=-1", "min_in=1.5"):
        assert client.get(f"/api/documents?{bad}")[0] == 400
        assert client.get(f"/api/document-ids?{bad}")[0] == 400


def test_graph(client: Client) -> None:
    status, graph = client.json(f"/api/graph?start={A.lower()}")
    assert status == 200
    assert [n["id"] for n in graph["nodes"]] == [A, B, C, DBR]
    assert graph["left_out"] == 0
    assert graph["meta"]["source"] == "simple_kg.db"
    _, graph = client.json(f"/api/graph?start={A}&direction=out&label=document")
    assert [n["id"] for n in graph["nodes"]] == [A, B]
    _, graph = client.json(f"/api/graph?start={A}&start={D}&hops=0")
    assert [n["id"] for n in graph["nodes"]] == [A, D]


def test_document_ids(client: Client) -> None:
    status, body = client.json("/api/document-ids")
    assert (status, body) == (200, {"ids": [A, B, C, D, E, DBR]})
    _, body = client.json("/api/document-ids?status=ingested&q=p")
    assert body == {"ids": [A]}
    _, body = client.json("/api/document-ids?label=dbr")
    assert body == {"ids": [DBR]}
    assert client.get("/api/document-ids?status=other")[0] == 400


def test_graph_by_post_takes_the_selection_from_the_body(client: Client) -> None:
    status, _, body = client.post("/api/graph", f"start={A}&start={D}&hops=0")
    assert status == 200
    assert [n["id"] for n in json.loads(body)["nodes"]] == [A, D]
    many = "&".join(f"start={A}" for _ in range(8000))  # well past the 64 KB URL limit
    status, _, body = client.post("/api/graph", many + "&hops=0")
    assert (status, [n["id"] for n in json.loads(body)["nodes"]]) == (200, [A])
    assert client.post("/api/graph", "hops=1")[0] == 400


def test_export_by_post(client: Client) -> None:
    status, headers, body = client.post("/api/export", f"start={A}&mode=2d")
    assert status == 200
    assert headers["content-disposition"] == f'attachment; filename="simple-kg-2d-{A}.html"'
    assert A in body.decode()


def test_post_is_refused_elsewhere_and_for_other_bodies(client: Client) -> None:
    for path in ("/", "/api/info", "/api/documents", "/api/document-ids", "/assets/graph.js"):
        assert client.post(path, "")[0] == 405
    assert client.post("/api/graph", f"start={A}", content_type="application/json")[0] == 415
    conn = http.client.HTTPConnection("127.0.0.1", client.port, timeout=10)
    conn.putrequest("POST", "/api/graph", skip_host=True)
    conn.putheader("Host", f"127.0.0.1:{client.port}")
    conn.putheader("Content-Type", "application/x-www-form-urlencoded")
    conn.putheader("Content-Length", str(8 * 1024 * 1024 + 1))
    conn.endheaders()  # the body is never sent: the server answers from the header alone
    assert conn.getresponse().status == 413
    conn.close()


def test_graph_errors(client: Client) -> None:
    status, error = client.json("/api/graph?start=999Z9999")
    assert (status, error) == (404, {"error": "unknown document 999Z9999"})
    assert client.get("/api/graph")[0] == 400
    assert client.get(f"/api/graph?start={A}&direction=sideways")[0] == 400
    assert client.get(f"/api/graph?start={A}&hops=-1")[0] == 400
    assert client.get(f"/api/graph?start={A}&hops=11")[0] == 400


def test_export_holds_exactly_the_drawn_graph(client: Client) -> None:
    path = f"/api/export?start={A}&mode=3d&hide_status=referenced"
    status, headers, body = client.get(path)
    assert status == 200
    assert headers["content-disposition"] == (f'attachment; filename="simple-kg-3d-{A}.html"')
    page = body.decode()
    assert "// Version 1.81.0 3d-force-graph" in page
    assert "force-graph.min" not in page
    for doc in (A, B, C):
        assert doc in page
    for doc in (D, E, DBR):
        assert doc not in page
    assert client.get(f"/api/export?start={A}&mode=4d")[0] == 400


def test_refuses_other_hosts(client: Client) -> None:
    assert client.get("/", host="evil.example")[0] == 403
    assert client.get("/api/info", host=f"evil.example:{client.port}")[0] == 403
    assert client.get("/", host=f"localhost:{client.port}")[0] == 200
    assert client.get("/", host="")[0] == 403


def test_never_changes_the_database(kg: KnowledgeGraph, client: Client) -> None:
    before = hashlib.sha256(kg.db_path.read_bytes()).hexdigest()
    for method in ("PUT", "DELETE", "PATCH"):
        assert client.get("/api/graph", method=method)[0] == 405
    client.get(f"/api/graph?start={A}&hops=3")
    client.post("/api/graph", f"start={A}&hops=3")
    client.get(f"/api/export?start={A}")
    client.post("/api/export", f"start={A}")
    client.get("/api/document-ids")
    client.get("/api/documents?q=a")
    assert hashlib.sha256(kg.db_path.read_bytes()).hexdigest() == before
