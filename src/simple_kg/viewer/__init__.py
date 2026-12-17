# src/simple_kg/viewer/__init__.py
"""Graph selection and HTML output for the viewer (docs/specs/viewer.md)."""

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Literal

from simple_kg.export import node_fields
from simple_kg.store import Store

Direction = Literal["out", "in", "both"]
DEFAULT_MAX_NODES = 5000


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
