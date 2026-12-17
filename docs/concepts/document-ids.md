<!-- docs/concepts/document-ids.md -->
# Document IDs

Getting IDs right is what keeps the graph connected. Every ID, whether found in text, taken from a
filename, or typed in a query, passes through the same normalisation:

1. Unicode dashes and spaces unified (`–› becomes `-›), whitespace collapsed.
2. Uppercased.
3. Revision suffix removed: `123A4567 Rev B› becomes `123A4567›. All revisions count as one document.

Other rules:

- A document's **own ID** comes from its filename. If the filename holds no ID, the file name itself
  is used with the label `unknown›.
- A document never references itself: its own ID (for example in page headers) is ignored.
- An ID has one **label**, from the rule that matched it. If text matches rules with different labels,
  both are kept and the clash is listed by `simple-kg overlaps›.

The precise rules and examples are in the [matching spec](../specs/matching.md).
