<!-- docs/specs/storage.md -->
# Spec: storage and update behaviour

**Status:** approved · **Step:** 4 (store) and 5 (pipeline) · **Tests:** `tests/test_store.py`,
`tests/test_pipeline.py` (every scenario in §6 becomes a test)

## 1. Purpose
Define what the SQLite file contains and exactly how each command changes it, so that results are
correct, re-runs are cheap, and nothing is lost unexpectedly.

## 2. Database file
- Default `./simple_kg.db` (current working directory); `--db` or config overrides.
- Opened with `journal_mode=WAL`, `foreign_keys=ON`, `synchronous=NORMAL`. One writer at a time.
- `PRAGMA user_version` holds the schema version (starts at 1). Older files are migrated on open; a file
  from a newer package version is refused with a clear error.
- Paths are stored absolute (`Path.resolve()`); dates as ISO 8601 text; page lists as JSON arrays.

## 3. Tables
| Table | One row per | Key columns |
|---|---|---|
| `settings` | setting | `key`, `value` (e.g. `rules_hash`) |
| `roots` | folder ever ingested | `path`, `added_at` |
| `documents` | document ID (node) | `id` PK, `status` (`ingested`/`referenced`), `own_labels` (JSON), `path` (file last processed), `title`, `author`, `created`, `modified`, `page_count`, `own_id_fallback`, `ingested_at` |
| `files` | PDF file seen | `path` PK, `doc_id`, `size`, `mtime_ns`, `sha256`, `rules_hash`, `present`, `last_run_id` |
| `edges` | source → target → label | PK(`source_id`, `target_id`, `label`), `pages` (sorted JSON array), `count` (total occurrences) |
| `label_overlaps` | page-level overlap (spec matching §7) | `source_id`, `page`, `text`, `labels`, `rule_indexes` |
| `runs` | command run | `run_id`, `command`, `root`, `started_at`, `finished_at`, `rules_hash`, counters, `status` (`completed`/`interrupted`) |
| `run_issues` | thing to report | `run_id`, `path`, `kind`, `detail` |

- Indexes: `edges(target_id)`, `files(doc_id)`, `label_overlaps(source_id)`.
- `edges.source_id` and `edges.target_id` reference `documents.id`.
- A document's **labels** = its `own_labels` ∪ every label on edges pointing at it (matching spec §7).
  Documents with more than one label are document-level label overlaps.
- `run_issues.kind`: `password_protected`, `corrupt`, `unreadable`, `own_id_fallback`,
  `duplicate_id`, `regex_timeout`, `label_overlap`, `missing`, `timeout`.

## 4. Processing one file (the only way data is overwritten)
In **one transaction**:
1. Upsert `documents[own_id]`: `status='ingested'`, metadata, `path`, `own_labels`.
2. Delete this document's outgoing `edges` and its `label_overlaps`.
3. Insert the new edges; any target not yet in `documents` is created with `status='referenced'`.
4. Upsert `files[path]` (size, mtime_ns, sha256, rules_hash, present=1).
5. Delete **orphans**: documents with `status='referenced'`, no incoming and no outgoing edges, and no
   `files` row (never ingested). Documents that were ingested are never deleted this way, even if missing.

Incoming edges (other documents referencing this one) are never touched. If the transaction fails, the
previous data stays exactly as it was.

## 5. Commands
### Which files are processed (`ingest DIR` and `update DIR`)
1. Find `*.pdf` (any case) under DIR recursively; sort by path; compute each own ID.
2. **Same ID twice in DIR**: only the **last** file (sorted path order) is processed; the others are
   reported as `duplicate_id` and not read.
3. For each remaining file:
    - **Changed** if it is new, or size/mtime differ *and* the SHA-256 differs, or its stored
      `rules_hash` differs, or `documents[id].path` is a different file → processed (§4).
    - Size/mtime differ but SHA-256 is the same → only size/mtime are updated.
    - Otherwise **unchanged** → skipped. If its document had been marked missing, it is restored to
      `ingested` without re-reading.
    - `--force` processes every file regardless.
4. Password-protected, corrupt, unreadable or timed-out files are reported and **change nothing**; any
   earlier data for that document is kept.

### `update DIR` additionally
- Every `files` row under DIR that no longer exists → `present=0`, reported as `missing`.
- A document whose `path` is such a file → `status='referenced'`. Its outgoing edges are **kept**.
- Files outside DIR are not checked.

### Rules changes
- The current `rules_hash` is stored in `settings`. If the rules differ and the DB already has data,
  `ingest`/`update` **stop with an error before changing anything**, telling you to use `--reprocess`.
- `--reprocess` stores the new hash and re-processes every present file under DIR. Files under other
  roots keep old results until their roots are re-processed (`simple-kg update --reprocess` with no DIR
  re-processes all recorded roots).

### `remove ID`
Deletes the document's outgoing edges, overlaps, metadata and `files` rows. If other documents still
reference it, the node stays as `referenced`; otherwise the row is deleted. Orphans left behind are
deleted (§4 step 5). If its PDF is still in a
root, the next `ingest`/`update` adds it back.

### Run record
Each command writes a `runs` row (status `interrupted` until it finishes) and its `run_issues`, then
prints a summary:
```text
Processed 1,204 · unchanged 38,511 · duplicates 3 · missing 12 · skipped 7 (protected 4, corrupt 3)
LABEL OVERLAP  DBR-1234567  labels: dbr, document  in 123A4567.pdf p.3  (rules 2, 3)
```

## 6. Scenarios (each becomes a test)
| # | Starting state | Action | Result |
|---|---|---|---|
| 1 | empty DB | ingest: `A.pdf` cites B on p.3 and p.7 | A ingested; B referenced; edge A→B pages [3,7] |
| 2 | after 1 | ingest: `C.pdf` cites A on p.1 | edge C→A; A unchanged |
| 3 | after 2 | `A.pdf` edited to cite D instead of B; update | A→B gone, A→D added; C→A untouched; B deleted (orphan) |
| 4 | after 3 | `A.pdf` deleted; update | A status referenced; A→D kept; C→A kept |
| 5 | after 4 | `A.pdf` restored unchanged; update | A ingested again, not re-read |
| 6 | after 2 | update again, nothing changed | nothing processed; run shows unchanged 2 |
| 7 | empty DB | ingest: `A Rev A.pdf`, `A Rev B.pdf` | only Rev B processed; Rev A reported duplicate_id |
| 8 | after 1 | rules edited; ingest | error, DB unchanged; with `--reprocess` all files re-processed |
| 9 | after 1 | `A.pdf` replaced by a password-protected copy; update | reported, A's old data kept |
| 10 | after 1 | a new folder holds another `A.pdf`; ingest that folder | A replaced by the new file's data |
| 11 | after 2 | remove A | A→B gone; A still exists as referenced (C cites it) |

## 7. Decisions from review
- Orphan referenced-only nodes are deleted automatically (§4 step 5); ingested documents never are.
- `--reprocess` on one folder leaves other folders on the old rules until re-processed; the summary
  warns which roots are stale; `update --reprocess` with no folder re-processes all roots.

## 8. Out of scope
Concurrent writers, network drives, history of old versions of a document.
