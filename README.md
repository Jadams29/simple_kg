<!-- README.md -->
# simple-kg

Find which documents reference which, across a folder of PDFs.

simple-kg reads PDFs, finds references to other documents using your own labelled regular
expressions, and stores every connection, with the pages it appears on, in one local SQLite file.
Then it answers two questions in a fraction of a second:

- *What does document A reference, and on which pages?*
- *Which documents reference document B, and on which pages of each?*

You can also explore the connections as an interactive 2D or 3D graph in your browser, and export
any graph you draw as one HTML file that anyone can open offline.

## Features

- **Your own ID formats**: regex rules with labels (for example `document› and `dbr›); several
  patterns can share a label. IDs are uppercased and revision suffixes (`Rev B›) removed.
- **Pages for every reference**, plus each PDF's title, author, dates and page count.
- **Fast updates**: only new and changed PDFs are read again; missing PDFs are noted, never deleted.
- **Built for large collections** (20,000-40,000 PDFs): parallel reading, a time limit per PDF,
  password-protected and corrupt files skipped and reported.
- **Command line, Python API and browser viewer**, all on the same database.
- **Exports**: CSV, GraphML (Gephi), JSON, and standalone 2D/3D HTML graphs.

## Install

simple-kg is published to our GitLab package registry. Its PyPI address is in the GitLab project
under **Deploy > Package registry** and ends in `/packages/pypi/simple›.

```bash
uv tool install simple-kg --index <gitlab-pypi-url>    # the simple-kg command, anywhere
uv add simple-kg --index <gitlab-pypi-url>             # or, as a dependency of another uv project
```

A private project also needs a GitLab token; see GitLab's "Install from the PyPI package
registry". Requires Python 3.12 or newer. PDFs must have a text layer (no OCR).

## Quick start

1. Copy [`simple-kg.example.yaml›](simple-kg.example.yaml) to `simple-kg.yaml› in your working
   folder and edit the rules:

    ```yaml
    roots:
      - ./pdfs
    rules:
      - label: document
        pattern: '\b\d{3}[A-Za-z]\d{4}\b'      # 123A4567
      - label: dbr
        pattern: '\bDBR-\d{7}\b'                # DBR-0000042
    ```

2. Try the rules on one PDF (nothing is stored), then read them all:

    ```bash
    simple-kg check ./pdfs/001A0000.pdf
    simple-kg ingest ./pdfs                     # creates simple_kg.db here
    ```

3. Ask questions:

    ```text
    $ simple-kg refs 001a0000
    001A0000 references 4 documents
      002A0000     document  page 1
      002A0001     document  page 2
      002A0002     document  page 3
      DBR-0000001  dbr       pages 1, 2, 3

    $ simple-kg cited-by DBR-0000001
    DBR-0000001 is referenced by 1 document
      001A0000  dbr  pages 1, 2, 3
    ```

4. Explore: `simple-kg serve› opens the viewer. Tick documents in the list to draw them and what
   they connect to; click a document for its details; **Export HTML** saves the graph as one file.

5. Keep it current: `simple-kg update› reads only what changed.

## Commands

| Command | Does |
|---|---|
| `ingest [DIR ...]› | Read new and changed PDFs |
| `update [DIR ...]› | As ingest, and mark PDFs that have gone |
| `refs ID› | What a document references, with pages |
| `cited-by ID› | Where a document is referenced, by document, with pages |
| `show ID› | A document's details |
| `list›, `stats›, `overlaps›, `report› | Documents, totals, label clashes, last run's problems |
| `check PDF› | Try the rules on one PDF without storing anything |
| `remove ID› | Remove a document (asks first) |
| `export -o FILE› | Whole graph as CSV, GraphML or JSON |
| `serve› | Open the graph viewer in the browser |

Query commands take `--json›. Global options: `--config FILE›, `--db FILE›. See `simple-kg --help›.

## From Python

```python
from simple_kg import KnowledgeGraph

with KnowledgeGraph.from_config() as kg:  # reads ./simple-kg.yaml
    kg.ingest()
    for ref in kg.references_from("001A0000"):
        print(ref.target_id, ref.label, ref.pages)
    kg.render_graph("graph.html", ["001A0000"], mode="3d")
```

## Documentation

The full guide (configuration, rules, viewer, Python API, design specs) is in `docs/›. View it
locally with `uv run --group docs mkdocs serve›; CI also publishes it with GitLab Pages.

## Development

```bash
uv sync --all-groups
uv run pytest && uv run mypy && uv run ruff format --check . && uv run ruff check .
```

See `docs/development.md› for the code layout and CI.

## Releasing

1. Set the new version in `pyproject.toml› (for example `0.2.0›) and commit.
2. Tag that commit and push the tag:

    ```bash
    git tag v0.2.0
    git push origin v0.2.0
    ```

GitLab CI runs all checks, then builds the package and publishes it to this project's package
registry. Ordinary pushes only run the checks. The tag must match the version in `pyproject.toml›.

## Licence

GPL-3.0; see [LICENSE](LICENSE). The bundled force-graph and 3d-force-graph libraries are MIT
licensed; see `src/simple_kg/viewer/assets/THIRD_PARTY_NOTICES.md›.
