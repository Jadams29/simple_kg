<!-- docs/concepts/storage.md -->
# Storage model

!!! note "Status"
    The store is implemented; the ingest/update commands that drive it are planned. Full behaviour: [storage spec](../specs/storage.md).

One SQLite file (default `./simple_kg.db` in the working directory):

- **documents** - one row per ID: label, status (`ingested` / `referenced`), file path, hash, PDF
  metadata (title, author, dates, page count).
- **edges** - one row per source → target with its label and sorted page list.
- **runs** and **conflicts** - history of ingest runs and label clashes.

Data is overwritten only when a PDF whose ID is already stored is processed again.
