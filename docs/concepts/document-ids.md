<!-- docs/concepts/document-ids.md -->
# Document IDs

Getting IDs right is what keeps the graph connected. Every ID - found in text, taken from a filename,
or typed in a query - passes through the same normalisation:

1. Unicode dashes and spaces unified (`–` → `-`), whitespace collapsed.
2. Uppercased.
3. Revision suffix stripped: `123A4567 Rev B` → `123A4567`.

A document never references itself: its own ID (e.g. in page headers) is ignored.

The precise rules and examples live in the matching spec (step 2).
