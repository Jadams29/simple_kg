<!-- docs/getting-started.md -->
# Getting started

## Install

From the internal GitLab package registry (its PyPI address is under **Deploy > Package registry**
in the GitLab project):

```bash
uv tool install simple-kg --index <your-gitlab-pypi-url>
```

Check it works:

```bash
simple-kg --version
```

## First run

1. Copy `simple-kg.example.yaml` to `simple-kg.yaml` and edit the [rules](guide/rules.md).
2. Build the database from a folder of PDFs:

    ```bash
    simple-kg ingest ./pdfs
    ```

    This creates `simple_kg.db` in the directory you run the command from.

3. Ask questions:

    ```bash
    simple-kg refs 123A4567
    simple-kg cited-by ABC-1234567
    ```

4. Explore the graph: `simple-kg serve` opens the [viewer](guide/viewer.md) in your browser.
