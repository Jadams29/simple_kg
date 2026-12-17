<!-- docs/specs/api-cli.md -->
# Spec: Python API and command line

**Status:** approved · **Step:** 6 · **Tests:** `tests/test_api.py`, `tests/test_cli.py`

## 1. Purpose
Define what users of the package call and type, what they get back, and how errors are reported. The
CLI is a thin layer over the Python API, so both always behave the same.

## 2. Configuration lookup
- `--config PATH` / `KnowledgeGraph.from_config(PATH)`; otherwise `./simple-kg.yaml` if it exists.
- `--db PATH` overrides the config's `db`; default `./simple_kg.db` (current working directory).
- Commands that need rules (`ingest`, `update`, `check`) fail with a clear message if no config is found.
- Query commands work without a config. IDs you type are normalised with the config's revision pattern,
  or the default one if there is no config.

## 3. Python API
```python
from simple_kg import KnowledgeGraph

with KnowledgeGraph.from_config("simple-kg.yaml") as kg:          # or KnowledgeGraph(db, rules=...)
    summary = kg.ingest("./pdfs")                                  # RunSummary
    summary = kg.update()                                          # config roots, else all recorded roots
    kg.references_from("123a4567")                                 # list[Reference]
    kg.referenced_by("ABC-1234567", label="document")              # list[ReferencedIn]
    kg.document("123A4567")                                        # DocumentDetails | None
    kg.documents(status="referenced", label="dbr")                 # list[DocumentDetails]
    kg.overlaps()                                                  # page- and document-level overlaps
    kg.stats()                                                     # counts (see §5 stats)
    kg.check("some.pdf")                                           # dry run, no database needed
    kg.export("graph.graphml", format="graphml")                   # csv | graphml | json
    kg.remove("123A4567")                                          # bool
```
- `ingest`/`update` accept one folder, several, or none (config roots; `update` then falls back to all
  recorded roots), plus `force`, `reprocess`, `workers`, `file_timeout`, `progress`.
- Errors are exceptions: `ConfigError`, `RulesError`, `RulesChangedError`, `StoreError`,
  `FileNotFoundError`. Skipped PDFs are **not** errors; they are in the `RunSummary`.
- Unknown IDs: `document()` returns `None`; `references_from`/`referenced_by` return `[]`.
- `render_graph` is specified in the viewer spec (step 7).
- Windows: code that calls `ingest`/`update` with `workers > 1` must sit under
  `if __name__ == "__main__":` (Python's rule for process pools); the CLI handles this itself.

## 4. Commands
| Command | Does |
|---|---|
| `simple-kg ingest [DIR ...] [--force] [--reprocess] [--workers N] [--timeout S]` | Process new/changed PDFs |
| `simple-kg update [DIR ...] [same options]` | As ingest, plus mark missing files |
| `simple-kg refs ID [--label L]` | What ID references, with pages |
| `simple-kg cited-by ID [--label L]` | Where ID is referenced, grouped by source document, with pages |
| `simple-kg show ID` | Document details and its labels |
| `simple-kg list [--status S] [--label L]` | Documents |
| `simple-kg overlaps` | Label overlaps (page-level and document-level) |
| `simple-kg stats` | Totals |
| `simple-kg report [RUN_ID]` | Issues from the last (or given) run |
| `simple-kg check PDF` | Dry run: own ID and matches per page; nothing stored |
| `simple-kg remove ID [--yes]` | Remove a document (asks for confirmation unless `--yes`) |
| `simple-kg export -o FILE [--format csv\|graphml\|json]` | Export the graph (format from extension by default) |

All query commands accept `--json`. Global options: `--config`, `--db`, `--version`.

## 5. Output
Text (default):
```text
$ simple-kg refs 123a4567
123A4567 references 2 documents
  ABC-1234567  document  pages 3, 7, 12
  DBR-0000042  dbr       page 5

$ simple-kg cited-by ABC-1234567
ABC-1234567 is referenced by 2 documents
  123A4567  document  pages 3, 7, 12
  456B7890  document  page 2
```
JSON (`--json`), one object on stdout:
```json
{"id": "123A4567", "references": [{"target": "ABC-1234567", "label": "document", "pages": [3, 7, 12]}]}
{"id": "ABC-1234567", "referenced_by": [{"source": "123A4567", "label": "document", "pages": [3, 7, 12]}]}
```
- `stats`: documents (ingested / referenced), references, labels with counts, label overlaps, last run.
- `ingest`/`update`: a progress bar on stderr (only in an interactive terminal), then the run summary on
  stdout (storage spec §5); `--json` prints the counts and issues instead.
- Export formats:
    - **CSV**: `source_id,target_id,label,pages,count` with pages as `3;7;12`.
    - **GraphML** (opens in Gephi): nodes carry status, labels, title, author, dates, page_count, path;
      edges carry label, pages, count.
    - **JSON**: `{"nodes": [...], "edges": [...]}` with the same fields.

## 6. Exit codes
| Code | Meaning |
|---|---|
| 0 | Success (including runs that skipped some PDFs) |
| 1 | Unknown document ID (`refs`, `cited-by`, `show`, `remove`) |
| 2 | Invalid command line (Typer's standard) |
| 3 | Configuration or rules error |
| 4 | Rules changed: re-run with `--reprocess` |
| 5 | Database cannot be used (e.g. made by a newer simple-kg) or folder not found |

Errors go to stderr as one line starting `error:`.

## 7. Decisions from review
- Unknown IDs: `refs`, `cited-by`, `show` and `remove` print `error: unknown document ID` and exit 1;
  a known ID with no references prints an empty list and exits 0.
- `remove` asks `Remove ID? [y/N]` and does nothing unless answered `y`; `--yes` skips the question.
- Command names as in §4.

## 8. Out of scope
The HTML viewer (`viz`, step 7), a web server, editing documents by hand other than `remove`.
