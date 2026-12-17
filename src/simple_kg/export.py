# src/simple_kg/export.py
"""Graph export to CSV, GraphML and JSON (docs/specs/api-cli.md §5).

Files are streamed so exports of millions of references do not build the graph in memory.
"""

import csv
import json
from pathlib import Path
from typing import Any, Literal, TextIO, cast
from xml.sax.saxutils import escape, quoteattr

from simple_kg.models import DocumentDetails
from simple_kg.store import Store

ExportFormat = Literal["csv", "graphml", "json"]

_SUFFIXES: dict[str, ExportFormat] = {".csv": "csv", ".graphml": "graphml", ".json": "json"}
_NODE_KEYS = (
    ("status", "string"),
    ("labels", "string"),
    ("title", "string"),
    ("author", "string"),
    ("created", "string"),
    ("modified", "string"),
    ("page_count", "int"),
    ("path", "string"),
)
_EDGE_KEYS = (("label", "string"), ("pages", "string"), ("count", "int"))


def export_format(path: Path, format: str | None = None) -> ExportFormat:
    """Choose the export format: the one given, else from the file extension.

    Args:
        path: Output file.
        format: "csv", "graphml", "json" or None.

    Raises:
        ValueError: If the format is unknown or cannot be told from the extension.
    """
    if format is None:
        found = _SUFFIXES.get(path.suffix.lower())
        if found is None:
            raise ValueError(
                f"cannot tell the export format from {path.name!r}; "
                "give a format: csv, graphml or json"
            )
        return found
    if format not in _SUFFIXES.values():
        raise ValueError(f"unknown export format {format!r}; use csv, graphml or json")
    return cast(ExportFormat, format)


def node_fields(doc: DocumentDetails) -> dict[str, Any]:
    """Return a document as plain JSON-ready fields (also used by the CLI's --json)."""
    return {
        "id": doc.id,
        "status": doc.status,
        "labels": list(doc.labels),
        "title": doc.title,
        "author": doc.author,
        "created": doc.created.isoformat() if doc.created else None,
        "modified": doc.modified.isoformat() if doc.modified else None,
        "page_count": doc.page_count,
        "path": str(doc.path) if doc.path else None,
    }


def export_graph(store: Store, out_path: Path, format: str | None = None) -> Path:
    """Write the whole graph to a file.

    Args:
        store: The open store.
        out_path: Output file; parent folders are created.
        format: "csv", "graphml" or "json"; None picks it from the extension.

    Returns:
        The written path.
    """
    chosen = export_format(out_path, format)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="") as handle:
        if chosen == "csv":
            _write_csv(store, handle)
        elif chosen == "graphml":
            _write_graphml(store, handle)
        else:
            _write_json(store, handle)
    return out_path


def _write_csv(store: Store, handle: TextIO) -> None:
    writer = csv.writer(handle)
    writer.writerow(["source_id", "target_id", "label", "pages", "count"])
    for source, target, label, pages, count in store.iter_edges():
        writer.writerow([source, target, label, ";".join(map(str, pages)), count])


def _data(key: str, value: object) -> str:
    return f'      <data key="{key}">{escape(str(value))}</data>\n'


def _write_graphml(store: Store, handle: TextIO) -> None:
    handle.write('<?xml version="1.0" encoding="UTF-8"?>\n')
    handle.write('<graphml xmlns="http://graphml.graphdrawing.org/xmlns">\n')
    for name, kind in _NODE_KEYS:
        handle.write(f'  <key id="n_{name}" for="node" attr.name="{name}" attr.type="{kind}"/>\n')
    for name, kind in _EDGE_KEYS:
        handle.write(f'  <key id="e_{name}" for="edge" attr.name="{name}" attr.type="{kind}"/>\n')
    handle.write('  <graph id="references" edgedefault="directed">\n')
    for doc in store.documents():
        fields = node_fields(doc)
        fields["labels"] = ";".join(doc.labels)
        handle.write(f"    <node id={quoteattr(doc.id)}>\n")
        for name, _ in _NODE_KEYS:
            if fields[name] is not None:
                handle.write(_data(f"n_{name}", fields[name]))
        handle.write("    </node>\n")
    for source, target, label, pages, count in store.iter_edges():
        handle.write(f"    <edge source={quoteattr(source)} target={quoteattr(target)}>\n")
        handle.write(_data("e_label", label))
        handle.write(_data("e_pages", ";".join(map(str, pages))))
        handle.write(_data("e_count", count))
        handle.write("    </edge>\n")
    handle.write("  </graph>\n</graphml>\n")


def _write_json(store: Store, handle: TextIO) -> None:
    handle.write('{"nodes": [')
    for i, doc in enumerate(store.documents()):
        handle.write(("," if i else "") + "\n  " + json.dumps(node_fields(doc)))
    handle.write('\n], "edges": [')
    for i, (source, target, label, pages, count) in enumerate(store.iter_edges()):
        edge = {
            "source": source,
            "target": target,
            "label": label,
            "pages": list(pages),
            "count": count,
        }
        handle.write(("," if i else "") + "\n  " + json.dumps(edge))
    handle.write("\n]}\n")
