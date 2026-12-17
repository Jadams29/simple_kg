# tests/test_scaffold.py
"""Step 1 checks: package imports, CLI runs, fixture PDFs round-trip."""

from pathlib import Path

import pymupdf
import pytest
from typer.testing import CliRunner

import simple_kg
from simple_kg.api import DEFAULT_DB_PATH, KnowledgeGraph
from simple_kg.cli import app
from tests.conftest import MakePdf


def test_public_api_exports() -> None:
    assert set(simple_kg.__all__) >= {"KnowledgeGraph", "Reference", "ReferencedIn"}
    assert simple_kg.__version__ == "0.1.0"


def test_default_db_is_in_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    with KnowledgeGraph() as kg:
        assert kg.db_path == DEFAULT_DB_PATH
    assert (tmp_path / DEFAULT_DB_PATH).exists()
    assert not DEFAULT_DB_PATH.is_absolute()


def test_unimplemented_methods_raise(tmp_path: Path) -> None:
    with KnowledgeGraph(tmp_path / "db.sqlite") as kg, pytest.raises(NotImplementedError):
        kg.render_graph(tmp_path / "g.html")


def test_cli_version() -> None:
    result = CliRunner().invoke(app, ["--version"])
    assert result.exit_code == 0
    assert result.stdout.strip() == simple_kg.__version__


def test_make_pdf_round_trip(make_pdf: MakePdf) -> None:
    path: Path = make_pdf(
        "123A4567 Rev B.pdf",
        ["See ABC-1234567 here.", "Page two cites DBR-0000042."],
        title="Pump spec",
        author="Synthetic",
    )
    with pymupdf.open(path) as doc:
        assert doc.page_count == 2
        assert "ABC-1234567" in doc[0].get_text()
        assert "DBR-0000042" in doc[1].get_text()
        assert doc.metadata["title"] == "Pump spec"
