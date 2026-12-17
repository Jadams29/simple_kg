<!-- docs/guide/ingest-update.md -->
# Ingest and update

!!! note "Planned"
    This feature is designed but not implemented yet. See the [plan](../plan.md) for status.

| Command | What it does |
|---|---|
| `simple-kg ingest DIR` | Processes new and changed PDFs under `DIR`. |
| `simple-kg update DIR` | As `ingest`, and marks documents whose PDF is no longer under `DIR`. |
| `--force` | Re-process files even if unchanged. |
| `--reprocess` | Re-process everything after the rules changed. |

Behaviour:

- A PDF's own ID comes from its filename (revision suffix stripped). If no ID is found, the filename
  stem is used and flagged in the run report.
- Re-processing a document replaces its details and outgoing references; references *to* it from other
  documents are untouched.
- Missing PDFs are never deleted; the document turns "referenced only".
- Runs are resumable: each file is committed as it finishes.
- Password-protected, corrupt and unreadable PDFs are ignored and listed in the run report.
- PDFs are read in parallel (`workers` in `simple-kg.yaml`, default one per CPU). A PDF taking longer than
  `file_timeout_seconds` (default 300; `null` for no limit) is skipped and reported, and the run continues.
