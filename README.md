<!-- README.md -->
# simple-kg

Find which documents reference which, across a folder of PDFs.

simple-kg reads PDFs, finds references to other documents using your own labelled regular
expressions, and stores every connection, with the pages it appears on, in one local SQLite file.
You can then ask:

- *What does document A reference, and on which pages?*
- *Which documents reference document B, and on which pages of each?*

and explore the connections as an interactive 2D or 3D graph in your browser.

## Install

simple-kg is published to our GitLab package registry. Use the project's PyPI address (GitLab shows
it under **Deploy > Package registry**; it ends in `/api/v4/projects/<id>/packages/pypi/simple`):

```bash
uv tool install simple-kg --index <gitlab-pypi-url>          # the simple-kg command, anywhere
# or, inside another uv project:
uv add simple-kg --index <gitlab-pypi-url>
```

A private project also needs a GitLab token; see GitLab's "Install from the PyPI package registry".
Requires Python 3.12 or newer. PDFs must have a text layer (no OCR).

## Quick start

1. Copy [`simple-kg.example.yaml`](simple-kg.example.yaml) to `simple-kg.yaml` and edit the rules.
   Try them on one PDF first:

    ```bash
    simple-kg check ./pdfs/123A4567.pdf
    ```

2. Read the PDFs (creates `simple_kg.db` here; later runs only read new and changed files):

    ```bash
    simple-kg ingest ./pdfs
    ```

3. Ask questions:

    ```bash
    simple-kg refs 123A4567        # what 123A4567 references, with pages
    simple-kg cited-by DBR-0000042 # where DBR-0000042 is referenced, by document, with pages
    simple-kg show 123A4567        # title, author, dates, file
    ```

4. Explore and share:

    ```bash
    simple-kg serve                # opens the viewer; tick documents to draw them
    ```

    **Export HTML** in the viewer saves the drawn graph as one file anyone can open offline.

Run `simple-kg --help` for every command (`update`, `list`, `stats`, `report`, `export`, ...).

## From Python

```python
from simple_kg import KnowledgeGraph

with KnowledgeGraph.from_config() as kg:  # reads ./simple-kg.yaml
    kg.ingest()
    for ref in kg.references_from("123A4567"):
        print(ref.target_id, ref.label, ref.pages)
```

## Documentation

The full guide is in `docs/` (build it with `uv run --group docs mkdocs serve`).

## Releasing (maintainers)

1. Set the new version in `pyproject.toml` (for example `0.2.0`) and commit.
2. Tag that commit and push the tag:

    ```bash
    git tag v0.2.0
    git push origin v0.2.0
    ```

GitLab CI runs all checks, then builds the package and publishes it to this project's package
registry. Ordinary pushes only run the checks. The tag must match the version in `pyproject.toml`.

## Licence

GPL-3.0; see [LICENSE](LICENSE). The bundled force-graph and 3d-force-graph libraries are MIT
licensed; see `src/simple_kg/viewer/assets/THIRD_PARTY_NOTICES.md`.
