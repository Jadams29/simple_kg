<!-- docs/getting-started.md -->
# Getting started

## Install

simple-kg is published to the internal GitLab package registry. Its PyPI address is shown in the
GitLab project under **Deploy > Package registry** and ends in `/packages/pypi/simple›.

```bash
uv tool install simple-kg --index <gitlab-pypi-url>
simple-kg --version
```

`uv tool install› puts the `simple-kg› command on your PATH. To use it from Python inside another
project, run `uv add simple-kg --index <gitlab-pypi-url>› there instead. Python 3.12 or newer is
needed.

## First run

Work in a folder of your choice; the database and config live there.

1. **Write the rules.** Copy `simple-kg.example.yaml› from the repository to `simple-kg.yaml› and edit
   the patterns to match your document IDs ([Rules file](guide/rules.md)):

    ```yaml
    roots:
      - ./pdfs
    rules:
      - label: document
        pattern: '\b\d{3}[A-Za-z]\d{4}\b'
      - label: dbr
        pattern: '\bDBR-\d{7}\b'
    ```

2. **Try them on one PDF.** Nothing is stored:

    ```bash
    simple-kg check ./pdfs/001A0000.pdf
    ```

3. **Read all the PDFs.** This creates `simple_kg.db›:

    ```bash
    simple-kg ingest ./pdfs
    ```

4. **Ask questions:**

    ```text
    $ simple-kg refs 001a0000
    001A0000 references 4 documents
      002A0000     document  page 1
      002A0001     document  page 2
      002A0002     document  page 3
      DBR-0000001  dbr       pages 1, 2, 3
    ```

5. **Explore the graph:** `simple-kg serve› opens the [viewer](guide/viewer.md) in your browser.

6. **Keep it current:** when PDFs are added, changed or removed, run `simple-kg update›. Only changed
   files are read again.
