<!-- docs/specs/matching.md -->
# Spec: matching and document IDs

**Status:** approved · **Step:** 2 · **Tests:** `tests/test_matching.py` (every example below becomes a test)

## 1. Purpose
Turn a PDF's filename and page texts into: its own document ID, and a de-duplicated set of
`(target_id, label, page)` references. Getting this right keeps the graph connected.

## 2. Rules file
```yaml
rules:
  - label: document
    pattern: '\b\d{3}[A-Za-z]\d{4}\b'
  - label: document
    pattern: '\b[A-Za-z]{3}-\d{7}\b'
  - label: dbr
    pattern: '\bDBR-\d{7}\b'
    ignore_case: true          # optional, default false
revision_pattern: '[\s_-]+REV(?:ISION)?\b\.?\s*[A-Z0-9]{1,3}
regex_timeout_seconds: 1.0     # optional, per rule per page
```

- Rules are an **ordered list**. Order is the tie-breaker everywhere.
- `label`: lowercase letters, digits, `_`, `-`. Several rules may share a label.
- `pattern`: compiled with the `regex` package. If it contains a named group `id`, only that group is
  stored; otherwise the whole match.
- Rejected at load time (clear error naming the rule): empty label, invalid regex, a pattern that can
  match the empty string, an unknown key.
- The **rules hash** is a SHA-256 of the canonicalised rules + revision pattern; used by storage (step 4).

## 3. Text preparation (applied to each page before matching)
1. Unicode dashes (U+2010-2015, U+2212, U+FE58, U+FE63, U+FF0D) become `-`.
2. Non-breaking and other Unicode spaces become a normal space; soft hyphens (U+00AD) are removed.
3. A hyphen at the end of a line joins the next line with the hyphen kept: `ABC-\n1234567` → `ABC-1234567`.
4. Any other line break becomes a space.

Not handled (documented limitation): an ID split across lines **without** a hyphen (`123A\n4567`).

## 4. normalise(id)
Applied to every ID: found in text, derived from a filename, or typed in a query.
1. Steps 1-2 of §3; whitespace runs collapsed to one space; trimmed.
2. Uppercased.
3. Revision suffix removed using `revision_pattern` (matched against the uppercased value).
4. Trimmed again. `normalise` is idempotent: `normalise(normalise(x)) == normalise(x)`.

| Input | Output |
|---|---|
| `123a4567` | `123A4567` |
| `ABC–1234567` (en dash) | `ABC-1234567` |
| `123A4567 Rev B` | `123A4567` |
| `123A4567_rev.2` | `123A4567` |
| `123A4567-REVISION C1` | `123A4567` |
| `  abc-1234567  ` | `ABC-1234567` |
| `ABC-1234567 REVIEW` | `ABC-1234567 REVIEW` (word boundary after REV: not a revision) |
| `123A4567REVB` | `123A4567REVB` (no separator before REV: not stripped; see §9 Q2) |

## 5. A PDF's own ID (from its filename)
1. Take the filename stem (no extension, extension match is case-insensitive: `.pdf`, `.PDF`).
2. Prepare it like page text (§3) and run all rules over it.
3. Normalise each match. If exactly **one distinct** ID results, that is the own ID; the labels of every
   rule that matched it are the document's labels.
4. Otherwise (none, or several distinct) the own ID is `normalise(stem)`, label `unknown`, and the file
   is flagged `own_id_fallback` in the run report.

| Filename | Own ID | Label | Flag |
|---|---|---|---|
| `123A4567 Rev B.pdf` | `123A4567` | document | - |
| `abc-1234567.PDF` | `ABC-1234567` | document | - |
| `123A4567 and 456B7890.pdf` | `123A4567 AND 456B7890` | unknown | own_id_fallback |
| `meeting notes.pdf` | `MEETING NOTES` | unknown | own_id_fallback |

## 6. Matching a page
1. For each rule in order, find all non-overlapping matches (standard `finditer`) in the prepared text.
2. **Overlaps with the same label** (two rules sharing a label match overlapping text): keep the longest
   span; ties go to the earlier rule.
3. **Overlaps with different labels** (e.g. a `dbr` rule and a `document` rule match the same or
   overlapping text): keep **both**, one entry per label. This is not expected with well-written rules,
   so every occurrence is logged as a *label overlap* (file, page, matched text, labels, rules) and
   printed in the end-of-run summary (see §7).
4. Normalise each accepted value.
5. Drop **self-references** (value equals the PDF's own ID).
6. De-duplicate per page: the result is a set of `(target_id, label)` with a count of occurrences.
7. Pages are numbered from 1.

Example, own ID `123A4567`, rules as in §2:

| Page | Text | Result |
|---|---|---|
| 1 | `Doc 123A4567 Rev C` | nothing (self-reference) |
| 2 | `see ABC-1234567, ABC–1234567 and abc-1234567` | `(ABC-1234567, document)` ×3 |
| 3 | `DBR-1234567` | `(DBR-1234567, dbr)` **and** `(DBR-1234567, document)` (both rules match: two entries + a logged label overlap) |
| 4 | `ref ABC-\n1234567` | `(ABC-1234567, document)` |

## 7. Labels and label overlaps
- Labels belong to **references**. A document's labels are every label it has been referenced with,
  plus its own-ID labels (§5). Normally that is exactly one.
- A document with more than one label is a *label overlap*. Each one is:
  - stored (overlaps table: ID, labels, file, page, matched text, rule indexes),
  - logged as a warning while processing,
  - printed in the end-of-run summary, e.g.
    `LABEL OVERLAP  DBR-1234567  labels: dbr, document  in 123A4567.pdf p.3  (rules 2, 3)`,
  - listed later by `simple-kg overlaps`.

## 8. Timeouts and failures
- Each rule × page search has `regex_timeout_seconds`. On timeout, that rule is skipped for that page and
  a warning (file, page, rule) goes into the run report; the file still succeeds.

## 9. Decisions from review
- Different labels matching the same text: keep both entries and report the overlap (§6.3, §7).
- Revision handling: the default pattern above is sufficient; no further forms needed.
- Files whose name has no single ID get label `unknown` and are flagged.
- API impact: `DocumentDetails.label` becomes `labels: tuple[str, ...]` (done in step 2).

## 10. Out of scope
OCR, IDs split across lines without a hyphen, PDF hyperlinks, fuzzy matching.
   # optional, this is the default
regex_timeout_seconds: 1.0     # optional, per rule per page
```

- Rules are an **ordered list**. Order is the tie-breaker everywhere.
- `label`: lowercase letters, digits, `_`, `-`. Several rules may share a label.
- `pattern`: compiled with the `regex` package. If it contains a named group `id`, only that group is
  stored; otherwise the whole match.
- Rejected at load time (clear error naming the rule): empty label, invalid regex, a pattern that can
  match the empty string, an unknown key.
- The **rules hash** is a SHA-256 of the canonicalised rules + revision pattern; used by storage (step 4).

## 3. Text preparation (applied to each page before matching)
1. Unicode dashes (U+2010-2015, U+2212, U+FE58, U+FE63, U+FF0D) become `-`.
2. Non-breaking and other Unicode spaces become a normal space; soft hyphens (U+00AD) are removed.
3. A hyphen at the end of a line joins the next line with the hyphen kept: `ABC-\n1234567` → `ABC-1234567`.
4. Any other line break becomes a space.

Not handled (documented limitation): an ID split across lines **without** a hyphen (`123A\n4567`).

## 4. normalise(id)
Applied to every ID: found in text, derived from a filename, or typed in a query.
1. Steps 1-2 of §3; whitespace runs collapsed to one space; trimmed.
2. Uppercased.
3. Revision suffix removed using `revision_pattern` (matched against the uppercased value).
4. Trimmed again. `normalise` is idempotent: `normalise(normalise(x)) == normalise(x)`.

| Input | Output |
|---|---|
| `123a4567` | `123A4567` |
| `ABC–1234567` (en dash) | `ABC-1234567` |
| `123A4567 Rev B` | `123A4567` |
| `123A4567_rev.2` | `123A4567` |
| `123A4567-REVISION C1` | `123A4567` |
| `  abc-1234567  ` | `ABC-1234567` |
| `ABC-1234567 REVIEW` | `ABC-1234567 REVIEW` (not a revision: `IEW`… must end the string after REV + 1-3 chars; see §9 Q2) |

## 5. A PDF's own ID (from its filename)
1. Take the filename stem (no extension, extension match is case-insensitive: `.pdf`, `.PDF`).
2. Prepare it like page text (§3) and run all rules over it.
3. Normalise each match. If exactly **one distinct** ID results, that is the own ID and its rule's label
   is the document's label.
4. Otherwise (none, or several distinct) the own ID is `normalise(stem)`, label `unknown`, and the file
   is flagged `own_id_fallback` in the run report.

| Filename | Own ID | Label | Flag |
|---|---|---|---|
| `123A4567 Rev B.pdf` | `123A4567` | document | - |
| `abc-1234567.PDF` | `ABC-1234567` | document | - |
| `123A4567 and 456B7890.pdf` | `123A4567 AND 456B7890` | unknown | own_id_fallback |
| `meeting notes.pdf` | `MEETING NOTES` | unknown | own_id_fallback |

## 6. Matching a page
1. For each rule in order, find all non-overlapping matches (standard `finditer`) in the prepared text.
2. **Overlaps across rules**: collect every candidate span; accept candidates in order of
   (longest span first, then earlier rule, then earlier position), skipping any that overlap an
   already-accepted span.
3. Normalise each accepted value.
4. Drop **self-references** (value equals the PDF's own ID).
5. De-duplicate per page: the result is a set of `(target_id, label)` with a count of occurrences.
6. Pages are numbered from 1.

Example, own ID `123A4567`, rules as in §2:

| Page | Text | Result |
|---|---|---|
| 1 | `Doc 123A4567 Rev C` | nothing (self-reference) |
| 2 | `see ABC-1234567, ABC–1234567 and abc-1234567` | `(ABC-1234567, document)` ×3 |
| 3 | `DBR-1234567` | `(DBR-1234567, dbr)` (`[A-Za-z]{3}-\d{7}` also matches the same span, same length: **earlier rule wins → document**; see §9 Q1) |
| 4 | `ref ABC-\n1234567` | `(ABC-1234567, document)` |

## 7. One ID, one label
- Within a run, the first label assigned to an ID is kept unless a match comes from an **earlier rule**
  in the rules list, which then wins.
- Every disagreement is recorded as a conflict: ID, labels seen, files involved.
- The own ID's label (from §5) participates the same way.

## 8. Timeouts and failures
- Each rule × page search has `regex_timeout_seconds`. On timeout, that rule is skipped for that page and
  a warning (file, page, rule) goes into the run report; the file still succeeds.

## 9. Open questions for review
1. **Same span, different labels** (page 3 above): `DBR-1234567` matches both the `document` rule
   `[A-Za-z]{3}-\d{7}` and the `dbr` rule. Spec says earlier rule wins, so put specific rules (dbr)
   **before** general ones. OK, or should the more specific label win some other way?
2. **Default revision pattern**: is `Rev` / `Revision` + 1-3 letters/digits right, or are there other
   forms (`_R2`, `(B)`, `Issue 3`)? It is configurable either way.
3. **Fallback label**: `unknown` OK for files whose name has no single ID?

## 10. Out of scope
OCR, IDs split across lines without a hyphen, PDF hyperlinks, fuzzy matching.
