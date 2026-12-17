<!-- docs/index.md -->
# simple-kg

**simple-kg** reads a PDF or a directory of PDFs, finds references to other documents using your own
labelled regular expressions, and stores the document-to-document connections in a local SQLite
database you can query and explore as an interactive 2D/3D graph.

- *What does Document A reference, and on which pages?*
- *Which documents reference Document B, and on which pages of each?*

!!! warning "Status: early development"
    Reading PDFs, storage, queries, the CLI and the viewer work. Still to come: a 40,000-PDF speed
    benchmark and publishing to the package registry; the [plan](plan.md) tracks progress.

## At a glance

| | |
|---|---|
| Input | Local PDFs with a text layer (no OCR) |
| Matching | Labelled regex rules; several patterns may share a label |
| Storage | One SQLite file, `./simple_kg.db` by default |
| Viewer | `simple-kg serve` in the browser; export any graph as one offline 2D/3D HTML file |
| Scale target | 20,000-40,000 PDFs |
