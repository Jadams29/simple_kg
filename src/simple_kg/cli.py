# src/simple_kg/cli.py
"""simple-kg command line (docs/specs/api-cli.md §4-§6). A thin wrapper over simple_kg.api."""

import json
import sqlite3
import sys
import webbrowser
from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any, Literal, NoReturn

import typer

from simple_kg import __version__
from simple_kg.api import CheckResult, KnowledgeGraph, check_pdf
from simple_kg.config import DEFAULT_CONFIG_PATH, ConfigError, load_config
from simple_kg.export import node_fields
from simple_kg.matching import RulesError
from simple_kg.pipeline import RulesChangedError, RunSummary
from simple_kg.store import StoreError
from simple_kg.viewer.server import DEFAULT_PORT, make_server

app = typer.Typer(
    help="Extract document references from PDFs into a queryable graph.",
    no_args_is_help=True,
)

EXIT_UNKNOWN = 1
EXIT_CONFIG = 3
EXIT_RULES_CHANGED = 4
EXIT_STORAGE = 5

JsonOpt = Annotated[bool, typer.Option("--json", help="Print JSON instead of text.")]
LabelOpt = Annotated[str | None, typer.Option("--label", "-l", help="Only this label.")]
DirsArg = Annotated[
    list[Path] | None, typer.Argument(help="PDF folders; default: roots in simple-kg.yaml.")
]
ForceOpt = Annotated[bool, typer.Option("--force", help="Re-read files even if unchanged.")]
ReprocessOpt = Annotated[
    bool, typer.Option("--reprocess", help="Apply changed rules (re-reads everything).")
]
WorkersOpt = Annotated[int | None, typer.Option("--workers", min=1, help="Parallel readers.")]
TimeoutOpt = Annotated[
    float | None, typer.Option("--timeout", min=0.001, help="Seconds allowed per PDF.")
]


@dataclass(frozen=True, slots=True)
class _Options:
    config: Path | None
    db: Path | None


def _fail(message: str, code: int) -> NoReturn:
    typer.echo(f"error: {message}", err=True)
    raise typer.Exit(code)


def _print_json(data: object) -> None:
    typer.echo(json.dumps(data, indent=2, default=str))


@contextmanager
def _errors() -> Iterator[None]:
    """Turn library errors into an "error:" line and the spec's exit code."""
    try:
        yield
    except (ConfigError, RulesError) as exc:
        _fail(str(exc), EXIT_CONFIG)
    except RulesChangedError as exc:
        _fail(str(exc), EXIT_RULES_CHANGED)
    except (StoreError, FileNotFoundError, sqlite3.DatabaseError) as exc:
        _fail(str(exc), EXIT_STORAGE)


@contextmanager
def _graph(ctx: typer.Context, *, create: bool = False) -> Iterator[KnowledgeGraph]:
    """Open the graph; only ingest/update may create a new database."""
    options: _Options = ctx.obj
    with (
        _errors(),
        KnowledgeGraph.from_config(options.config, db_path=options.db, must_exist=not create) as kg,
    ):
        yield kg


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit()


@app.callback()
def main(
    ctx: typer.Context,
    config: Annotated[
        Path | None,
        typer.Option("--config", "-c", help="Config file (default ./simple-kg.yaml)."),
    ] = None,
    db: Annotated[
        Path | None, typer.Option("--db", help="Database file (default ./simple_kg.db).")
    ] = None,
    version: Annotated[
        bool,
        typer.Option("--version", callback=_version_callback, is_eager=True, help="Show version."),
    ] = False,
) -> None:
    """Extract document references from PDFs into a queryable graph."""
    ctx.obj = _Options(config, db)


# -- building ---------------------------------------------------------------------------


class _Bar:
    """Progress bar on stderr, shown only in an interactive terminal."""

    def __init__(self) -> None:
        self._stack = ExitStack()
        self._update: Callable[[int], None] | None = None
        self._done = 0

    def __call__(self, done: int, total: int) -> None:
        if self._update is None:
            bar = typer.progressbar(length=total, label="Reading PDFs", file=sys.stderr)
            self._update = self._stack.enter_context(bar).update
        self._update(done - self._done)
        self._done = done

    def close(self) -> None:
        self._stack.close()


def _build(
    ctx: typer.Context,
    command: Literal["ingest", "update"],
    dirs: list[Path] | None,
    force: bool,
    reprocess: bool,
    workers: int | None,
    timeout: float | None,
    as_json: bool,
) -> None:
    bar = _Bar() if sys.stderr.isatty() else None
    try:
        with _graph(ctx, create=True) as kg:
            run = kg.ingest if command == "ingest" else kg.update
            summary = run(
                *(dirs or []),
                force=force,
                reprocess=reprocess,
                workers=workers,
                file_timeout=timeout,
                progress=bar,
            )
    finally:
        if bar is not None:
            bar.close()
    if as_json:
        _print_json(_summary_json(summary))
    else:
        typer.echo(summary.format())


def _summary_json(summary: RunSummary) -> dict[str, Any]:
    return {
        "run_id": summary.run_id,
        "counts": summary.counts(),
        "issues": [{"path": i.path, "kind": i.kind, "detail": i.detail} for i in summary.issues],
        "overlaps": summary.overlap_lines,
        "stale_roots": [str(root) for root in summary.stale_roots],
    }


@app.command()
def ingest(
    ctx: typer.Context,
    dirs: DirsArg = None,
    force: ForceOpt = False,
    reprocess: ReprocessOpt = False,
    workers: WorkersOpt = None,
    timeout: TimeoutOpt = None,
    as_json: JsonOpt = False,
) -> None:
    """Read new and changed PDFs and store their references."""
    _build(ctx, "ingest", dirs, force, reprocess, workers, timeout, as_json)


@app.command()
def update(
    ctx: typer.Context,
    dirs: DirsArg = None,
    force: ForceOpt = False,
    reprocess: ReprocessOpt = False,
    workers: WorkersOpt = None,
    timeout: TimeoutOpt = None,
    as_json: JsonOpt = False,
) -> None:
    """Like ingest, and also mark documents whose PDF has gone as referenced-only."""
    _build(ctx, "update", dirs, force, reprocess, workers, timeout, as_json)


# -- queries ----------------------------------------------------------------------------


def _plural(n: int, word: str = "document") -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _pages(pages: tuple[int, ...]) -> str:
    return ("page " if len(pages) == 1 else "pages ") + ", ".join(map(str, pages))


def _table(rows: list[tuple[str, str, tuple[int, ...]]]) -> list[str]:
    if not rows:
        return []
    id_width = max(len(row[0]) for row in rows)
    label_width = max(len(row[1]) for row in rows)
    return [
        f"  {doc:<{id_width}}  {label:<{label_width}}  {_pages(pages)}"
        for doc, label, pages in rows
    ]


def _known(kg: KnowledgeGraph, doc_id: str) -> str:
    """Return the normalised ID, or exit 1 if the database does not know it."""
    normalised = kg.normalise(doc_id)
    if kg.document(normalised) is None:
        _fail(f"unknown document {normalised}", EXIT_UNKNOWN)
    return normalised


@app.command()
def refs(ctx: typer.Context, doc_id: str, label: LabelOpt = None, as_json: JsonOpt = False) -> None:
    """Show what a document references, with the pages."""
    with _graph(ctx) as kg:
        doc = _known(kg, doc_id)
        found = kg.references_from(doc, label=label)
    if as_json:
        items = [{"target": r.target_id, "label": r.label, "pages": list(r.pages)} for r in found]
        _print_json({"id": doc, "references": items})
        return
    targets = {r.target_id for r in found}
    typer.echo(f"{doc} references {_plural(len(targets))}")
    for line in _table([(r.target_id, r.label, r.pages) for r in found]):
        typer.echo(line)


@app.command("cited-by")
def cited_by(
    ctx: typer.Context, doc_id: str, label: LabelOpt = None, as_json: JsonOpt = False
) -> None:
    """Show where a document is referenced, by source document, with the pages."""
    with _graph(ctx) as kg:
        doc = _known(kg, doc_id)
        found = kg.referenced_by(doc, label=label)
    if as_json:
        items = [{"source": r.source_id, "label": r.label, "pages": list(r.pages)} for r in found]
        _print_json({"id": doc, "referenced_by": items})
        return
    sources = {r.source_id for r in found}
    typer.echo(f"{doc} is referenced by {_plural(len(sources))}")
    for line in _table([(r.source_id, r.label, r.pages) for r in found]):
        typer.echo(line)


@app.command()
def show(ctx: typer.Context, doc_id: str, as_json: JsonOpt = False) -> None:
    """Show a document's details."""
    with _graph(ctx) as kg:
        doc = kg.document(_known(kg, doc_id))
        assert doc is not None
        out_count = len(kg.references_from(doc.id))
        in_count = len({r.source_id for r in kg.referenced_by(doc.id)})
    fields = node_fields(doc)
    if as_json:
        _print_json({**fields, "references_out": out_count, "references_in": in_count})
        return
    typer.echo(doc.id)
    rows = [
        ("status", doc.status),
        ("labels", ", ".join(doc.labels)),
        ("title", fields["title"]),
        ("author", fields["author"]),
        ("created", fields["created"]),
        ("modified", fields["modified"]),
        ("pages", fields["page_count"]),
        ("path", fields["path"]),
        ("references", f"{out_count} out, {in_count} in"),
    ]
    for key, value in rows:
        typer.echo(f"  {key:<10}  {'-' if value in (None, '') else value}")


@app.command("list")
def list_documents(
    ctx: typer.Context,
    status: Annotated[str | None, typer.Option("--status", help="ingested or referenced.")] = None,
    label: LabelOpt = None,
    as_json: JsonOpt = False,
) -> None:
    """List documents."""
    if status not in (None, "ingested", "referenced"):
        raise typer.BadParameter("use ingested or referenced", param_hint="--status")
    with _graph(ctx) as kg:
        docs = kg.documents(status=status, label=label)  # type: ignore[arg-type]
    if as_json:
        _print_json({"documents": [node_fields(doc) for doc in docs]})
        return
    width = max((len(doc.id) for doc in docs), default=0)
    for doc in docs:
        line = f"{doc.id:<{width}}  {doc.status:<10}  {','.join(doc.labels):<12}  {doc.title or ''}"
        typer.echo(line.rstrip())


@app.command()
def overlaps(ctx: typer.Context, as_json: JsonOpt = False) -> None:
    """Show label overlaps: text matched by rules with different labels."""
    with _graph(ctx) as kg:
        report = kg.overlaps()
    if as_json:
        pages = [
            {"source": source, "page": o.page, "text": o.text, "labels": list(o.labels)}
            for source, o in report.pages
        ]
        docs = [{"id": doc, "labels": list(labels)} for doc, labels in report.documents]
        _print_json({"pages": pages, "documents": docs})
        return
    if not report.pages and not report.documents:
        typer.echo("No label overlaps.")
        return
    if report.pages:
        typer.echo("Text matched by more than one label:")
        for source, o in report.pages:
            typer.echo(f"  {source} p.{o.page}  {o.text}  labels: {', '.join(o.labels)}")
    if report.documents:
        typer.echo("Documents seen with more than one label:")
        for doc, labels in report.documents:
            typer.echo(f"  {doc}  {', '.join(labels)}")


@app.command()
def stats(ctx: typer.Context, as_json: JsonOpt = False) -> None:
    """Show totals."""
    with _graph(ctx) as kg:
        totals = kg.stats()
    if as_json:
        _print_json(totals)
        return
    labels = ", ".join(f"{name} {n}" for name, n in totals["labels"].items()) or "-"
    rows = [
        (
            "documents",
            f"{totals['documents']} ({totals['ingested']} ingested, "
            f"{totals['referenced']} referenced)",
        ),
        ("references", totals["references"]),
        ("labels", labels),
        (
            "overlaps",
            f"{totals['page_overlaps']} on pages, "
            f"{totals['multi_label_documents']} documents with several labels",
        ),
        ("last run", totals["last_run"] or "-"),
    ]
    for key, value in rows:
        typer.echo(f"{key:<12}  {value}")


@app.command()
def report(
    ctx: typer.Context,
    run_id: Annotated[int | None, typer.Argument(help="Run number; default: last.")] = None,
    as_json: JsonOpt = False,
) -> None:
    """Show the issues found by the last (or a given) run."""
    with _graph(ctx) as kg:
        run = kg.report(run_id)
    if run is None:
        _fail("no runs recorded" if run_id is None else f"unknown run {run_id}", EXIT_UNKNOWN)
    issues = [{"path": path, "kind": kind, "detail": detail} for path, kind, detail in run.issues]
    if as_json:
        _print_json(
            {
                "run_id": run.run_id,
                "command": run.command,
                "status": run.status,
                "started_at": run.started_at,
                "finished_at": run.finished_at,
                "roots": list(run.roots),
                "counts": run.counts,
                "issues": issues,
            }
        )
        return
    typer.echo(f"Run {run.run_id}: {run.command}, {run.status}")
    typer.echo(f"  started   {run.started_at}")
    typer.echo(f"  finished  {run.finished_at or '-'}")
    typer.echo(f"  folders   {', '.join(run.roots) or '-'}")
    typer.echo("  counts    " + ", ".join(f"{k} {v}" for k, v in run.counts.items()))
    if not issues:
        typer.echo("No issues.")
        return
    typer.echo("Issues:")
    for issue in issues:
        typer.echo(f"  {issue['kind']}  {issue['path'] or '-'}  {issue['detail']}".rstrip())


@app.command()
def check(
    ctx: typer.Context,
    pdf: Annotated[Path, typer.Argument(help="The PDF to test the rules on.")],
    as_json: JsonOpt = False,
) -> None:
    """Dry run: show the own ID and the matches on each page. Nothing is stored."""
    options: _Options = ctx.obj
    with _errors():
        config_path = options.config if options.config is not None else DEFAULT_CONFIG_PATH
        if options.config is None and not config_path.exists():
            raise ConfigError("check needs matching rules: create simple-kg.yaml or pass --config")
        result = check_pdf(pdf, load_config(config_path).rules)
    if as_json:
        _print_json(_check_json(result))
        return
    own = result.own
    note = "unknown, no ID in the file name" if own.fallback else ", ".join(own.labels)
    typer.echo(f"Own ID: {own.id} ({note})")
    if result.skipped is not None:
        typer.echo(f"Skipped: {result.skipped.reason} {result.skipped.detail}".rstrip())
        return
    for number, page in enumerate(result.pages, start=1):
        if page.references:
            found = ", ".join(f"{doc} ({label})" for doc, label in sorted(page.references))
            typer.echo(f"  p.{number}  {found}")
        for o in page.overlaps:
            typer.echo(f"  p.{number}  label overlap: {o.text} ({', '.join(o.labels)})")
        for _, rule in page.timeouts:
            typer.echo(f"  p.{number}  regex timed out in rule {rule + 1}")


def _check_json(result: CheckResult) -> dict[str, Any]:
    own = result.own
    skipped = result.skipped
    return {
        "path": str(result.path),
        "own": {"id": own.id, "labels": list(own.labels), "fallback": own.fallback},
        "skipped": (
            None if skipped is None else {"reason": skipped.reason, "detail": skipped.detail}
        ),
        "pages": [
            {
                "page": number,
                "references": [
                    {"id": doc, "label": label, "count": n}
                    for (doc, label), n in sorted(page.references.items())
                ],
                "overlaps": [{"text": o.text, "labels": list(o.labels)} for o in page.overlaps],
            }
            for number, page in enumerate(result.pages, start=1)
        ],
    }


# -- maintenance and output -------------------------------------------------------------


@app.command()
def remove(
    ctx: typer.Context,
    doc_id: str,
    yes: Annotated[bool, typer.Option("--yes", "-y", help="Do not ask for confirmation.")] = False,
) -> None:
    """Remove a document and its outgoing references."""
    with _graph(ctx) as kg:
        doc = _known(kg, doc_id)
        if not yes and not typer.confirm(f"Remove {doc}?", default=False):
            typer.echo("Nothing removed.")
            return
        kg.remove(doc)
        kept = kg.document(doc) is not None
    note = " (kept as referenced-only: other documents still cite it)" if kept else ""
    typer.echo(f"Removed {doc}{note}.")


@app.command()
def export(
    ctx: typer.Context,
    output: Annotated[Path, typer.Option("--output", "-o", help="File to write.")],
    fmt: Annotated[
        str | None,
        typer.Option("--format", "-f", help="csv, graphml or json (default: file extension)."),
    ] = None,
) -> None:
    """Export the whole graph to CSV, GraphML (Gephi) or JSON."""
    with _graph(ctx) as kg:
        try:
            written = kg.export(output, format=fmt)
        except ValueError as exc:
            raise typer.BadParameter(str(exc), param_hint="--output/--format") from exc
    typer.echo(f"Wrote {written}")


# -- viewer -------------------------------------------------------------------------------


@app.command()
def serve(
    ctx: typer.Context,
    port: Annotated[
        int, typer.Option("--port", min=0, max=65535, help="Port on 127.0.0.1 (default 8765).")
    ] = DEFAULT_PORT,
    no_browser: Annotated[
        bool, typer.Option("--no-browser", help="Do not open the browser.")
    ] = False,
) -> None:
    """Open the viewer: tick documents in a list to draw their references (this computer only)."""
    with _graph(ctx) as kg:
        db_path = kg.db_path
    try:
        server = make_server(db_path, port=port)
    except OSError:
        _fail(f"port {port} is in use; try --port {port + 1}", EXIT_UNKNOWN)
    url = f"http://127.0.0.1:{server.server_address[1]}/"
    typer.echo(f"Viewer running at {url}  (press Ctrl+C to stop)")
    if not no_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    typer.echo("Stopped.")
