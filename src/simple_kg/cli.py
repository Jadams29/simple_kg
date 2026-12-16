# src/simple_kg/cli.py
"""`simple-kg` command line interface (thin wrapper over simple_kg.api)."""

import typer

from simple_kg import __version__

app = typer.Typer(help="Extract document references from PDFs into a queryable graph.")


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(__version__)
        raise typer.Exit()


@app.callback()
def main(
    version: bool = typer.Option(
        False, "--version", callback=_version_callback, is_eager=True, help="Show version."
    ),
) -> None:
    """Extract document references from PDFs into a queryable graph."""
