<!-- docs/guide/rules.md -->
# Rules file

!!! note "Planned"
    This feature is designed but not implemented yet. See the [plan](../plan.md) for status.

Rules are an ordered list of `label` + `pattern` pairs in `simple-kg.yaml`. Use single quotes so
backslashes do not need doubling.

```yaml
rules:
  - label: document
    pattern: '\b\d{3}[A-Za-z]\d{4}\b'
  - label: document
    pattern: '\b[A-Za-z]{3}-\d{7}\b'
  - label: dbr
    pattern: '\bDBR-\d{7}\b'
```

- Several patterns may share a label; duplicate matches are removed.
- **Order matters**: when matches overlap, the longest wins; ties go to the rule listed first.
- An ID always has one label; clashes are recorded and reported.
- Changing rules does nothing to existing data until you run with `--reprocess`.
- Test rules on your own PDFs with `simple-kg check some.pdf`.

The exact behaviour is defined in the matching spec (written in step 2).
