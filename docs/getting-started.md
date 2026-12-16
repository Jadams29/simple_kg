<!-- docs/getting-started.md -->
# Getting started

## Install

From the internal GitLab package registry (index URL provided by your team):

```bash
uv add simple-kg --index <your-gitlab-pypi-url>
```

Check it works:

```bash
uv run simple-kg --version
```

## First run

!!! note "Planned"
    This feature is designed but not implemented yet. See the [plan](plan.md) for status.

1. Create `simple-kg.yaml` with your [rules](guide/rules.md).
2. Build the database from a folder of PDFs:

    ```bash
    uv run simple-kg ingest ./pdfs
    ```

    This creates `simple_kg.db` in the directory you run the command from.

3. Ask questions:

    ```bash
    uv run simple-kg refs 123A4567
    uv run simple-kg cited-by ABC-1234567
    ```

4. Open a graph: `uv run simple-kg viz --start 123A4567 -o graph.html`.
