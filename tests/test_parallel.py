# tests/test_parallel.py
"""Parallel reading and per-file time limits (plan step 5c)."""

from pathlib import Path

from simple_kg.matching import load_rules
from simple_kg.pipeline import run_pipeline
from simple_kg.store import Store
from tests.conftest import MakePdf
from tests.workers import crash_worker, slow_worker

RULES = load_rules([{"label": "document", "pattern": r"\b\d{3}[A-Za-z]\d{4}\b"}])
IDS = [f"{n}{n}{n}A{n}{n}{n}{n}" for n in range(1, 7)]


def make_set(make_pdf: MakePdf, root: Path) -> None:
    for i, doc in enumerate(IDS):
        target = IDS[(i + 1) % len(IDS)]
        make_pdf(f"{doc}.pdf", [f"cites {target}", "x", f"again {target}"], directory=root)


def test_parallel_matches_sequential(tmp_path: Path, make_pdf: MakePdf) -> None:
    root = tmp_path / "pdfs"
    make_set(make_pdf, root)
    progress: list[tuple[int, int]] = []
    with Store(tmp_path / "par.db") as par, Store(tmp_path / "seq.db") as seq:
        summary = run_pipeline(
            par,
            RULES,
            [root],
            command="ingest",
            workers=2,
            file_timeout=30,
            progress=lambda done, total: progress.append((done, total)),
        )
        run_pipeline(seq, RULES, [root], command="ingest")
        assert summary.processed == len(IDS)
        for doc in IDS:
            assert par.references_from(doc) == seq.references_from(doc)
    assert progress[-1] == (len(IDS), len(IDS))


def test_slow_file_times_out_and_run_continues(tmp_path: Path, make_pdf: MakePdf) -> None:
    root = tmp_path / "pdfs"
    make_set(make_pdf, root)
    make_pdf("555E5555 SLOW.pdf", [f"cites {IDS[0]}"], directory=root)
    with Store(tmp_path / "db.sqlite") as store:
        summary = run_pipeline(
            store, RULES, [root], command="ingest", workers=2, file_timeout=2, worker=slow_worker
        )
        assert summary.skipped == {"timeout": 1}
        assert summary.processed == len(IDS)
        assert [i.kind for i in summary.issues] == ["timeout"]
        assert store.document("555E5555") is None
        assert "timed out 1" in summary.format()


def test_crashing_reader_is_reported(tmp_path: Path, make_pdf: MakePdf) -> None:
    root = tmp_path / "pdfs"
    make_set(make_pdf, root)
    make_pdf("555E5555 CRASH.pdf", [f"cites {IDS[0]}"], directory=root)
    with Store(tmp_path / "db.sqlite") as store:
        summary = run_pipeline(
            store, RULES, [root], command="ingest", workers=2, file_timeout=30, worker=crash_worker
        )
        assert summary.skipped == {"error": 1}
        assert summary.processed == len(IDS)
