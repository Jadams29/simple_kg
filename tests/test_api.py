# tests/test_api.py
"""Tests for the Python API in docs/specs/api-cli.md §3 and the exports in §5."""

import csv
import json
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path

import pytest

from simple_kg import KnowledgeGraph
from simple_kg.config import ConfigError, load_config
from simple_kg.models import Reference, ReferencedIn
from tests.conftest import MakePdf

CONFIG = (
    "rules:\n"
    "  - label: document\n"
    "    pattern: '\\b\\d{3}[A-Za-z]\\d{4}\\b'\n"
    "  - label: dbr\n"
    "    pattern: '\\bDBR-\\d{7}\\b'\n"
    "workers: 1\n"
    "file_timeout_seconds: null\n"
    "roots: [pdfs]\n"
)
A, B, C, DBR = "111A1111", "222B2222", "333C3333", "DBR-0000042"
GRAPHML = "{http://graphml.graphdrawing.org/xmlns}"


@pytest.fixture
def project(tmp_path: Path, make_pdf: MakePdf, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "simple-kg.yaml").write_text(CONFIG, encoding="utf-8")
    pdfs = tmp_path / "pdfs"
    make_pdf(f"{A}.pdf", [f"cites {B}", "x", f"{B} and {DBR}"], title="Pump", directory=pdfs)
    make_pdf(f"{C}.pdf", [f"cites {A}"], directory=pdfs)
    return tmp_path


@pytest.fixture
def kg(project: Path) -> Iterator[KnowledgeGraph]:
    with KnowledgeGraph.from_config() as graph:
        assert graph.ingest().processed == 2
        yield graph


def test_database_in_working_directory(kg: KnowledgeGraph, project: Path) -> None:
    assert (project / "simple_kg.db").exists()


def test_queries_normalise_typed_ids(kg: KnowledgeGraph) -> None:
    assert kg.references_from(A.lower()) == [
        Reference(B, "document", (1, 3)),
        Reference(DBR, "dbr", (3,)),
    ]
    assert kg.references_from(A, label="dbr") == [Reference(DBR, "dbr", (3,))]
    assert kg.referenced_by(f" {B.lower()} ") == [ReferencedIn(A, "document", (1, 3))]
    assert kg.references_from("999Z9999") == []


def test_document_details(kg: KnowledgeGraph) -> None:
    a = kg.document(A)
    assert a is not None and (a.title, a.status, a.page_count) == ("Pump", "ingested", 3)
    assert kg.document("999Z9999") is None


def test_documents_filters(kg: KnowledgeGraph) -> None:
    assert [d.id for d in kg.documents()] == [A, B, C, DBR]
    assert [d.id for d in kg.documents(status="referenced")] == [B, DBR]
    assert [d.id for d in kg.documents(label="dbr")] == [DBR]


def test_stats(kg: KnowledgeGraph) -> None:
    stats = kg.stats()
    assert (stats["documents"], stats["ingested"], stats["referenced"]) == (4, 2, 2)
    assert stats["references"] == 3
    assert stats["labels"] == {"dbr": 1, "document": 2}
    assert (stats["page_overlaps"], stats["multi_label_documents"]) == (0, 0)


def test_report_of_last_run(kg: KnowledgeGraph) -> None:
    report = kg.report()
    assert report is not None
    assert (report.command, report.status, report.counts["processed"]) == ("ingest", "completed", 2)
    assert report.issues == []
    assert kg.report(999) is None


def test_update_uses_config_roots_then_recorded_roots(kg: KnowledgeGraph, project: Path) -> None:
    assert kg.update().unchanged == 2
    rules = load_config(project / "simple-kg.yaml").rules
    with KnowledgeGraph(project / "simple_kg.db", rules=rules) as no_roots:
        assert no_roots.update().unchanged == 2


def test_ingest_needs_rules_and_a_folder(project: Path) -> None:
    with (
        KnowledgeGraph(project / "other.db") as no_rules,
        pytest.raises(ConfigError, match="rules"),
    ):
        no_rules.ingest("pdfs")
    rules = load_config(project / "simple-kg.yaml").rules
    with KnowledgeGraph(project / "other.db", rules=rules) as no_roots:
        with pytest.raises(ConfigError, match="folder"):
            no_roots.ingest()
        with pytest.raises(ConfigError, match="update"):
            no_roots.update()


def test_check_is_a_dry_run(kg: KnowledgeGraph, project: Path, make_pdf: MakePdf) -> None:
    result = kg.check(project / "pdfs" / f"{A}.pdf")
    assert result.own.id == A and result.skipped is None
    assert len(result.pages) == 3
    assert result.pages[2].references == {(B, "document"): 1, (DBR, "dbr"): 1}
    locked = make_pdf("444D4444.pdf", ["x"], password="pw", directory=project)
    assert kg.check(locked).skipped is not None
    assert kg.document("444D4444") is None


def test_overlaps_empty(kg: KnowledgeGraph) -> None:
    report = kg.overlaps()
    assert (report.pages, report.documents) == ([], [])


def test_remove(kg: KnowledgeGraph) -> None:
    assert kg.remove(A.lower()) is True
    a = kg.document(A)
    assert a is not None and a.status == "referenced"  # C still cites A
    assert kg.remove("999Z9999") is False


def test_export_csv(kg: KnowledgeGraph, project: Path) -> None:
    out = kg.export(project / "out" / "edges.csv")
    with out.open(encoding="utf-8", newline="") as handle:
        rows = list(csv.DictReader(handle))
    assert rows[0] == {
        "source_id": A,
        "target_id": B,
        "label": "document",
        "pages": "1;3",
        "count": "2",
    }
    assert len(rows) == 3


def test_export_graphml(kg: KnowledgeGraph, project: Path) -> None:
    out = kg.export(project / "graph.graphml")
    graph = ET.parse(out).getroot().find(f"{GRAPHML}graph")
    assert graph is not None
    nodes = graph.findall(f"{GRAPHML}node")
    edges = graph.findall(f"{GRAPHML}edge")
    assert [n.get("id") for n in nodes] == [A, B, C, DBR]
    assert len(edges) == 3
    a_data = {d.get("key"): d.text for d in nodes[0].findall(f"{GRAPHML}data")}
    assert a_data["n_status"] == "ingested" and a_data["n_title"] == "Pump"


def test_export_json_and_format_override(kg: KnowledgeGraph, project: Path) -> None:
    out = kg.export(project / "graph.txt", format="json")
    data = json.loads(out.read_text(encoding="utf-8"))
    assert [n["id"] for n in data["nodes"]] == [A, B, C, DBR]
    assert data["edges"][0] == {
        "source": A,
        "target": B,
        "label": "document",
        "pages": [1, 3],
        "count": 2,
    }
    with pytest.raises(ValueError, match="format"):
        kg.export(project / "graph.txt")
