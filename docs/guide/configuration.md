<!-- docs/guide/configuration.md -->
# Configuration

simple-kg reads `simple-kg.yaml› from the folder you run it in (or the file given with
`--config›). Only `rules› is required; the rest have defaults. A commented example is
`simple-kg.example.yaml› at the top of the repository.

```yaml
db: simple_kg.db
roots:
  - ./pdfs
workers: 4
file_timeout_seconds: 300
regex_timeout_seconds: 1.0
rules:
  - label: document
    pattern: '\b\d{3}[A-Za-z]\d{4}\b'
  - label: dbr
    pattern: '\bDBR-\d{7}\b'
```

| Key | Default | Meaning |
|---|---|---|
| `rules› | (required) | Ordered list of `label› + `pattern›; see [Rules file](rules.md) |
| `db› | `simple_kg.db› | Database file; `--db› on the command line overrides it |
| `roots› | none | Folders that `ingest› reads when you name none |
| `workers› | one per CPU | PDFs read in parallel |
| `file_timeout_seconds› | `300› | A PDF taking longer is skipped and reported; `null› means no limit |
| `regex_timeout_seconds› | `1.0› | Time allowed for one pattern on one page, guarding against runaway patterns |
| `revision_pattern› | built in | How a revision suffix (`Rev B›, `_R2›, ...) is recognised and removed from IDs |

Unknown keys are an error, so a typo is reported instead of ignored. Changing `rules› or
`revision_pattern› affects stored data only after `simple-kg update --reprocess›; until then
`ingest› and `update› refuse to run and say so.

Without a config file the query commands, `serve› and `export› still work on `./simple_kg.db›;
`ingest›, `update› and `check› need the rules.
