<!-- docs/development.md -->
# Development

```bash
uv sync --all-groups              # dev + docs tools
uv run pytest                     # tests
uv run mypy                       # strict type check
uv run ruff format --check .      # formatting
uv run ruff check .               # lint
uv run --group docs mkdocs serve  # docs at http://127.0.0.1:8000
uv run --group docs mkdocs build  # docs into site/ (strict)
uv build                          # wheel and source archive into dist/
```

- Dependencies are managed with `uv add› only.
- Every source file starts with a relative path comment.
- Each feature had a spec, reviewed before it was built; its examples are tests.

## Layout

| Path | Contents |
|---|---|
| `src/simple_kg/matching.py› | Rules, ID normalisation, page matching |
| `src/simple_kg/extract.py› | PDF text and metadata (PyMuPDF) |
| `src/simple_kg/store.py› | SQLite schema and queries |
| `src/simple_kg/pipeline.py› | Ingest/update: change detection, parallel reading (pebble) |
| `src/simple_kg/api.py›, `cli.py› | Python API and the `simple-kg› command (Typer) |
| `src/simple_kg/viewer/› | Graph selection, HTML export, the `serve› web server and page assets |

The viewer libraries (force-graph 1.52.1, 3d-force-graph 1.81.0, MIT) are bundled in
`viewer/assets›; tests pin their checksums. After editing an asset, restart `simple-kg serve›.

## CI

`.gitlab-ci.yml› runs on every push: formatting, lint, types, tests on Linux (80% coverage gate)
and Windows, a package check (build, install alone, run), and the docs build.

## Releasing

1. Set the new version in `pyproject.toml› and commit.
2. Tag the commit and push the tag: `git tag v0.2.0›, then `git push origin v0.2.0›.

CI then publishes the package to the project's package registry. It refuses if the tag and the
version in `pyproject.toml› differ.
