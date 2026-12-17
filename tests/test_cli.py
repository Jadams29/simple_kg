# tests/test_cli.py
"""Tests for the command line in docs/specs/api-cli.md §4-§6."""

import json
import socket
from pathlib import Path

import pytest
from typer.testing import CliRunner, Result

from simple_kg.cli import _Bar, app
from tests.conftest import MakePdf
from tests.test_api import CONFIG, DBR, A, B, C

runner = CliRunner()


def run(*args: str, input: str | None = None) -> Result:
    return runner.invoke(app, list(args), input=input)


@pytest.fixture
def project(tmp_path: Path, make_pdf: MakePdf, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "simple-kg.yaml").write_text(CONFIG, encoding="utf-8")
    pdfs = tmp_path / "pdfs"
    make_pdf(f"{A}.pdf", [f"cites {B}", "x", f"{B} and {DBR}"], title="Pump", directory=pdfs)
    make_pdf(f"{C}.pdf", [f"cites {A}"], directory=pdfs)
    return tmp_path


@pytest.fixture
def ingested(project: Path) -> Path:
    result = run("ingest")
    assert result.exit_code == 0, result.output
    return project


def test_ingest_prints_summary(project: Path) -> None:
    result = run("ingest")
    assert result.exit_code == 0
    assert result.stdout.startswith("Processed 2 | unchanged 0")
    assert run("update").stdout.startswith("Processed 0 | unchanged 2")


def test_ingest_json(project: Path) -> None:
    data = json.loads(run("ingest", "pdfs", "--json").stdout)
    assert data["counts"]["processed"] == 2
    assert data["issues"] == []


def test_refs_text(ingested: Path) -> None:
    result = run("refs", A.lower())
    assert result.exit_code == 0
    assert result.stdout.splitlines() == [
        f"{A} references 2 documents",
        f"  {B}     document  pages 1, 3",
        f"  {DBR}  dbr       page 3",
    ]


def test_refs_json_and_label(ingested: Path) -> None:
    data = json.loads(run("refs", A, "--label", "dbr", "--json").stdout)
    assert data == {"id": A, "references": [{"target": DBR, "label": "dbr", "pages": [3]}]}


def test_cited_by(ingested: Path) -> None:
    assert run("cited-by", A).stdout.splitlines() == [
        f"{A} is referenced by 1 document",
        f"  {C}  document  page 1",
    ]
    data = json.loads(run("cited-by", B, "--json").stdout)
    assert data == {"id": B, "referenced_by": [{"source": A, "label": "document", "pages": [1, 3]}]}


def test_known_id_without_references(ingested: Path) -> None:
    result = run("refs", B)
    assert result.exit_code == 0
    assert result.stdout.splitlines() == [f"{B} references 0 documents"]


@pytest.mark.parametrize("command", ["refs", "cited-by", "show", "remove"])
def test_unknown_id_exits_1(ingested: Path, command: str) -> None:
    result = run(command, "999Z9999", "--yes") if command == "remove" else run(command, "999Z9999")
    assert result.exit_code == 1
    assert result.stderr.strip() == "error: unknown document 999Z9999"


def test_show(ingested: Path) -> None:
    out = run("show", A).stdout
    assert out.splitlines()[0] == A
    assert "  title       Pump" in out
    assert "  references  2 out, 1 in" in out
    data = json.loads(run("show", A, "--json").stdout)
    assert (data["id"], data["status"], data["references_out"], data["references_in"]) == (
        A,
        "ingested",
        2,
        1,
    )


def test_list(ingested: Path) -> None:
    lines = run("list", "--status", "referenced").stdout.splitlines()
    assert [line.split()[0] for line in lines] == [B, DBR]
    data = json.loads(run("list", "--label", "dbr", "--json").stdout)
    assert [d["id"] for d in data["documents"]] == [DBR]


def test_stats_and_overlaps(ingested: Path) -> None:
    assert "documents     4 (2 ingested, 2 referenced)" in run("stats").stdout
    assert json.loads(run("stats", "--json").stdout)["references"] == 3
    assert run("overlaps").stdout.strip() == "No label overlaps."
    assert json.loads(run("overlaps", "--json").stdout) == {"pages": [], "documents": []}


def test_report(ingested: Path) -> None:
    out = run("report").stdout
    assert out.startswith("Run 1: ingest, completed")
    assert "No issues." in out
    assert json.loads(run("report", "1", "--json").stdout)["counts"]["processed"] == 2
    assert run("report", "9").exit_code == 1


def test_check(project: Path) -> None:
    result = run("check", f"pdfs/{A}.pdf")
    assert result.exit_code == 0
    lines = result.stdout.splitlines()
    assert lines[0] == f"Own ID: {A} (document)"
    assert f"  p.3  {B} (document), {DBR} (dbr)" in lines
    assert not (project / "simple_kg.db").exists()


def test_check_json_and_unreadable(project: Path, make_pdf: MakePdf) -> None:
    data = json.loads(run("check", f"pdfs/{A}.pdf", "--json").stdout)
    assert data["own"] == {"id": A, "labels": ["document"], "fallback": False}
    assert data["pages"][2]["references"][1] == {"id": DBR, "label": "dbr", "count": 1}
    make_pdf("locked.pdf", ["x"], password="pw", directory=project)
    lines = run("check", "locked.pdf").stdout.splitlines()
    assert lines == [
        "Own ID: LOCKED (unknown, no ID in the file name)",
        "Skipped: password_protected",
    ]


def test_overlaps_listed(
    tmp_path: Path, make_pdf: MakePdf, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "simple-kg.yaml").write_text(
        "rules:\n"
        "  - {label: document, pattern: '\\b\\d{3}[A-Z]\\d{4}\\b'}\n"
        "  - {label: dbr, pattern: '\\bDBR-\\d{7}\\b'}\n"
        "  - {label: other, pattern: '\\b[A-Z]{3}-\\d{7}\\b'}\n",
        encoding="utf-8",
    )
    make_pdf(f"{A}.pdf", [f"cites {DBR}"], directory=tmp_path / "pdfs")
    assert run("ingest", "pdfs").exit_code == 0
    out = run("overlaps").stdout.splitlines()
    assert out[0] == "Text matched by more than one label:"
    assert out[1] == f"  {A} p.1  {DBR}  labels: dbr, other"
    assert out[2:] == ["Documents seen with more than one label:", f"  {DBR}  dbr, other"]
    data = json.loads(run("overlaps", "--json").stdout)
    assert data["documents"] == [{"id": DBR, "labels": ["dbr", "other"]}]


def test_progress_bar_writes_to_stderr(capsys: pytest.CaptureFixture[str]) -> None:
    bar = _Bar()
    bar(1, 2)
    bar(2, 2)
    bar.close()
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Reading PDFs" in captured.err


def test_remove_asks_first(ingested: Path) -> None:
    result = run("remove", C, input="n\n")
    assert result.exit_code == 0
    assert run("show", C).exit_code == 0
    result = run("remove", C, input="y\n")
    assert result.exit_code == 0
    assert "Removed" in result.stdout
    assert run("show", C).exit_code == 1
    assert run("remove", A, "--yes").exit_code == 0


def test_export(ingested: Path) -> None:
    result = run("export", "-o", "out/graph.json")
    assert result.exit_code == 0
    assert json.loads((ingested / "out" / "graph.json").read_text(encoding="utf-8"))["edges"]
    assert run("export", "-o", "graph.txt").exit_code == 2


def test_exit_codes_for_errors(project: Path) -> None:
    (project / "bad.yaml").write_text("rules: []\n", encoding="utf-8")
    result = run("--config", "bad.yaml", "ingest")
    assert result.exit_code == 3
    assert result.stderr.startswith("error: ")
    assert run("ingest", "nowhere").exit_code == 5
    run("ingest")
    (project / "simple-kg.yaml").write_text(CONFIG.replace("{4}", "{5}"), encoding="utf-8")
    result = run("ingest")
    assert result.exit_code == 4
    assert "--reprocess" in result.stderr


def test_queries_work_without_config(ingested: Path) -> None:
    (ingested / "simple-kg.yaml").unlink()
    assert run("refs", A).exit_code == 0
    result = run("ingest", "pdfs")
    assert result.exit_code == 3
    assert "rules" in result.stderr


@pytest.mark.parametrize("args", [["stats"], ["refs", A], ["remove", A, "--yes"]])
def test_queries_do_not_create_a_database(project: Path, args: list[str]) -> None:
    result = run(*args)
    assert result.exit_code == 5
    assert result.stderr.startswith("error: no database at simple_kg.db")
    assert not (project / "simple_kg.db").exists()


def test_db_option(project: Path) -> None:
    assert run("--db", "other.db", "ingest").exit_code == 0
    assert (project / "other.db").exists()
    assert not (project / "simple_kg.db").exists()


# -- serve (viewer spec §3) -------------------------------------------------------------------


@pytest.fixture
def no_serving(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Make serve_forever return at once (as after Ctrl+C) and record browser opens."""
    opened: list[str] = []

    def interrupted(self: object, poll_interval: float = 0.5) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr("simple_kg.viewer.server._Server.serve_forever", interrupted)
    monkeypatch.setattr("webbrowser.open", lambda url, *a, **k: opened.append(url))
    return opened


def test_serve_starts_and_stops(ingested: Path, no_serving: list[str]) -> None:
    result = run("serve", "--port", "0", "--no-browser")
    assert result.exit_code == 0, result.output
    assert "Viewer running at http://127.0.0.1:" in result.output
    assert "Stopped." in result.output
    assert no_serving == []
    assert run("serve", "--port", "0").exit_code == 0
    assert len(no_serving) == 1
    assert no_serving[0].startswith("http://127.0.0.1:")


def test_serve_needs_a_database(project: Path, no_serving: list[str]) -> None:
    result = run("serve", "--no-browser")
    assert result.exit_code == 5
    assert not (project / "simple_kg.db").exists()


def test_serve_port_in_use(ingested: Path, no_serving: list[str]) -> None:
    with socket.socket() as taken:
        taken.bind(("127.0.0.1", 0))
        taken.listen()
        port = taken.getsockname()[1]
        result = run("serve", "--port", str(port), "--no-browser")
    assert result.exit_code == 1
    assert f"port {port} is in use" in result.output
