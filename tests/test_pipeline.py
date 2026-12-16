# tests/test_pipeline.py
"""Pipeline tests for docs/specs/storage.md §5 and scenarios 1-9."""

from pathlib import Path

import pytest

from simple_kg.matching import RuleSet, load_rules
from simple_kg.models import Reference, ReferencedIn
from simple_kg.pipeline import RulesChangedError, RunSummary, run_pipeline
from simple_kg.store import Store
from tests.conftest import MakePdf

RULES = load_rules([{"label": "document", "pattern": r"\b\d{3}[A-Za-z]\d{4}\b"}])
A, B, C, D = "111A1111", "222B2222", "333C3333", "444D4444"


@pytest.fixture
def root(tmp_path: Path) -> Path:
    path = tmp_path / "pdfs"
    path.mkdir()
    return path


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "simple_kg.db")


def ingest(
    store: Store,
    root: Path,
    rules: RuleSet = RULES,
    *,
    force: bool = False,
    reprocess: bool = False,
) -> RunSummary:
    return run_pipeline(store, rules, [root], command="ingest", force=force, reprocess=reprocess)


def update(
    store: Store,
    root: Path,
    rules: RuleSet = RULES,
    *,
    force: bool = False,
    reprocess: bool = False,
) -> RunSummary:
    return run_pipeline(store, rules, [root], command="update", force=force, reprocess=reprocess)


@pytest.fixture
def base(store: Store, root: Path, make_pdf: MakePdf) -> Store:
    """Scenarios 1 and 2: A cites B on pages 1 and 3; C cites A on page 1."""
    make_pdf(f"{A}.pdf", [f"see {B}", "nothing", f"{B} again"], directory=root)
    make_pdf(f"{C}.pdf", [f"cites {A}"], directory=root)
    summary = ingest(store, root)
    assert summary.processed == 2
    return store


def test_scenarios_1_2_first_ingest(base: Store) -> None:
    assert base.references_from(A) == [Reference(B, "document", (1, 3))]
    assert base.referenced_by(A) == [ReferencedIn(C, "document", (1,))]
    a = base.document(A)
    assert a is not None and a.status == "ingested" and a.page_count == 3


def test_scenario_3_edited_file_replaced(base: Store, root: Path, make_pdf: MakePdf) -> None:
    make_pdf(f"{A}.pdf", [f"now cites {D}", "x"], directory=root)
    summary = update(base, root)
    assert (summary.processed, summary.unchanged) == (1, 1)
    assert base.references_from(A) == [Reference(D, "document", (1,))]
    assert base.referenced_by(A) == [ReferencedIn(C, "document", (1,))]
    assert base.document(B) is None  # orphan deleted


def test_scenario_4_and_5_missing_then_restored(base: Store, root: Path) -> None:
    pdf = root / f"{A}.pdf"
    content = pdf.read_bytes()
    pdf.unlink()
    summary = update(base, root)
    assert summary.missing == 1
    a = base.document(A)
    assert a is not None and a.status == "referenced"
    assert base.references_from(A) == [Reference(B, "document", (1, 3))]  # kept
    pdf.write_bytes(content)  # same bytes, new mtime
    summary = update(base, root)
    assert (summary.processed, summary.unchanged, summary.missing) == (0, 2, 0)
    a = base.document(A)
    assert a is not None and a.status == "ingested"


def test_ingest_does_not_mark_missing(base: Store, root: Path) -> None:
    (root / f"{A}.pdf").unlink()
    assert ingest(base, root).missing == 0
    a = base.document(A)
    assert a is not None and a.status == "ingested"


def test_scenario_6_nothing_changed(base: Store, root: Path) -> None:
    summary = update(base, root)
    assert (summary.processed, summary.unchanged) == (0, 2)


def test_force_reprocesses_unchanged(base: Store, root: Path) -> None:
    assert ingest(base, root, force=True).processed == 2


def test_scenario_7_duplicate_ids(store: Store, root: Path, make_pdf: MakePdf) -> None:
    make_pdf(f"{A} Rev A.pdf", [f"old cites {B}"], directory=root)
    make_pdf(f"{A} Rev B.pdf", [f"new cites {C}"], directory=root)
    summary = ingest(store, root)
    assert (summary.processed, summary.duplicates) == (1, 1)
    assert store.references_from(A) == [Reference(C, "document", (1,))]
    assert [i.kind for i in summary.issues] == ["duplicate_id"]
    assert summary.issues[0].path.endswith(f"{A} Rev A.pdf")
    assert ingest(store, root).processed == 0  # stable on re-run


def test_scenario_8_rules_changed(base: Store, root: Path) -> None:
    new_rules = load_rules([{"label": "doc", "pattern": r"\b\d{3}[A-Za-z]\d{4}\b"}])
    with pytest.raises(RulesChangedError, match="--reprocess"):
        ingest(base, root, rules=new_rules)
    assert base.references_from(A) == [Reference(B, "document", (1, 3))]
    summary = ingest(base, root, rules=new_rules, reprocess=True)
    assert summary.processed == 2
    assert base.references_from(A) == [Reference(B, "doc", (1, 3))]
    assert ingest(base, root, rules=new_rules).processed == 0


def test_scenario_9_protected_replacement_keeps_data(
    base: Store, root: Path, make_pdf: MakePdf
) -> None:
    make_pdf(f"{A}.pdf", [f"cites {D}"], directory=root, password="pw")
    summary = update(base, root)
    assert summary.skipped == {"password_protected": 1}
    assert base.references_from(A) == [Reference(B, "document", (1, 3))]


def test_corrupt_and_fallback_reported(store: Store, root: Path, make_pdf: MakePdf) -> None:
    (root / f"{B}.pdf").write_bytes(b"not a pdf")
    make_pdf("meeting notes.PDF", [f"cites {A}"], directory=root)
    summary = ingest(store, root)
    assert summary.skipped == {"corrupt": 1}
    assert summary.processed == 1
    assert {i.kind for i in summary.issues} == {"corrupt", "own_id_fallback"}
    assert store.referenced_by(A) == [ReferencedIn("MEETING NOTES", "document", (1,))]


def test_label_overlap_reported_in_summary(store: Store, root: Path, make_pdf: MakePdf) -> None:
    rules = load_rules(
        [
            {"label": "document", "pattern": r"\b[A-Z]{3}-\d{7}\b"},
            {"label": "dbr", "pattern": r"\bDBR-\d{7}\b"},
        ]
    )
    make_pdf("ABC-1234567.pdf", ["", "", "see DBR-0000042"], directory=root)
    summary = ingest(store, root, rules=rules)
    text = summary.format()
    assert "LABEL OVERLAP  DBR-0000042  labels: dbr, document  in ABC-1234567.pdf p.3" in text
    assert "(rules 1, 2)" in text
    assert "label_overlap" in {i.kind for i in summary.issues}


def test_run_recorded(base: Store, root: Path) -> None:
    summary = update(base, root)
    status, counts = base.run_status(summary.run_id)
    assert status == "completed"
    assert counts["unchanged"] == 2
    assert summary.format().startswith("Processed 0 | unchanged 2")


def test_stale_roots_after_partial_reprocess(
    store: Store, tmp_path: Path, make_pdf: MakePdf
) -> None:
    one, two = tmp_path / "one", tmp_path / "two"
    make_pdf(f"{A}.pdf", [f"cites {B}"], directory=one)
    make_pdf(f"{C}.pdf", [f"cites {D}"], directory=two)
    ingest(store, one)
    ingest(store, two)
    new_rules = load_rules([{"label": "doc", "pattern": r"\b\d{3}[A-Za-z]\d{4}\b"}])
    summary = ingest(store, one, rules=new_rules, reprocess=True)
    assert summary.stale_roots == [two.resolve()]
    assert "old rules" in summary.format()
