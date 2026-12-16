<!-- docs/guide/querying.md -->
# Querying

!!! note "Planned"
    This feature is designed but not implemented yet. See the [plan](../plan.md) for status.

## Command line

```text
$ simple-kg refs 123A4567
ABC-1234567  [document]  pages 3, 7, 12
DBR-0000042  [dbr]       page 5

$ simple-kg cited-by ABC-1234567
123A4567: pages 3, 7, 12
456B7890: page 2
```

Every command accepts `--json`. IDs you type are normalised the same way as stored IDs.

## Python

```python
from simple_kg import KnowledgeGraph

kg = KnowledgeGraph()  # ./simple_kg.db
for ref in kg.references_from("123A4567"):
    print(ref.target_id, ref.label, ref.pages)
for src in kg.referenced_by("ABC-1234567"):
    print(src.source_id, src.pages)
```
