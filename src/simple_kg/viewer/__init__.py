# src/simple_kg/viewer/__init__.py
"""Graph selection and HTML output for the viewer (docs/specs/viewer.md)."""

import html
import json
import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime
from functools import cache
from importlib.resources import files
from pathlib import Path
from typing import Any, Literal

from simple_kg.export import node_fields
from simple_kg.store import Store

Direction = Literal["out", "in", "both"]
Mode = Literal["2d", "3d"]
DEFAULT_MAX_NODES = 5000

_LIBRARIES: dict[str, str] = {"2d": "force-graph.min.js", "3d": "3d-force-graph.min.js"}
_PLACEHOLDER = re.compile(r"__(TITLE|CSS|LIBRARY|DATA|APP|MODE)__")
# Characters that could end the <script> element or start markup, as JSON escapes.
_JSON_ESCAPES = str.maketrans({c: f"\\u{ord(c):04x}" for c in "<>&"})


@dataclass(frozen=True, slots=True)
class GraphView:
    """The documents and references to draw.

    Attributes:
        nodes: One dict per document, sorted by ID: the export fields plus start (ticked),
            distance (steps from a start document), out_total and in_total (references in
            the whole database, for "N more not in this graph").
        links: One dict per reference between included documents: source, target, label,
            pages, count.
        left_out: Documents within reach that were dropped by the max_nodes cap.
    """

    nodes: list[dict[str, Any]]
    links: list[dict[str, Any]]
    left_out: int


def select_graph(
    store: Store,
    start: Sequence[str],
    *,
    hops: int = 1,
    direction: Direction = "both",
    labels: Sequence[str] | None = None,
    max_nodes: int = DEFAULT_MAX_NODES,
) -> GraphView:
    """Choose the documents and references to draw (spec §3).

    Args:
        store: The open store.
        start: Normalised IDs of the ticked documents (all must exist).
        hops: Reference steps out from the start documents.
        direction: Follow references made ("out"), received ("in"), or "both".
        labels: Only follow and draw references with these labels; None means all.
        max_nodes: Most documents to include; the start documents are always kept, then the
            nearest, then the most connected.

    Returns:
        The graph to draw.
    """
    distance = dict.fromkeys(start, 0)
    frontier = set(distance)
    for step in range(1, hops + 1):
        if not frontier:
            break
        frontier = store.neighbours(frontier, direction=direction, labels=labels) - distance.keys()
        distance.update(dict.fromkeys(frontier, step))
    totals = store.reference_totals(distance, labels=labels)
    kept = sorted(distance, key=lambda doc: (distance[doc], -sum(totals[doc]), doc))
    kept = kept[: max(max_nodes, len(start))]
    left_out = len(distance) - len(kept)
    nodes = []
    for doc_id in sorted(kept):
        doc = store.document(doc_id)
        if doc is None:  # pragma: no cover - IDs come from the same database
            continue
        out_total, in_total = totals[doc_id]
        nodes.append(
            {
                **node_fields(doc),
                "start": distance[doc_id] == 0,
                "distance": distance[doc_id],
                "out_total": out_total,
                "in_total": in_total,
            }
        )
    links = [
        {"source": s, "target": t, "label": label, "pages": list(pages), "count": count}
        for s, t, label, pages, count in store.edges_among(kept, labels=labels)
    ]
    return GraphView(nodes, links, left_out)


def filter_view(
    view: GraphView,
    *,
    hide_status: Collection[str] = (),
    hide_labels: Collection[str] = (),
    hide_unconnected: bool = False,
) -> GraphView:
    """Apply the page's show/hide filters, so an export holds exactly what is drawn.

    Mirrors the filters in graph.js: a hidden status hides its documents and their
    references; a hidden label hides its references; "hide unconnected" then hides
    documents with no shown reference, except the start documents.

    Args:
        view: The selected graph.
        hide_status: Statuses to hide ("ingested", "referenced").
        hide_labels: Reference labels to hide.
        hide_unconnected: Hide documents left without a shown reference.

    Returns:
        The filtered graph (left_out unchanged).
    """
    nodes = [node for node in view.nodes if node["status"] not in hide_status]
    shown = {node["id"] for node in nodes}
    links = [
        link
        for link in view.links
        if link["label"] not in hide_labels and link["source"] in shown and link["target"] in shown
    ]
    if hide_unconnected:
        linked = {link["source"] for link in links} | {link["target"] for link in links}
        nodes = [node for node in nodes if node["start"] or node["id"] in linked]
    return GraphView(nodes, links, view.left_out)


@cache
def asset(name: str) -> str:
    """Return the text of a file in simple_kg/viewer/assets."""
    return files("simple_kg.viewer").joinpath("assets", name).read_text(encoding="utf-8")


def embed_json(data: object) -> str:
    """Return JSON that is safe inside a <script> element (no <, > or & characters)."""
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).translate(_JSON_ESCAPES)


def render_html(view: GraphView, *, mode: Mode, title: str, meta: dict[str, str]) -> str:
    """Return a standalone interactive HTML page for the graph (spec §4).

    The page contains only the given graph, one drawing library (2D or 3D), and makes no
    network requests.

    Args:
        view: The graph to draw.
        mode: "2d" or "3d".
        title: Page title.
        meta: Shown in the title block: made (date and time) and source (database name).

    Raises:
        ValueError: If mode is not "2d" or "3d".
    """
    if mode not in _LIBRARIES:
        raise ValueError(f"mode must be 2d or 3d, not {mode!r}")
    data = {"nodes": view.nodes, "links": view.links, "left_out": view.left_out, "meta": meta}
    values = {
        "TITLE": html.escape(title),
        "CSS": asset("graph.css"),
        "LIBRARY": asset(_LIBRARIES[mode]),
        "DATA": embed_json(data),
        "APP": asset("graph.js"),
        "MODE": mode,
    }
    return _PLACEHOLDER.sub(lambda m: values[m.group(1)], asset("export.html"))


def graph_meta(source: Path) -> dict[str, str]:
    """Return the title-block details: when the graph was made and from which database."""
    return {"made": datetime.now().astimezone().strftime("%Y-%m-%d %H:%M"), "source": source.name}


def export_page(view: GraphView, *, mode: Mode, source: Path) -> str:
    """Return the standalone HTML file for a graph, titled after its start documents.

    Args:
        view: The graph to draw.
        mode: "2d" or "3d".
        source: The database the graph came from (its name is shown in the file).
    """
    starts = [node["id"] for node in view.nodes if node["start"]]
    title = "simple-kg: " + ", ".join(starts[:3]) + (" …" if len(starts) > 3 else "")
    return render_html(view, mode=mode, title=title, meta=graph_meta(source))


def write_html(view: GraphView, out_path: Path, *, mode: Mode, source: Path) -> Path:
    """Write the standalone HTML file for a graph.

    Args:
        view: The graph to draw.
        out_path: File to write; parent folders are created.
        mode: "2d" or "3d".
        source: The database the graph came from (its name is shown in the file).

    Returns:
        The written path.
    """
    page = export_page(view, mode=mode, source=source)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(page, encoding="utf-8")
    return out_path
