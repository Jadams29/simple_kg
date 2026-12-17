<!-- docs/guide/querying.md -->
# Querying

## Command line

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

- IDs you type are normalised like stored IDs: `123a4567 rev b` finds `123A4567`.
- An ID the database has never seen prints `error: unknown document …` (exit code 1).
- Add `--json` for machine-readable output, `--label dbr` to filter by label.
- `show ID` gives title, author, dates, page count, path and reference counts; `list`, `stats`,
  `overlaps` and `report` cover the rest.

## Python

```python
from simple_kg import KnowledgeGraph

with KnowledgeGraph.from_config() as kg:  # ./simple-kg.yaml if present, ./simple_kg.db
    for ref in kg.references_from("123A4567"):
        print(ref.target_id, ref.label, ref.pages)
    for src in kg.referenced_by("ABC-1234567"):
        print(src.source_id, src.label, src.pages)
    kg.export("graph.graphml")  # opens in Gephi
```

Code that calls `ingest`/`update` with several workers on Windows must sit under
`if __name__ == "__main__":` (a Python rule for process pools; the CLI handles it itself).
