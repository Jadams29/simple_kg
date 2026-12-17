<!-- docs/guide/querying.md -->
# Querying

## Command line

```text
$ simple-kg refs 001a0000
001A0000 references 4 documents
  002A0000     document  page 1
  002A0001     document  page 2
  002A0002     document  page 3
  DBR-0000001  dbr       pages 1, 2, 3

$ simple-kg cited-by DBR-0000001
DBR-0000001 is referenced by 1 document
  001A0000  dbr  pages 1, 2, 3

$ simple-kg show 001A0000
001A0000
  status      ingested
  labels      document
  title       Pump datasheet
  author      -
  created     -
  modified    -
  pages       3
  path        C:\pdfs\001A0000.pdf
  references  4 out, 1 in

$ simple-kg stats
documents     120 (30 ingested, 90 referenced)
references    120
labels        dbr 30, document 90
overlaps      0 on pages, 0 documents with several labels
last run      2
```

- IDs you type are normalised like stored IDs: `123a4567 rev b› finds `123A4567›.
- **ingested** documents have a processed PDF; **referenced** ones are only mentioned by others.
- An ID the database has never seen prints `error: unknown document …› (exit code 1).
- `--label dbr› limits `refs› and `cited-by› to one label; `--json› prints machine-readable output.
- `list [--status ingested|referenced] [--label L]› lists documents; `overlaps› shows text that
  matched rules with different labels.
- `export -o graph.graphml› writes the whole graph for Gephi (also `.csv› and `.json›).

To see the connections rather than read them, use the [viewer](viewer.md).

## Python

```python
from simple_kg import KnowledgeGraph

with KnowledgeGraph.from_config() as kg:  # ./simple-kg.yaml if present, ./simple_kg.db
    for ref in kg.references_from("001A0000"):
        print(ref.target_id, ref.label, ref.pages)
    for src in kg.referenced_by("DBR-0000001"):
        print(src.source_id, src.label, src.pages)
    doc = kg.document("001A0000")  # None if unknown
    kg.export("graph.graphml")
    kg.render_graph("pump.html", ["001A0000"], hops=1, mode="3d")  # viewer file
```

See the [Python API](../reference/api.md) for every method.
