<!-- docs/plan.md -->
# Plan: simple_kg — PDF document-reference graph package

!!! success "Status"
    All steps are complete (2026-12-17). This page records the original plan and decisions.

## Scope
- Python package (uv, hatchling, src layout, GPL-3.0, Python 3.12+), published to the GitLab PyPI package registry; library API + `simple-kg` CLI (Typer) as a thin wrapper.
- Input: local PDFs with a text layer (PyMuPDF). No OCR, scanned PDFs, PDF hyperlinks, page links or text snippets.
- Scale: 20k–40k PDFs, hundreds of pages and references each. DB and PDFs on local disk; one writer at a time.

## Performance targets (proposed)
- Full ingest of ~8M pages: under 2 hours on an 8-core machine (parallel extraction).
- Update with no changes: under 2 minutes (size/mtime check only, hash only when those differ).
- CLI/API queries under 100 ms; viewer smooth up to ~5k nodes / 20k edges.

## Config
- Rules and settings in `simple-kg.yaml` (YAML, single-quoted regex so backslashes are not doubled): db path, roots, rules, revision pattern, worker count, per-file timeout.
- DB default: ./simple_kg.db in the current working directory; --db / config overrides.

## Identity and matching
- One normalise() everywhere: unify dashes/spaces, collapse whitespace, UPPERCASE, strip revision suffix (configurable pattern).
- A PDF's own ID = the single rule match in its filename; if none (or several), the filename stem is used and flagged in the run report.
- Labels belong to references. Same-label overlaps: longest span wins, ties go to the first rule. Different labels matching the same text: both entries kept and reported as label overlaps (logged, printed, stored).
- Self-references dropped; query input goes through normalise().
- Details: title, author, creation/modified dates, page count, path (PyMuPDF metadata).

## Storage (SQLite, WAL, foreign_keys ON, PRAGMA user_version migrations)
- documents(id, label, status 'ingested'|'referenced', root, path, size, mtime, sha256, title, author, dates, page_count, present, ingested_at).
- edges(source_id, target_id, label, pages) — one row per source->target, pages as a sorted list; indexes on source_id and target_id.
- runs(run_id, started, finished, rules_hash, counts, failures, duplicates) and conflicts.

## Ingest and update
- `ingest DIR` adds files; `update DIR` also checks for missing files, but only under DIR (roots are remembered).
- Data is overwritten only when a PDF whose ID is already in the DB is processed: one transaction replaces its details and outgoing edges; incoming edges untouched.
- Unchanged files skipped; --force re-processes them. Rule changes: warn and do nothing until --reprocess.
- Duplicate IDs in one run: last file (sorted path order) wins; reported.
- Missing file: nothing deleted; present=0, status 'referenced' (its outgoing edges remain).
- Process pool for extraction (documented __main__ guard on Windows), per-file timeout, single SQLite writer, commit per file so runs resume; progress bar; run report + log file.
- `simple-kg remove ID` for manual corrections.

## Queries
- references_from(A): targets with their pages in A. referenced_by(B): grouped by source document -> pages.
- Lists/stats: all docs, unreferenced, most referenced, referenced-only, conflicts, last run report; --json everywhere.
- `simple-kg check some.pdf`: dry run showing own ID and matches per page, for tuning rules.
- Exports: CSV (source, target, label, pages) and GraphML (node status/label/details) for Gephi.

## Viewer (force-graph / 3d-force-graph, vendored, offline)
- render_graph(scope): start docs + hops, labels, status, with node/edge cap and warning.
- Colours by status, edge colour by label, legend; size by degree; filters, search, focus, hide isolated, DAG layout.
- Click: details + "Referenced in" per source document with pages (long lists collapsed) + outgoing references with pages.

## Specs
- docs/specs/: matching.md (IDs, normalise, filename ID, overlaps, label clashes, self-refs; mostly input -> output examples), storage.md (schema + update semantics and edge cases), api-cli.md (public API, CLI, JSON output, exit codes), viewer.md (graph JSON contract, interactions).
- Each spec is written just before its step, reviewed by you, then its examples become failing tests before code (TDD). systemPatterns.md links to them instead of duplicating.

## Testing (pytest, run in GitLab CI on Windows + Linux)
- Unit: normalise(), rules loader/validation, regex timeout, overlap + label resolution, own-ID from filename, page grouping, store operations on a temp SQLite DB.
- Property-based (hypothesis): normalise() is idempotent; matching never returns self-references or duplicate pages.
- Integration: PDFs generated in tmp_path with PyMuPDF; full ingest -> update -> reprocess -> missing-file -> remove scenarios checked against expected DB contents.
- CLI: Typer CliRunner for every command, including --json output and exit codes.
- Viewer: graph JSON contract tests + HTML render smoke test; optional Playwright click/filter test.
- Coverage gate 80%+ (pytest-cov); spec examples are the first tests written for each step.

## Steps (each: tests, mypy, ruff format/check; memory-bank updated)
1. Scaffold, memory-bank, GitLab CI (lint, types, tests on Windows + Linux), synthetic PDF fixtures; write the public API signatures.
2. Spec matching.md -> review. Then config + rules loader + normalise() + overlap/label resolution.
3. extract_pages() + metadata, with per-file timeout.
4. Spec storage.md -> review. Then schema, store, replace-on-reprocess.
5. Ingest/update pipeline: parallel, resumable, run report.
6. Spec api-cli.md -> review. Then query API + CLI (incl. check, remove, export).
7. Spec viewer.md -> review. Then viewer: early prototype, then panel, filters, legend, 3D.
8. README, sample config, publish to the GitLab registry.

A speed test on ~40k synthetic PDFs was planned and then dropped at the user's request (2026-12-17).
