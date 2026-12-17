<!-- docs/guide/cli.md -->
# CLI reference

Run `simple-kg COMMAND --help` for every option. Full behaviour: [API and CLI spec](../specs/api-cli.md).

## Global options

| Option | Meaning |
|---|---|
| `--config PATH`, `-c` | Config file (default `./simple-kg.yaml`) |
| `--db PATH` | Database file (default: `db` in the config, else `./simple_kg.db`) |
| `--version` | Show the version |

## Commands

| Command | Does |
|---|---|
| `simple-kg ingest [DIR ...] [--force] [--reprocess] [--workers N] [--timeout S]` | Read new and changed PDFs |
| `simple-kg update [DIR ...] [same options]` | As ingest, and mark PDFs that have gone |
| `simple-kg refs ID [--label L]` | What a document references, with pages |
| `simple-kg cited-by ID [--label L]` | Where a document is referenced, by source document, with pages |
| `simple-kg show ID` | Document details |
| `simple-kg list [--status ingested\|referenced] [--label L]` | List documents |
| `simple-kg overlaps` | Text matched by rules with different labels |
| `simple-kg stats` | Totals |
| `simple-kg report [RUN]` | Issues from the last (or a given) run |
| `simple-kg check PDF` | Dry run on one PDF; nothing is stored |
| `simple-kg remove ID [--yes]` | Remove a document (asks first) |
| `simple-kg export -o FILE [--format csv\|graphml\|json]` | Export the graph |

Query commands accept `--json`. With no folder, `ingest` uses `roots` from the config; `update`
falls back to every folder ingested before. Only `ingest` and `update` create a database.

## Exit codes

| Code | Meaning |
|---|---|
| 0 | Success (including runs that skipped some PDFs) |
| 1 | Unknown document ID or run |
| 2 | Invalid command line |
| 3 | Configuration or rules error |
| 4 | Rules changed: re-run with `--reprocess` |
| 5 | No database, unusable database, or folder not found |

!!! note "Planned"
    `simple-kg serve` (the interactive graph viewer, with an Export HTML button) arrives in step 7.
    See the [plan](../plan.md).
