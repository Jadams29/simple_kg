<!-- docs/guide/cli.md -->
# CLI reference

Available now:

```text
simple-kg --version
```

!!! note "Planned"
    This feature is designed but not implemented yet. See the [plan](../plan.md) for status.

```text
simple-kg ingest DIR [--db PATH] [--force] [--reprocess]
simple-kg update DIR [--db PATH] [--force] [--reprocess]
simple-kg refs ID [--label L] [--json]
simple-kg cited-by ID [--label L] [--json]
simple-kg check PDF
simple-kg remove ID
simple-kg export --format csv|graphml -o FILE
simple-kg viz [--mode 2d|3d] [--start ID ...] [--hops N] -o FILE
```
