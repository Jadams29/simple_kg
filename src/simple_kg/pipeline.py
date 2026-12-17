# src/simple_kg/pipeline.py
"""Ingest/update pipeline: which files to process and how results reach the store.

Behaviour is defined in docs/specs/storage.md §5.
"""

import hashlib
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from concurrent.futures import Future, as_completed
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from pebble import ProcessExpired, ProcessPool

from simple_kg.extract import SkippedPdf, extract_pdf
from simple_kg.matching import LabelOverlap, OwnId, RuleSet, match_page, own_id
from simple_kg.store import EdgeData, ProcessedFile, Store

Command = Literal["ingest", "update"]
Progress = Callable[[int, int], None]

_SKIP_NAMES = {
    "password_protected": "protected",
    "corrupt": "corrupt",
    "unreadable": "unreadable",
    "timeout": "timed out",
    "error": "reader errors",
}
_HASH_CHUNK = 1 << 20


class RulesChangedError(RuntimeError):
    """Raised before any change when the rules differ from those the database was built with."""


@dataclass(frozen=True, slots=True)
class Issue:
    """Something a run reports (see spec §3 run_issues.kind).

    Attributes:
        path: The file concerned.
        kind: Issue kind, e.g. "duplicate_id" or "corrupt".
        detail: Human-readable explanation.
    """

    path: str
    kind: str
    detail: str = ""


@dataclass(slots=True)
class RunSummary:
    """Counters and issues from one ingest/update run."""

    run_id: int
    processed: int = 0
    unchanged: int = 0
    duplicates: int = 0
    missing: int = 0
    skipped: dict[str, int] = field(default_factory=dict)
    issues: list[Issue] = field(default_factory=list)
    overlap_lines: list[str] = field(default_factory=list)
    stale_roots: list[Path] = field(default_factory=list)

    def counts(self) -> dict[str, int]:
        """Return the counters stored on the run record."""
        return {
            "processed": self.processed,
            "unchanged": self.unchanged,
            "duplicates": self.duplicates,
            "missing": self.missing,
            "skipped": sum(self.skipped.values()),
            **{f"skipped_{reason}": n for reason, n in self.skipped.items()},
        }

    def format(self) -> str:
        """Return the end-of-run summary printed by the CLI."""
        skipped = sum(self.skipped.values())
        line = (
            f"Processed {self.processed} | unchanged {self.unchanged} | "
            f"duplicates {self.duplicates} | missing {self.missing} | skipped {skipped}"
        )
        if skipped:
            parts = (f"{_SKIP_NAMES.get(k, k)} {v}" for k, v in sorted(self.skipped.items()))
            line += " (" + ", ".join(parts) + ")"
        lines = [line, *self.overlap_lines]
        if self.stale_roots:
            roots = ", ".join(str(root) for root in self.stale_roots)
            lines.append(f"Roots still on old rules (run update --reprocess): {roots}")
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class FileOutcome:
    """Result of processing one file in a worker.

    Attributes:
        path: The PDF.
        result: Data to store, or why the file was skipped.
        timeouts: (page, rule index) pairs whose regex search timed out.
    """

    path: Path
    result: ProcessedFile | SkippedPdf
    timeouts: list[tuple[int, int]]


def discover_pdfs(root: Path) -> list[Path]:
    """Return every PDF under a folder (recursively, any extension case), or the file itself.

    Args:
        root: A folder or a single PDF.
    """
    root = root.resolve()
    if root.is_file():
        return [root] if root.suffix.lower() == ".pdf" else []
    found = (p for p in root.rglob("*") if p.suffix.lower() == ".pdf" and p.is_file())
    return sorted(p.resolve() for p in found)


def sha256_file(path: Path) -> str:
    """Return the hex SHA-256 of a file's contents.

    Args:
        path: The file.
    """
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(_HASH_CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def process_file(path: Path, own: OwnId, rules: RuleSet) -> FileOutcome:
    """Read, match and hash one PDF. Pure and picklable, so it can run in a worker process.

    Args:
        path: The PDF.
        own: Its own ID (from the filename).
        rules: The rule set.
    """
    try:
        stat = path.stat()
    except OSError as exc:
        return FileOutcome(path, SkippedPdf(path, "unreadable", str(exc)), [])
    extracted = extract_pdf(path)
    if isinstance(extracted, SkippedPdf):
        return FileOutcome(path, extracted, [])
    pages: dict[tuple[str, str], set[int]] = {}
    counts: Counter[tuple[str, str]] = Counter()
    overlaps: list[LabelOverlap] = []
    timeouts: list[tuple[int, int]] = []
    for number, text in enumerate(extracted.pages, start=1):
        matches = match_page(text, rules, own=own.id, page=number)
        for key, n in matches.references.items():
            pages.setdefault(key, set()).add(number)
            counts[key] += n
        overlaps.extend(matches.overlaps)
        timeouts.extend(matches.timeouts)
    edges = [
        EdgeData(target, label, tuple(sorted(found)), counts[(target, label)])
        for (target, label), found in sorted(pages.items())
    ]
    processed = ProcessedFile(
        path=path,
        own=own,
        metadata=extracted.metadata,
        size=stat.st_size,
        mtime_ns=stat.st_mtime_ns,
        sha256=sha256_file(path),
        rules_hash=rules.rules_hash,
        edges=edges,
        overlaps=overlaps,
    )
    return FileOutcome(path, processed, timeouts)


def run_pipeline(
    store: Store,
    rules: RuleSet,
    roots: Sequence[Path],
    *,
    command: Command,
    force: bool = False,
    reprocess: bool = False,
    workers: int = 1,
    file_timeout: float | None = None,
    progress: Progress | None = None,
    worker: "Callable[[Path, OwnId, RuleSet], FileOutcome] | None" = None,
) -> RunSummary:
    """Run ingest or update over some folders (spec §5).

    Args:
        store: The open database.
        rules: The rule set.
        roots: Folders (or single PDFs) to process.
        command: "update" also marks files missing under the roots.
        force: Re-process files even if unchanged.
        reprocess: Allow (and apply) a change of rules.
        workers: Reader processes. With 1 and no file_timeout, files are read in this process.
        file_timeout: Seconds before a file's reader is killed and the file reported as "timeout".
        progress: Called as progress(done, total) after each file is handled.
        worker: Replacement for process_file (tests only); must be importable by worker processes.

    Returns:
        The run summary.

    Raises:
        FileNotFoundError: If a root does not exist.
        RulesChangedError: If the rules changed and reprocess is False (nothing is changed).
    """
    resolved = [Path(root).resolve() for root in roots]
    for root in resolved:
        if not root.exists():
            raise FileNotFoundError(f"no such file or folder: {root}")
    current = rules.rules_hash
    stored = store.get_setting("rules_hash")
    if stored is not None and stored != current and store.has_files() and not reprocess:
        raise RulesChangedError(
            "The rules have changed since this database was built. "
            "Re-run with --reprocess to apply them; nothing was changed."
        )
    summary = RunSummary(run_id=store.start_run(command, resolved, current))
    store.set_setting("rules_hash", current)
    for root in resolved:
        store.add_root(root)

    files = sorted({path for root in resolved for path in discover_pdfs(root)})
    work = [
        (path, own)
        for path, own in _pick_winners(files, rules, summary)
        if force or reprocess or _changed(store, path, own.id, current, summary)
    ]
    outcomes = _outcomes(work, rules, workers, file_timeout, worker or process_file)
    for done, outcome in enumerate(outcomes, start=1):
        _record(store, outcome, summary)
        if progress is not None:
            progress(done, len(work))
    if command == "update":
        _mark_missing(store, resolved, files, summary)
    summary.stale_roots = _stale_roots(store, current)
    store.add_issues(summary.run_id, [(i.path, i.kind, i.detail) for i in summary.issues])
    store.finish_run(summary.run_id, summary.counts())
    return summary


def _outcomes(
    work: list[tuple[Path, OwnId]],
    rules: RuleSet,
    workers: int,
    file_timeout: float | None,
    worker: Callable[[Path, OwnId, RuleSet], FileOutcome],
) -> Iterator[FileOutcome]:
    """Yield one outcome per file, reading in a process pool when asked.

    Pool results arrive in any order; the caller stores each one in this (single writer) process.
    """
    if not work:
        return
    if workers <= 1 and file_timeout is None:
        for path, own in work:
            yield worker(path, own, rules)
        return
    pool = ProcessPool(max_workers=max(1, workers))
    try:
        futures: dict[Future[FileOutcome], Path] = {
            pool.schedule(worker, args=(path, own, rules), timeout=file_timeout): path
            for path, own in work
        }
        for future in as_completed(futures):
            path = futures[future]
            try:
                yield future.result()
            except FutureTimeoutError:
                detail = f"reading took longer than {file_timeout} s"
                yield FileOutcome(path, SkippedPdf(path, "timeout", detail), [])
            except ProcessExpired as exc:
                detail = f"reader process crashed (exit code {exc.exitcode})"
                yield FileOutcome(path, SkippedPdf(path, "error", detail), [])
            except Exception as exc:  # one bad file must not stop a 40k-file run
                detail = f"{type(exc).__name__}: {exc}"
                yield FileOutcome(path, SkippedPdf(path, "error", detail), [])
    finally:
        pool.stop()
        pool.join()


def _pick_winners(
    files: list[Path], rules: RuleSet, summary: RunSummary
) -> list[tuple[Path, OwnId]]:
    """Group files by own ID; the last file in path order wins, the others are duplicates."""
    by_id: dict[str, list[tuple[Path, OwnId]]] = {}
    for path in files:
        own = own_id(path.name, rules)
        by_id.setdefault(own.id, []).append((path, own))
    winners: list[tuple[Path, OwnId]] = []
    for doc_id, group in by_id.items():
        winner = group[-1]
        winners.append(winner)
        for path, _ in group[:-1]:
            summary.duplicates += 1
            summary.issues.append(
                Issue(
                    str(path),
                    "duplicate_id",
                    f"same ID {doc_id} as {winner[0].name}; only the last file is used",
                )
            )
    return sorted(winners, key=lambda item: item[0])


def _changed(store: Store, path: Path, doc_id: str, rules_hash: str, summary: RunSummary) -> bool:
    """Decide whether a file must be processed; restore/touch it if not (spec §5)."""
    record = store.file_record(path)
    if (
        record is None
        or record.doc_id != doc_id
        or record.rules_hash != rules_hash
        or store.document_path(doc_id) != str(path)
    ):
        return True
    stat = path.stat()
    if (stat.st_size, stat.st_mtime_ns) != (record.size, record.mtime_ns):
        if sha256_file(path) != record.sha256:
            return True
        store.touch_file(path, stat.st_size, stat.st_mtime_ns)
    store.restore_file(path)
    summary.unchanged += 1
    return False


def _record(store: Store, outcome: FileOutcome, summary: RunSummary) -> None:
    """Store a processed file, or report why it was skipped."""
    path = str(outcome.path)
    result = outcome.result
    if isinstance(result, SkippedPdf):
        summary.skipped[result.reason] = summary.skipped.get(result.reason, 0) + 1
        summary.issues.append(Issue(path, result.reason, result.detail))
        return
    store.apply_file(result)
    summary.processed += 1
    if result.own.fallback:
        summary.issues.append(
            Issue(path, "own_id_fallback", f"no single ID in filename; using {result.own.id!r}")
        )
    for overlap in result.overlaps:
        rules_text = ", ".join(str(index + 1) for index in overlap.rule_indexes)
        line = (
            f"LABEL OVERLAP  {overlap.text}  labels: {', '.join(overlap.labels)}  "
            f"in {outcome.path.name} p.{overlap.page}  (rules {rules_text})"
        )
        summary.overlap_lines.append(line)
        summary.issues.append(Issue(path, "label_overlap", line))
    for page, rule in outcome.timeouts:
        summary.issues.append(Issue(path, "regex_timeout", f"page {page}, rule {rule + 1}"))


def _mark_missing(store: Store, roots: list[Path], files: list[Path], summary: RunSummary) -> None:
    found = {str(path) for path in files}
    for stored in store.present_files():
        if stored in found:
            continue
        if any(Path(stored).is_relative_to(root) for root in roots):
            store.mark_missing(stored)
            summary.missing += 1
            summary.issues.append(Issue(stored, "missing"))


def _stale_roots(store: Store, rules_hash: str) -> list[Path]:
    stale = [Path(path) for path in store.stale_files(rules_hash)]
    return [root for root in store.roots() if any(path.is_relative_to(root) for path in stale)]
