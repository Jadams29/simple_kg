# tests/test_viewer.py
"""Tests for the graph viewer in docs/specs/viewer.md."""

import hashlib
import json
import logging
import re
from collections.abc import Iterator
from importlib.resources import files
from pathlib import Path

import pytest

from simple_kg import KnowledgeGraph
from simple_kg.api import UnknownDocumentError
from simple_kg.viewer import GraphView, asset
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


# -- standalone HTML (spec §4) -----------------------------------------------------------

DATA_RE = re.compile(r'<script id="graph-data" type="application/json">(.*?)</script>', re.S)
HEADERS = {"2d": "// Version 1.52.1 force-graph", "3d": "// Version 1.81.0 3d-force-graph"}


def embedded(page: str) -> dict[str, object]:
    match = DATA_RE.search(page)
    assert match is not None
    data: dict[str, object] = json.loads(match.group(1))
    return data


def test_file_holds_only_the_drawn_graph(kg: KnowledgeGraph, tmp_path: Path) -> None:
    page = kg.render_graph(tmp_path / "a.html", [A], hops=0).read_text(encoding="utf-8")
    data = embedded(page)
    assert [n["id"] for n in data["nodes"]] == [A]  # type: ignore[attr-defined]
    assert data["links"] == []
    for other in (B, C, D, E, DBR):
        assert other not in page


def test_file_matches_the_view(kg: KnowledgeGraph, tmp_path: Path) -> None:
    view = kg.graph_view([A], hops=2, max_nodes=3)
    data = embedded(
        kg.render_graph(tmp_path / "a.html", [A], hops=2, max_nodes=3).read_text("utf-8")
    )
    assert (data["nodes"], data["links"], data["left_out"]) == (view.nodes, view.links, 3)


@pytest.mark.parametrize("mode", ["2d", "3d"])
def test_file_has_only_its_own_library(kg: KnowledgeGraph, tmp_path: Path, mode: str) -> None:
    page = kg.render_graph(tmp_path / "g.html", [A], mode=mode).read_text(encoding="utf-8")  # type: ignore[arg-type]
    other = "3d" if mode == "2d" else "2d"
    assert HEADERS[mode] in page
    assert HEADERS[other] not in page
    assert f'mode: "{mode}"' in page
    assert re.search(r"__(TITLE|CSS|LIBRARY|DATA|APP|MODE)__", page) is None


def test_file_is_offline_and_escaped(
    tmp_path: Path, make_pdf: MakePdf, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "simple-kg.yaml").write_text(CONFIG, encoding="utf-8")
    title = '</script><script>alert(1)</script> & "x"'
    make_pdf(f"{A}.pdf", ["nothing"], title=title, directory=tmp_path / "pdfs")
    with KnowledgeGraph.from_config() as graph:
        graph.ingest()
        page = graph.render_graph("out/g.html", [A]).read_text(encoding="utf-8")
    assert "<script>alert(1)" not in page
    assert embedded(page)["nodes"][0]["title"] == title  # type: ignore[index]
    assert "connect-src 'none'" in page
    assert re.search(r"<(script|img|iframe)[^>]+src=", page) is None
    assert "<link" not in page


def test_page_code_cannot_end_its_script_element() -> None:
    for name in ("graph.js", "graph.css", "force-graph.min.js", "3d-force-graph.min.js"):
        assert "</script" not in asset(name).lower()


def test_capped_file_logs_warning(
    kg: KnowledgeGraph, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    with caplog.at_level(logging.WARNING):
        kg.render_graph(tmp_path / "g.html", [A], hops=2, max_nodes=2)
    assert "4 documents within reach were left out" in caplog.text


def test_bad_mode(kg: KnowledgeGraph, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="mode"):
        kg.render_graph(tmp_path / "g.html", [A], mode="4d")  # type: ignore[arg-type]
