# tests/test_viewer.py
"""Tests for the graph viewer in docs/specs/viewer.md."""

import hashlib
from collections.abc import Iterator
from importlib.resources import files
from pathlib import Path

import pytest

from simple_kg import KnowledgeGraph
from simple_kg.api import UnknownDocumentError
from simple_kg.viewer import GraphView
from tests.conftest import MakePdf
from tests.test_api import CONFIG

A, B, C, D, E, DBR = "111A1111", "222B2222", "333C3333", "444D4444", "555E5555", "DBR-0000042"

LIBRARIES = [
    (
        "force-graph.min.js",
        "// Version 1.52.1 force-graph",
        "dd7ed6871d5d715c1bf3d06281a652c9c77e613f445f31a48778e6ec07f46173",
    ),
    (
        "3d-force-graph.min.js",
        "// Version 1.81.0 3d-force-graph",
        "3e0376d80761f15157840d08f7d2c76a2e4a2b5564f6b6bb8bb0770206d9e176",
    ),
]


@pytest.mark.parametrize(("name", "header", "sha256"), LIBRARIES)
def test_libraries_ship_byte_exact(name: str, header: str, sha256: str) -> None:
    data = files("simple_kg").joinpath("viewer", "assets", name).read_bytes()
    assert data.startswith(header.encode())
    assert hashlib.sha256(data).hexdigest() == sha256


def test_licences_ship_with_libraries() -> None:
    assets = files("simple_kg").joinpath("viewer", "assets")
    for name in ("LICENSE-force-graph.txt", "LICENSE-3d-force-graph.txt", "THIRD_PARTY_NOTICES.md"):
        assert "MIT" in assets.joinpath(name).read_text(encoding="utf-8")


# -- graph selection (spec §3) -----------------------------------------------------------
# E -> C -> A -> B -> D, and A -> DBR (label dbr). Pages: A cites B on p.1, DBR on p.3.


@pytest.fixture
def kg(
    tmp_path: Path, make_pdf: MakePdf, monkeypatch: pytest.MonkeyPatch
) -> Iterator[KnowledgeGraph]:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "simple-kg.yaml").write_text(CONFIG, encoding="utf-8")
    pdfs = tmp_path / "pdfs"
    make_pdf(f"{A}.pdf", [f"cites {B}", "x", f"see {DBR}"], title="Pump", directory=pdfs)
    make_pdf(f"{B}.pdf", [f"cites {D}"], directory=pdfs)
    make_pdf(f"{C}.pdf", [f"cites {A}"], directory=pdfs)
    make_pdf(f"{E}.pdf", [f"cites {C}"], directory=pdfs)
    with KnowledgeGraph.from_config() as graph:
        graph.ingest()
        yield graph


def ids(view: GraphView) -> list[str]:
    return [node["id"] for node in view.nodes]


def links(view: GraphView) -> list[tuple[str, str, str]]:
    return [(link["source"], link["target"], link["label"]) for link in view.links]


def test_one_step_both_directions(kg: KnowledgeGraph) -> None:
    view = kg.graph_view([A.lower()])
    assert ids(view) == [A, B, C, DBR]
    assert links(view) == [(A, B, "document"), (A, DBR, "dbr"), (C, A, "document")]
    assert view.left_out == 0


def test_directions(kg: KnowledgeGraph) -> None:
    assert ids(kg.graph_view([A], direction="out")) == [A, B, DBR]
    assert ids(kg.graph_view([A], direction="in")) == [A, C]


def test_more_hops_and_zero_hops(kg: KnowledgeGraph) -> None:
    assert ids(kg.graph_view([A], hops=2)) == [A, B, C, D, E, DBR]  # IDs sort as text
    zero = kg.graph_view([A, D], hops=0)
    assert ids(zero) == [A, D]
    assert zero.links == []


def test_label_filter(kg: KnowledgeGraph) -> None:
    view = kg.graph_view([A], labels=["document"])
    assert ids(view) == [A, B, C]
    assert links(view) == [(A, B, "document"), (C, A, "document")]


def test_cap_keeps_start_then_nearest_most_connected(kg: KnowledgeGraph) -> None:
    view = kg.graph_view([A], hops=2, max_nodes=2)
    assert ids(view) == [A, B]
    assert view.left_out == 4


def test_node_details_and_totals(kg: KnowledgeGraph) -> None:
    view = kg.graph_view([A], hops=0)
    node = view.nodes[0]
    assert (node["id"], node["title"], node["status"], node["start"]) == (
        A,
        "Pump",
        "ingested",
        True,
    )
    assert (node["out_total"], node["in_total"]) == (2, 1)
    link = kg.graph_view([A]).links[0]
    assert (link["pages"], link["count"]) == ([1], 1)


def test_unknown_start_is_an_error(kg: KnowledgeGraph) -> None:
    with pytest.raises(UnknownDocumentError, match="999Z9999"):
        kg.graph_view(["999Z9999"])
    with pytest.raises(ValueError, match="start"):
        kg.graph_view([])
