<!-- docs/index.md -->
# simple-kg

**simple-kg** reads a PDF or a directory of PDFs, finds references to other documents using your own
labelled regular expressions, and stores the document-to-document connections in a local SQLite
database you can query and explore as an interactive 2D/3D graph.

- *What does Document A reference, and on which pages?*
- *Which documents reference Document B, and on which pages of each?*

!!! warning "Status: early development"
    Only the package scaffold exists today. Pages marked **Planned** describe the agreed design; the
    [plan](plan.md) tracks progress.

## At a glance

| | |
|---|---|
| Input | Local PDFs with a text layer (no OCR) |
| Matching | Labelled regex rules; several patterns may share a label |
| Storage | One SQLite file, `./simple_kg.db` by default |
| Viewer | Self-contained HTML using force-graph / 3d-force-graph |
| Scale target | 20,000-40,000 PDFs |
