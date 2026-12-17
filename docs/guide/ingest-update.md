<!-- docs/guide/ingest-update.md -->
# Ingest and update

```bash
simple-kg ingest ./pdfs             # read new and changed PDFs
simple-kg update                    # the same for every folder read before, and note missing PDFs
simple-kg report                    # what the last run did, and any problems
```

| Command / option | What it does |
|---|---|
| `ingest [DIR ...]› | Reads new and changed PDFs under the folders (default: `roots› in the config) |
| `update [DIR ...]› | As `ingest›; also marks documents whose PDF has gone (default: every folder ingested before) |
| `--force› | Read files again even if unchanged |
| `--reprocess› | Apply changed rules: reads everything again |
| `--workers N› | PDFs read in parallel (default: config, else one per CPU) |
| `--timeout S› | Seconds allowed per PDF (default: config, else 300) |
| `--json› | Print the run summary as JSON |
| `check PDF› | Show what the rules find in one PDF; nothing is stored |
| `report [RUN]› | Counts and problems of the last (or a given) run |
| `remove ID [--yes]› | Remove one document's details and references (asks first) |

## What happens to each PDF

- Its **own ID** comes from the filename, with any revision suffix removed (`123A4567 Rev B.pdf› is
  `123A4567›). A filename with no ID uses the file name itself, with the label `unknown›.
- Every other ID in its text becomes a **reference**, with the pages it appears on. Its own ID in
  page headers is ignored.
- Title, author, dates and page count are kept.
- If two PDFs have the same ID, the last one in path order is used and the others are reported.
- **Unchanged** files (same size and date, or same content) are skipped, so updates are quick.
- Password-protected, corrupt and unreadable PDFs are skipped and listed in the report. So is a PDF
  that takes longer than the time limit; the run carries on.

## What is kept and replaced

- Reading a document again replaces its details and the references it makes. References *to* it from
  other documents are untouched.
- A document whose PDF has gone is never deleted: it becomes **referenced only**, keeping the
  references others make to it.
- Each file is saved as it finishes, so an interrupted run loses nothing; run the command again.

## From Python

On Windows, code that calls `ingest›/`update› with several workers must sit under
`if __name__ == "__main__":› (a Python rule for process pools; the command line handles it itself).
