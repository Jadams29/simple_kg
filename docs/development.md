<!-- docs/development.md -->
# Development

```bash
uv sync --all-groups              # dev + docs tools
uv run pytest                     # tests (slow benchmarks excluded; -m slow to run)
uv run mypy                       # strict type check
uv run ruff format --check .      # formatting
uv run ruff check .               # lint
uv run mkdocs serve               # docs at http://127.0.0.1:8000
uv run mkdocs build               # docs into site/ (strict)
```

- Dependencies are managed with `uv add` only.
- Every source file starts with a relative path comment.
- CI (`.gitlab-ci.yml`) runs lint, types, tests (Linux + Windows, 80% coverage gate) and builds docs.
