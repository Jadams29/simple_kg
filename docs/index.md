<!-- docs/index.md -->
# simple-kg

**simple-kg** finds which documents reference which, across a folder of PDFs.

It reads each PDF, finds references to other documents using your own labelled regular
expressions, and stores every connection, with the pages it appears on, in one local SQLite file.
You can then answer two questions in a fraction of a second:

- *What does document A reference, and on which pages?*
- *Which documents reference document B, and on which pages of each?*

and explore the connections as an interactive 2D or 3D graph in your browser.

## How it works

1. You describe what a document ID looks like in `simple-kg.yaml› (for example `123A4567› or
   `DBR-0000042›), each pattern with a label.
2. `simple-kg ingest ./pdfs› reads every PDF. A PDF's own ID comes from its filename; every other ID
   found in its text becomes a reference, with the pages it was seen on.
3. `simple-kg refs›, `cited-by›, `show› and the Python API answer questions from the database.
4. `simple-kg serve› opens the viewer: tick documents, see their neighbourhood, and export it as one
   HTML file anyone can open.
5. Later, `simple-kg update› reads only new and changed PDFs and notes the ones that have gone.

## At a glance

| | |
|---|---|
| Input | Local PDFs with a text layer (no OCR) |
| Matching | Labelled regex rules; several patterns may share a label |
| Storage | One SQLite file, `./simple_kg.db› by default |
| Interfaces | `simple-kg› command, Python API, browser viewer |
| Viewer | 2D and 3D; export any drawn graph as one offline HTML file |
| Scale | Designed for 20,000-40,000 PDFs; reads in parallel, re-reads only what changed |

## Where to go next

- New here: [Getting started](getting-started.md).
- Writing patterns: [Rules file](guide/rules.md) and [Configuration](guide/configuration.md).
- Every command: [CLI reference](guide/cli.md).
- From code: [Python API](reference/api.md).
