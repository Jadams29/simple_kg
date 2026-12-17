<!-- docs/concepts/storage.md -->
# Storage model

Everything lives in one SQLite file (default `./simple_kg.db› in the folder you run from). You can
copy it, back it up, or open it with any SQLite tool. The viewer opens it read-only.

| Table | Holds |
|---|---|
| `documents› | One row per ID: status (`ingested› / `referenced›), own labels, file path, title, author, dates, page count |
| `edges› | One row per source, target and label, with the sorted page list and match count |
| `files› | One row per PDF read: size, date and content hash (to skip unchanged files), the rules used |
| `label_overlaps› | Text on a page that matched rules with different labels |
| `runs›, `run_issues› | History of ingest/update runs and the files they skipped |
| `roots›, `settings› | Folders ingested before; the rules fingerprint and other settings |

Data changes only when a PDF is read again, when `update› finds a PDF missing, or with `remove›.
A referenced-only document that nothing references any more is deleted automatically.

The full behaviour is in the [storage spec](../specs/storage.md).
